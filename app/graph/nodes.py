import os
from typing import Dict, Any, Optional, List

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
    message = state.get("user_message", "").lower()
    
    # Regras determinísticas prioritárias para perguntas de horários, médicos, serviços ou preços
    schedule_keywords = ["horario", "horário", "horarios", "horários", "vaga", "vagas", "quando", "medico", "médico", "medicos", "médicos", "disponivel", "disponível", "disponiveis", "disponíveis"]
    financial_keywords = [
        "preco", "preço", "precos", "preços", "valor", "valores", "quanto custa", "tabela", "pagamento", "fatura", "cobrança",
        "servico", "serviço", "servicos", "serviços", "especialidade", "especialidades", "atendem", "oferecem", "oferece",
        "tratamento", "tratamentos", "exame", "exames", "consulta", "consultas"
    ]

    # Se a mensagem pergunta por horários ou disponibilidade de médicos, é estritamente AGENDAMENTO
    if any(k in message for k in schedule_keywords):
        return {"intent": IntentCategory.AGENDAMENTO, "error_message": None}

    # Se a mensagem pergunta por serviços, preços ou especialidades da clínica, é FINANCEIRO / CATÁLOGO DE SERVIÇOS
    if any(k in message for k in financial_keywords):
        return {"intent": IntentCategory.FINANCEIRO, "error_message": None}
        
    structured_llm = llm.with_structured_output(IntentOutput)
    
    prompt = (
        "Classifique a mensagem do usuário estritamente em uma das categorias abaixo:\n"
        "- AGENDAMENTO: Dúvidas sobre horários disponíveis, datas, disponibilidade de médicos, consulta por setor ou agendamento de consultas.\n"
        "- FINANCEIRO: Perguntas sobre serviços oferecidos, catálogo de especialidades, preços de consultas, valores, faturas ou pagamentos.\n"
        "- SUPORTE_TECNICO: Problemas operacionais, erros do sistema, bugs ou acesso.\n"
        "- OUTROS: Saudações ou dúvidas gerais.\n\n"
        f"Mensagem: {state['user_message']}"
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
    """Nó 4A: Solicita CPF para agendamentos de forma atenciosa e amigável."""
    error = state.get("error_message") or "Dados insuficientes."
    
    prompt = (
        "Você é uma recepcionista atenciosa e simpática de uma clínica médica.\n"
        "O cliente deseja realizar um agendamento, mas precisamos localizar o cadastro dele no banco de dados.\n"
        f"Detalhe interno do sistema: {error}\n\n"
        "Escreva uma resposta muito acolhedora, amigável e profissional (máximo 2 frases).\n"
        "Explique com gentileza que para dar andamento ao agendamento você precisa localizar o cadastro dele na clínica, e peça para ele enviar o CPF (apenas os números).\n"
        "REGRA OBRIGATÓRIA: Responda em TEXTO PURO (string simples). NUNCA use formatação Markdown (sem asteriscos, negrito ou cerquilhas) e NUNCA use emojis, pois a mensagem é enviada via WhatsApp/Telegram."
    )
    
    response = llm.invoke(prompt)
    return {"final_response": response.content}

def generate_final_response_node(state: TriageState) -> Dict[str, Any]:
    """Nó 4B: Responde a saudações ou dúvidas gerais com simpatia e profissionalismo."""
    details = state.get("extracted_details") or {}
    client_info = state.get("client_details") or {}
    intent = state.get("intent")
    user_msg = state.get("user_message", "")
    
    # Consulta o catálogo oficial via MCP para evitar alucinações caso a pergunta cite serviços
    catalog_info = call_mcp_tool_sync("consultar_precos")
    
    prompt = (
        "Você é uma recepcionista virtual extremamente atenciosa, simpática e profissional de uma clínica médica.\n"
        f"Mensagem do Cliente: {user_msg}\n"
        f"Intenção Detectada: {intent}\n"
        f"Dados do Cliente no Banco: {client_info}\n"
        f"Catálogo Oficial de Especialidades no Banco de Dados (MCP): {catalog_info}\n\n"
        "REGRAS DE RESPOSTA:\n"
        "1. Se o cliente estiver cumprimentando (ex: 'olá', 'boa tarde', 'você está online?'), responda com muita simpatia, confirmando que a clínica está online e pronta para ajudar.\n"
        "2. Se a mensagem for sobre serviços, especialidades ou sobre a clínica, cite APENAS e EXCLUSIVAMENTE as especialidades cadastradas no banco de dados acima. NUNCA invente especialidades extras que não estejam na lista.\n"
        "3. REGRA OBRIGATÓRIA DE FORMATAÇÃO: Responda em TEXTO PURO (string simples). NUNCA use formatação Markdown (sem asteriscos, negrito ou cerquilhas) e NUNCA use emojis, pois a mensagem é enviada via WhatsApp/Telegram."
    )
    
    response = llm.invoke(prompt)
    return {"final_response": response.content}

class SchedulingDetails(BaseModel):
    especialidade: Optional[str] = Field(None, description="Especialidade médica, ex: Cardiologista, Dermatologista, Pediatra")
    data: Optional[str] = Field(None, description="Data da consulta, ex: 10 de agosto, amanhã, próxima terça-feira")
    hora: Optional[str] = Field(None, description="Horário da consulta, ex: 14:00, 15h30")

def scheduling_agent_node(state: TriageState) -> Dict[str, Any]:
    """Sub-Agente 1: Coleta detalhes de agendamento usando ferramentas MCP da clínica e informa horários/preços."""
    message = state["user_message"]
    current_data = state.get("scheduling_data") or {}
    extracted_details = state.get("extracted_details") or {}
    
    structured_llm = llm.with_structured_output(SchedulingDetails)
    
    prompt_extract = (
        "Você é um assistente especialista em agendamentos de uma clínica médica.\n"
        "Analise a mensagem atual e extraia qualquer informação sobre especialidade, data ou hora de consulta.\n"
        f"Dados já coletados anteriormente: {current_data}\n"
        f"Dados extraídos adicionais: {extracted_details}\n"
        f"Nova Mensagem: {message}"
    )
    
    try:
        result = structured_llm.invoke(prompt_extract)
        
        if isinstance(result, dict):
            extracted = result
        else:
            extracted = result.model_dump()
            
        new_data = {}
        for key in ["especialidade", "data", "hora"]:
            val = extracted.get(key) or current_data.get(key) or extracted_details.get(key)
            if val:
                new_data[key] = val

        especialidade = new_data.get("especialidade") or extracted_details.get("especialidade")
        
        mcp_info = {}
        if especialidade:
            horarios_res = call_mcp_tool_sync("consultar_horarios", especialidade=especialidade, data=new_data.get("data"))
            if horarios_res:
                mcp_info["horarios_e_medicos"] = horarios_res
                
            preco_res = call_mcp_tool_sync("consultar_precos", especialidade=especialidade)
            if preco_res:
                mcp_info["tabela_preco"] = preco_res
                
            medicos_res = call_mcp_tool_sync("listar_medicos", especialidade=especialidade)
            if medicos_res:
                mcp_info["medicos"] = medicos_res

        # Caso tenhamos todos os 3 parâmetros completos (Especialidade, Data e Hora), vai para confirmação HIL
        if new_data.get("especialidade") and new_data.get("data") and new_data.get("hora"):
            resp = (
                f"Perfeito! Registrei os dados para o seu agendamento:\n"
                f"- Especialidade: {new_data['especialidade']}\n"
                f"- Data: {new_data['data']}\n"
                f"- Horario: {new_data['hora']}\n\n"
                "Sua solicitacao foi enviada para validacao de um supervisor. Por favor, aguarde um instante enquanto confirmamos seu horario."
            )
            return {
                "scheduling_data": new_data,
                "mcp_tool_results": mcp_info if mcp_info else None,
                "active_agent": "scheduling",
                "final_response": resp,
                "error_message": None
            }
        else:
            prompt_gen = (
                "Você é uma recepcionista virtual atenciosa de uma clínica médica.\n"
                f"Mensagem do cliente: {message}\n"
                f"Especialidade identificada: {especialidade}\n"
                f"Informações oficiais do sistema (MCP Server): {mcp_info}\n\n"
                "Instruções de resposta:\n"
                "1. Se as informações do MCP Server indicarem que NÃO HÁ médicos cadastrados (`possui_medicos: False` ou `medicos_disponiveis: []`) para a especialidade solicitada:\n"
                "   - É ESSENCIAL E OBRIGATÓRIO informar ao cliente com clareza e gentileza que no momento não temos médicos cadastrados/disponíveis no sistema para essa especialidade na clínica.\n"
                "   - Pergunte se ele gostaria de agendar ou verificar outra especialidade (ex: Cardiologia, Dermatologia, Pediatria, Ortopedia).\n"
                "2. Se HOUVER médicos e horários disponíveis:\n"
                "   - Informe com gentileza os médicos disponíveis da equipe (ex: Dr. Carlos Eduardo) e os horários livres para atendimento (ex: 08:30, 10:00, 14:00, 15:30 e 16:30).\n"
                "   - Mencione também o valor da consulta em Reais (ex: R$ 250,00) e a duração em minutos.\n"
                "   - Peça para o cliente informar a data e o horário de sua preferência para realizar a marcação.\n"
                "3. REGRA OBRIGATÓRIA: Responda estritamente em TEXTO PURO (string simples). NUNCA utilize formatação Markdown (sem asteriscos *, negrito, itálico, cerquilhas # ou marcadores especiais) e NUNCA utilize nenhum tipo de emoji, pois as mensagens são enviadas via WhatsApp/Telegram."
            )
            llm_response = llm.invoke(prompt_gen)

            return {
                "scheduling_data": new_data,
                "mcp_tool_results": mcp_info if mcp_info else None,
                "active_agent": "scheduling",
                "final_response": llm_response.content,
                "error_message": None
            }

            
    except Exception as e:
        return {"error_message": f"Erro no agendador: {str(e)}"}

SPECIALTY_MAP = {
    "cardio": "Cardiologia",
    "cardiologia": "Cardiologia",
    "cardiologista": "Cardiologia",
    "dermato": "Dermatologia",
    "dermatologia": "Dermatologia",
    "dermatologista": "Dermatologia",
    "pediatra": "Pediatria",
    "pediatria": "Pediatria",
    "ortoped": "Ortopedia",
    "ortopedia": "Ortopedia",
    "ortopedista": "Ortopedia",
}

def extract_specialties_from_text(text: str) -> List[str]:
    """Extrai todas as especialidades mencionadas na mensagem com base em raízes e sinônimos."""
    msg_lower = text.lower()
    found = []
    for key, norm_val in SPECIALTY_MAP.items():
        if key in msg_lower and norm_val not in found:
            found.append(norm_val)
    return found

def financial_agent_node(state: TriageState) -> Dict[str, Any]:
    """Sub-Agente 2: Trata de faturas, valores e preços de consultas usando ferramentas MCP em texto puro com filtro específico."""
    message = state["user_message"]
    extracted_details = state.get("extracted_details") or {}
    
    requested_specialties = extract_specialties_from_text(message)
    if not requested_specialties and extracted_details.get("especialidade"):
        requested_specialties = [extracted_details["especialidade"]]

    mcp_info = {}
    if requested_specialties:
        precos_filtrados = []
        for esp in requested_specialties:
            p = call_mcp_tool_sync("consultar_precos", especialidade=esp)
            if p:
                if isinstance(p, list):
                    precos_filtrados.extend(p)
                else:
                    precos_filtrados.append(p)
        mcp_info["precos_oficiais"] = precos_filtrados
        mcp_info["especialidades_solicitadas"] = requested_specialties
    else:
        precos = call_mcp_tool_sync("consultar_precos")
        mcp_info["precos_oficiais"] = precos

    prompt = (
        "Você é o Sub-Agente Especialista em Serviços e Tabela de Preços da clínica médica.\n"
        f"Mensagem do cliente: {message}\n"
        f"Dados oficiais do banco de dados (MCP Server): {mcp_info}\n"
        f"Especialidades especificamente solicitadas: {requested_specialties if requested_specialties else 'Todas'}\n\n"
        "REGRAS DE OURO E ANTI-ALUCINAÇÃO (ESTRITAMENTE OBRIGATÓRIAS):\n"
        "1. Responda ao cliente informando APENAS e EXCLUSIVAMENTE as especialidades e serviços retornados nos dados oficiais do banco (MCP Server) acima.\n"
        "2. É RIGOROSAMENTE PROIBIDO inventar, supor ou mencionar especialidades ou exames que NÃO estejam na lista oficial do banco (ex: NUNCA mencione Odontologia, Neurologia, Oftalmologia se não constarem nos dados).\n"
        "3. Se o cliente solicitou uma especialidade que NÃO existe no catálogo do banco, explique educadamente que a clínica não atende essa especialidade e liste apenas as especialidades oficiais atendidas.\n"
        "4. Se o cliente pediu a lista geral de serviços/preços, liste todas as especialidades cadastradas no banco com seus respectivos valores em Reais (ex: R$ 250,00) e duração em minutos.\n"
        "5. Pergunte com gentileza se o cliente gostaria de agendar uma consulta para alguma dessas especialidades ou consultar os horários disponíveis.\n"
        "6. REGRA OBRIGATÓRIA DE FORMATAÇÃO: Responda estritamente em TEXTO PURO (string simples). NUNCA utilize formatação Markdown (sem asteriscos *, negrito, itálico, cerquilhas #) e NUNCA utilize nenhum tipo de emoji, pois a resposta é enviada via WhatsApp/Telegram."
    )
    
    response = llm.invoke(prompt)
    return {
        "active_agent": "financial",
        "mcp_tool_results": mcp_info,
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
