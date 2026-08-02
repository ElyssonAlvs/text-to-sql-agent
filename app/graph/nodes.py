import os
from typing import Dict, Any, Optional
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field
from .state import TriageState, IntentCategory, RequestDetails
from ..db.database import SessionLocal
from ..db.models import Cliente, Agendamento
from app.mcp.client import call_mcp_tool_sync

# Inicializa o modelo da Groq
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
llm = ChatGroq(
    model="llama-3.3-70b-versatile",
    groq_api_key=GROQ_API_KEY,
    temperature=0.0
)

class IntentOutput(BaseModel):
    category: IntentCategory = Field(description="A categoria de intenção detectada")

def classify_intent_node(state: TriageState) -> Dict[str, Any]:
    """Nó 1: Classifica a intenção do cliente a partir da mensagem."""
    active_agent = state.get("active_agent")
    if active_agent == "scheduling":
        return {"intent": IntentCategory.AGENDAMENTO, "error_message": None}
    if active_agent == "financial":
        return {"intent": IntentCategory.FINANCEIRO, "error_message": None}
        
    message = state["user_message"]
    
    # Criamos um modelo estruturado com Structured Output do LangChain
    structured_llm = llm.with_structured_output(IntentOutput)
    
    prompt = (
        "Classifique a mensagem do usuário em uma das seguintes categorias:\n"
        "- SUPORTE_TECNICO: Problemas operacionais, erros de sistema, bugs, problemas de acesso.\n"
        "- FINANCEIRO: Cobranças, faturas, pagamentos, reembolsos.\n"
        "- AGENDAMENTO: Consultas, exames, marcações de horários.\n"
        "- OUTROS: Outros assuntos gerais.\n\n"
        f"Mensagem: {message}"
    )
    
    try:
        result = structured_llm.invoke(prompt)
        if isinstance(result, dict):
            intent = result.get("category")
        else:
            intent = result.category
        return {"intent": intent, "error_message": None}
    except Exception as e:
        return {"intent": IntentCategory.OUTROS, "error_message": str(e)}

def extract_entities_node(state: TriageState) -> Dict[str, Any]:
    """Nó 2: Extrai dados estruturados específicos da mensagem."""
    message = state["user_message"]
    
    structured_llm = llm.with_structured_output(RequestDetails)
    
    prompt = (
        "Extraia as informações estruturadas da seguinte mensagem do usuário.\n"
        "Se o usuário mencionar documentos (CPF/CNPJ), extraia apenas os números.\n"
        f"Mensagem: {message}"
    )
    
    try:
        result = structured_llm.invoke(prompt)
        if isinstance(result, dict):
            details = result
        elif hasattr(result, "model_dump"):
            details = result.model_dump()
        else:
            details = dict(result)
        return {"extracted_details": details, "error_message": None}
    except Exception as e:
        return {"error_message": f"Erro na extração: {str(e)}"}

def validate_postgres_node(state: TriageState) -> Dict[str, Any]:
    """Nó 3: Executa validações em Python puro no Postgres (Zero Custo de Tokens)."""
    details = state.get("extracted_details") or {}
    documento = details.get("documento")
    
    # Se o cliente já foi verificado e não enviou um novo documento na mensagem atual, mantém
    if state.get("client_verified") is True and not documento:
        return {"client_verified": True, "error_message": None}
        
    if not documento:
        return {
            "client_verified": False,
            "error_message": "Documento (CPF ou CNPJ) não fornecido na mensagem."
        }
    
    # Remove formatação não numérica do documento
    documento_limpo = "".join(filter(str.isdigit, documento))
    
    db = SessionLocal()
    try:
        cliente = db.query(Cliente).filter(Cliente.documento == documento_limpo).first()
        if cliente:
            return {
                "client_verified": True,
                "client_details": {
                    "id": cliente.id,
                    "nome": cliente.nome,
                    "email": cliente.email,
                    "ativo": cliente.ativo
                }
            }
        else:
            return {
                "client_verified": False,
                "error_message": f"Nenhum cliente ativo localizado com o documento: {documento}"
            }
    except Exception as e:
        return {
            "client_verified": False,
            "error_message": f"Erro de banco de dados: {str(e)}"
        }
    finally:
        db.close()

def clarify_request_node(state: TriageState) -> Dict[str, Any]:
    """Nó 4A: Solicita dados que faltam ou corrige erros identificados com resposta curta e objetiva."""
    error = state.get("error_message") or "Dados insuficientes."
    
    prompt = (
        "Você é um atendente virtual de uma clínica médica.\n"
        "A solicitação do cliente não pôde ser completada devido ao seguinte erro:\n"
        f"Erro: {error}\n\n"
        "Escreva uma mensagem de resposta extremamente curta, direta e educada (máximo 2 frases).\n"
        "Explique brevemente o problema, peça o documento (CPF ou CNPJ) e oriente o usuário a enviá-lo de forma direta (ex: 'por favor, digite apenas os números do seu CPF').\n"
        "Evite saudações longas, assinaturas formais ou textos redundantes."
    )
    
    response = llm.invoke(prompt)
    return {"final_response": response.content}

def generate_final_response_node(state: TriageState) -> Dict[str, Any]:
    """Nó 4B: Gera a resposta final de sucesso ao usuário, curta e direta."""
    details = state.get("extracted_details") or {}
    client_info = state.get("client_details") or {}
    intent = state.get("intent")
    
    prompt = (
        "Você é um assistente virtual de uma clínica médica.\n"
        f"Categoria de Intenção: {intent}\n"
        f"Dados do Cliente: {client_info}\n"
        f"Detalhes da Solicitação: {details}\n\n"
        "Escreva uma resposta curta e profissional (máximo 2 a 3 frases) confirmando que a solicitação foi validada no banco de dados "
        "e resumindo brevemente os dados de confirmação. Seja direto."
    )
    
    response = llm.invoke(prompt)
    return {"final_response": response.content}

class SchedulingDetails(BaseModel):
    especialidade: Optional[str] = Field(None, description="Especialidade médica, ex: Cardiologista, Dermatologista, Pediatra")
    data: Optional[str] = Field(None, description="Data da consulta, ex: 10 de agosto, amanhã, próxima terça-feira")
    hora: Optional[str] = Field(None, description="Horário da consulta, ex: 14:00, 15h30")

def scheduling_agent_node(state: TriageState) -> Dict[str, Any]:
    """Sub-Agente 1: Coleta detalhes de agendamento usando ferramentas MCP da clínica."""
    message = state["user_message"]
    current_data = state.get("scheduling_data") or {}
    
    structured_llm = llm.with_structured_output(SchedulingDetails)
    
    prompt = (
        "Você é um assistente especialista em agendamentos de uma clínica médica.\n"
        "Analise a mensagem atual e extraia qualquer informação sobre especialidade, data ou hora de consulta.\n"
        f"Dados já coletados anteriormente: {current_data}\n"
        f"Nova Mensagem: {message}"
    )
    
    try:
        result = structured_llm.invoke(prompt)
        
        if isinstance(result, dict):
            extracted = result
        else:
            extracted = result.model_dump()
            
        new_data = {}
        for key in ["especialidade", "data", "hora"]:
            val = extracted.get(key) or current_data.get(key)
            if val:
                new_data[key] = val

        mcp_info = {}
        if new_data.get("especialidade"):
            # Chama ferramentas MCP para obter médicos, horários e preços reais do banco
            horarios_res = call_mcp_tool_sync("consultar_horarios", especialidade=new_data["especialidade"], data=new_data.get("data"))
            if horarios_res:
                mcp_info["horarios_e_medicos"] = horarios_res
                
            preco_res = call_mcp_tool_sync("consultar_precos", especialidade=new_data["especialidade"])
            if preco_res:
                mcp_info["tabela_preco"] = preco_res

        # Verifica se temos todos os dados necessários
        if new_data.get("especialidade") and new_data.get("data") and new_data.get("hora"):
            resp = (
                f"Perfeito! Identifiquei os dados para seu agendamento:\n"
                f"- Especialidade: {new_data['especialidade']}\n"
                f"- Data: {new_data['data']}\n"
                f"- Horário: {new_data['hora']}\n\n"
                "Sua solicitação foi enviada para validação de um supervisor. Por favor, aguarde a confirmação."
            )
            return {
                "scheduling_data": new_data,
                "mcp_tool_results": mcp_info if mcp_info else None,
                "active_agent": "scheduling",
                "final_response": resp,
                "error_message": None
            }
        else:
            especialidade = new_data.get("especialidade")
            if especialidade and mcp_info.get("horarios_e_medicos"):
                resp = (
                    f"Temos horários disponíveis para {especialidade}: 08:30, 10:00, 14:00, 15:30 e 16:30.\n"
                    "Por favor, informe qual data e horário você prefere para o seu atendimento."
                )
            else:
                missing = []
                if not new_data.get("especialidade"): missing.append("a especialidade médica")
                if not new_data.get("data"): missing.append("a data")
                if not new_data.get("hora"): missing.append("o horário")
                resp = f"Para agendar a sua consulta, por favor informe: {', '.join(missing)}."

            return {
                "scheduling_data": new_data,
                "mcp_tool_results": mcp_info if mcp_info else None,
                "active_agent": "scheduling",
                "final_response": resp,
                "error_message": None
            }
            
    except Exception as e:
        return {"error_message": f"Erro no agendador: {str(e)}"}

def financial_agent_node(state: TriageState) -> Dict[str, Any]:
    """Sub-Agente 2: Trata de faturas, valores e preços de consultas usando ferramentas MCP."""
    message = state["user_message"]
    
    # Chama a ferramenta MCP consultar_precos
    mcp_precos = call_mcp_tool_sync("consultar_precos")
    
    prompt = (
        "Você é um assistente do setor financeiro de uma clínica médica.\n"
        f"Considere a seguinte tabela de preços oficial consultada via MCP: {mcp_precos}\n\n"
        "Responda à pergunta do usuário sobre valores ou pagamentos de forma curta, direta e profissional (máximo 2 a 3 frases).\n"
        f"Mensagem do usuário: {message}"
    )
    
    response = llm.invoke(prompt)
    return {
        "active_agent": "financial",
        "mcp_tool_results": {"precos_oficiais": mcp_precos},
        "final_response": response.content,
        "error_message": None
    }

def confirm_appointment_node(state: TriageState) -> Dict[str, Any]:
    """Nó de Aprovação Humana (HIL): Executado após a resposta do supervisor."""
    approved = state.get("human_approved")
    client_info = state.get("client_details") or {}
    scheduling = state.get("scheduling_data") or {}
    
    if approved is True:
        # Salva o agendamento no Postgres
        db = SessionLocal()
        try:
            novo_agendamento = Agendamento(
                cliente_id=client_info.get("id"),
                especialidade=scheduling.get("especialidade"),
                data_hora=f"{scheduling.get('data')} às {scheduling.get('hora')}",
                confirmado=True
            )
            db.add(novo_agendamento)
            db.commit()
            
            resp = (
                f"Sucesso! Seu agendamento de {scheduling.get('especialidade')} para o dia "
                f"{scheduling.get('data')} às {scheduling.get('hora')} foi aprovado pelo supervisor "
                "e está confirmado no sistema."
            )
            return {
                "final_response": resp,
                "human_approved": None,  # reseta para o próximo ciclo
                "scheduling_data": None,  # limpa dados
                "active_agent": None
            }
        except Exception as e:
            db.rollback()
            return {"error_message": f"Erro ao salvar agendamento: {str(e)}"}
        finally:
            db.close()
            
    elif approved is False:
        resp = "O supervisor recusou o agendamento solicitado. Por favor, selecione outro dia/horário."
        return {
            "final_response": resp,
            "human_approved": None,
            "scheduling_data": None,
            "active_agent": None
        }
        
    else:
        # Caso de segurança se o nó for invocado sem decisão setada
        return {
            "final_response": "Aguardando aprovação de um supervisor para concluir o agendamento."
        }
