import os
import re
from datetime import date, timedelta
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

class IntentOutput(BaseModel):
    category: IntentCategory = Field(description="A categoria de intenção detectada")

def classify_intent_node(state: TriageState) -> Dict[str, Any]:
    """Nó 1: Classifica a intenção do cliente a partir da mensagem."""
    message = state.get("user_message", "").strip().lower()
    
    # 1. Palavras-chave de confirmação mantêm fluxo de agendamento ativo
    confirm_keywords = ["sim", "confirmar", "confirmo", "pode ser", "isso mesmo", "por favor", "quero", "aceito", "ok", "pode agendar", "quero sim", "com certeza", "agendar"]
    if any(message == k or message.startswith(k + " ") for k in confirm_keywords):
        return {"intent": IntentCategory.AGENDAMENTO, "error_message": None}
    
    # 2. Palavras-chave de agendamento e exames
    schedule_keywords = [
        "horario", "horário", "horarios", "horários", "vaga", "vagas", "quando", "medico", "médico", 
        "medicos", "médicos", "disponivel", "disponível", "disponiveis", "disponíveis", "agendar", "exame", "exames", "marcação", "marcar"
    ]
    
    # 3. Palavras-chave de serviços e financeiro
    financial_keywords = [
        "preco", "preço", "precos", "preços", "valor", "valores", "quanto custa", "tabela", "pagamento", "fatura", "cobrança",
        "servico", "serviço", "servicos", "serviços", "especialidade", "especialidades", "atendem", "oferecem", "oferece",
        "tratamento", "tratamentos", "consulta", "consultas"
    ]

    # Se a mensagem pergunta por horários, exames ou agendamento, é estritamente AGENDAMENTO
    if any(k in message for k in schedule_keywords):
        return {"intent": IntentCategory.AGENDAMENTO, "error_message": None}

    # Se a mensagem pergunta por serviços, preços ou especialidades da clínica, é FINANCEIRO / CATÁLOGO DE SERVIÇOS
    if any(k in message for k in financial_keywords):
        return {"intent": IntentCategory.FINANCEIRO, "error_message": None}
        
    structured_llm = llm.with_structured_output(IntentOutput)
    
    prompt = (
        "Classifique a mensagem do usuário estritamente em uma das categorias abaixo:\n"
        "- AGENDAMENTO: Dúvidas sobre horários disponíveis, datas, disponibilidade de médicos, marcação ou agendamento de consultas e exames.\n"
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
                "error_message": f"Nenhum cliente ativo localizado com o CPF: {documento}"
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
        "Você é a assistente virtual de atendimento de uma clínica médica.\n"
        "O cliente deseja agendar uma consulta, mas precisamos do CPF dele para localizar o cadastro.\n"
        f"Detalhes do sistema: {error}\n\n"
        "Instruções:\n"
        "- Responda de forma breve, gentil e direta (no máximo 2 frases).\n"
        "- Explique que para prosseguir com o agendamento você precisa do CPF para localizar o cadastro na clínica.\n"
        "- NUNCA use expressões como 'Prezado cliente' ou saudações corporativas longas.\n"
        "- REGRA OBRIGATÓRIA: Responda em TEXTO PURO (string simples). NUNCA use formatação Markdown (sem asteriscos, negrito ou cerquilhas) e NUNCA use emojis."
    )
    
    response = llm.invoke(prompt)
    return {"final_response": response.content}

def generate_final_response_node(state: TriageState) -> Dict[str, Any]:
    """Nó 4B: Responde a saudações ou dúvidas gerais com simpatia e profissionalismo."""
    client_info = state.get("client_details") or {}
    intent = state.get("intent")
    user_msg = state.get("user_message", "")
    
    # Consulta o catálogo oficial via MCP para evitar alucinações caso a pergunta cite serviços
    catalog_info = call_mcp_tool_sync("consultar_precos")
    
    prompt = (
        "Você é a assistente de atendimento virtual da clínica médica.\n"
        f"Mensagem do Cliente: {user_msg}\n"
        f"Intenção Detectada: {intent}\n"
        f"Dados do Cliente no Banco: {client_info}\n"
        f"Catálogo Oficial de Especialidades no Banco de Dados (MCP): {catalog_info}\n\n"
        "REGRAS DE RESPOSTA:\n"
        "1. Responda como uma pessoa real no atendimento por chat: de forma leve, curta e acolhedora.\n"
        "2. Se o cliente estiver apenas cumprimentando (ex: 'olá', 'boa tarde'), responda com simpatia e pergunte como pode ajudar.\n"
        "3. Se o cliente perguntar o que a clínica faz ou quais serviços oferece, liste APENAS e EXCLUSIVAMENTE as especialidades cadastradas no catálogo acima usando formato de lista (- Especialidade: valor).\n"
        "4. NUNCA use linguagem formal pesada como 'Prezado cliente' ou 'Estimado'.\n"
        "5. REGRA OBRIGATÓRIA DE FORMATAÇÃO: Responda em TEXTO PURO (string simples). NUNCA use formatação Markdown (sem asteriscos, negrito ou cerquilhas) e NUNCA use emojis."
    )
    
    response = llm.invoke(prompt)
    return {"final_response": response.content}

def is_valid_date_format(data_str: Optional[str]) -> bool:
    """Valida se a string representa uma data real e descarta perguntas ou frases aleatórias."""
    if not data_str or not isinstance(data_str, str):
        return False
    s = data_str.strip().lower()
    
    # Se contiver interrogação, palavras de dúvida ou termos genéricos de busca, rejeita
    invalid_keywords = [
        "quais", "quaisquer", "qual", "data", "datas", "disponivel", "disponível", 
        "disponiveis", "disponíveis", "hoje?", "amanhã?", "dia", "dias", "quando"
    ]
    if "?" in s or any(k in s for k in invalid_keywords):
        return False
        
    # Aceita formato DD/MM/YYYY, DD/MM, YYYY-MM-DD ou palavras relativas limpas
    if re.match(r'^\d{1,2}[/\-]\d{1,2}([/\-]\d{2,4})?$', s) or re.match(r'^\d{4}-\d{2}-\d{2}$', s):
        return True
        
    if s in ["hoje", "amanhã", "amanha"]:
        return True
        
    return False

class SchedulingDetails(BaseModel):
    especialidade: Optional[str] = Field(None, description="Especialidade médica, ex: Cardiologia, Dermatologia, Pediatria, Ortopedia")
    data: Optional[str] = Field(None, description="Data da consulta, ex: 10/08/2026, amanhã, próxima terça-feira")
    hora: Optional[str] = Field(None, description="Horário da consulta, ex: 14:00, 15:30")

def scheduling_agent_node(state: TriageState) -> Dict[str, Any]:
    """Sub-Agente 1: Coleta detalhes de agendamento usando ferramentas MCP da clínica e informa horários/preços."""
    message = state["user_message"]
    current_data = state.get("scheduling_data") or {}
    extracted_details = state.get("extracted_details") or {}
    client_verified = state.get("client_verified")
    client_info = state.get("client_details") or {}
    
    # ─── CAMADA 1: EXTRAÇÃO DETERMINÍSTICA EM PYTHON (0 TOKENS) ───
    
    # 1. Especialidade via SPECIALTY_MAP
    specialties_found = extract_specialties_from_text(message)
    det_especialidade = specialties_found[0] if specialties_found else None
    
    # 2. Hora via regex (padrões: 14:00, 14h, 14h30, 15:30)
    hora_match = re.search(r'(\d{1,2})\s*[h:]\s*(\d{2})?', message.lower())
    det_hora = None
    if hora_match:
        h = hora_match.group(1).zfill(2)
        m = hora_match.group(2) or "00"
        det_hora = f"{h}:{m}"
    
    # 3. Data via keywords ("amanhã", "hoje", "dd/mm/yyyy")
    det_data = None
    msg_lower = message.lower()
    if "amanhã" in msg_lower or "amanha" in msg_lower:
        det_data = (date.today() + timedelta(days=1)).strftime("%d/%m/%Y")
    elif "hoje" in msg_lower:
        det_data = date.today().strftime("%d/%m/%Y")
    else:
        data_match = re.search(r'(\d{1,2})[/\-](\d{1,2})(?:[/\-](\d{2,4}))?', message)
        if data_match:
            day = data_match.group(1).zfill(2)
            month = data_match.group(2).zfill(2)
            year = data_match.group(3) or str(date.today().year)
            if len(year) == 2:
                year = "20" + year
            det_data = f"{day}/{month}/{year}"

    # ─── CAMADA 2: LLM PARA EXTRAIR O QUE O REGEX NÃO PEGAR ───
    structured_llm = llm.with_structured_output(SchedulingDetails)
    prompt_extract = (
        "Analise a mensagem e extraia a especialidade médica, data ou horário caso mencionados.\n"
        f"Dados já conhecidos: {current_data}\n"
        f"Mensagem: {message}"
    )
    
    llm_extracted = {}
    try:
        res = structured_llm.invoke(prompt_extract)
        if isinstance(res, dict):
            llm_extracted = res
        elif hasattr(res, "model_dump"):
            llm_extracted = res.model_dump()
    except Exception:
        pass

    # ─── MERGE COM PRIORIDADE DETERMINÍSTICA E SANITIZAÇÃO ───
    new_data = {}
    
    # Normaliza especialidade vinda do LLM se houver
    llm_esp = llm_extracted.get("especialidade")
    if llm_esp and not det_especialidade:
        norm = extract_specialties_from_text(llm_esp)
        if norm:
            det_especialidade = norm[0]

    new_data["especialidade"] = det_especialidade or llm_extracted.get("especialidade") or current_data.get("especialidade") or extracted_details.get("especialidade")
    
    # Sanitização estrita de data: só aceita se for uma data válida real!
    raw_data = det_data or llm_extracted.get("data") or current_data.get("data") or extracted_details.get("data")
    if raw_data and is_valid_date_format(str(raw_data)):
        new_data["data"] = str(raw_data)
    else:
        new_data["data"] = None

    new_data["hora"] = det_hora or llm_extracted.get("hora") or current_data.get("hora") or extracted_details.get("hora")

    especialidade = new_data.get("especialidade")
    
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

    # Se um CPF foi fornecido mas não foi localizado no banco
    if client_verified is False and state.get("error_message") and "Nenhum cliente" in str(state.get("error_message")):
        resp = f"Não localizamos um cadastro ativo na clínica com o CPF informado. Para realizar agendamentos, você precisa estar cadastrado. Deseja verificar se o número foi digitado corretamente?"
        return {
            "scheduling_data": new_data,
            "mcp_tool_results": mcp_info if mcp_info else None,
            "active_agent": "scheduling",
            "final_response": resp,
            "error_message": None
        }

    # ─── TRAVA DE SEGURANÇA HIL: 3 campos completos E cliente verificado ───
    has_all_fields = new_data.get("especialidade") and new_data.get("data") and new_data.get("hora")

    if has_all_fields:
        if client_verified is True and client_info.get("nome"):
            nome_cliente = client_info.get("nome")
            resp = (
                f"Excelente! Registrei os dados do seu agendamento:\n"
                f"- Cliente: {nome_cliente}\n"
                f"- Especialidade: {new_data['especialidade']}\n"
                f"- Data: {new_data['data']}\n"
                f"- Horário: {new_data['hora']}\n\n"
                "Sua solicitação foi enviada para confirmação do nosso supervisor. Por favor, aguarde um instante."
            )
            return {
                "scheduling_data": new_data,
                "mcp_tool_results": mcp_info if mcp_info else None,
                "active_agent": "scheduling",
                "final_response": resp,
                "error_message": None
            }
        else:
            resp = (
                f"Ótimo! Já selecionei os detalhes da sua consulta:\n"
                f"- Especialidade: {new_data['especialidade']}\n"
                f"- Data: {new_data['data']}\n"
                f"- Horário: {new_data['hora']}\n\n"
                "Para concluir a marcação no sistema, por favor informe o seu CPF (apenas os números) para localizarmos o seu cadastro na clínica."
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
            "Você é a assistente de agendamentos de uma clínica médica.\n"
            f"Mensagem do cliente: {message}\n"
            f"Especialidade identificada: {especialidade}\n"
            f"Dados já coletados até agora: {new_data}\n"
            f"Informações oficiais do sistema (MCP Server): {mcp_info}\n\n"
            "ORIENTAÇÕES DIDÁTICAS DE RESPOSTA:\n"
            "1. Responda como uma pessoa real de atendimento: de forma clara, gentil e direta (máximo 3 a 4 frases).\n"
            "2. Se o cliente perguntar 'quais as datas disponíveis', 'quais dias atendem' ou 'quando posso agendar':\n"
            "   - Explique de forma simples e didática: 'Nossa clínica atende de segunda a sexta-feira em dias úteis. Você pode escolher qualquer data de sua preferência (por exemplo: amanhã, próxima segunda-feira ou uma data específica como 15/08/2026).'\n"
            "   - Liste os médicos e os horários livres disponíveis para a especialidade.\n"
            "   - Pergunte qual a data e o horário de preferência dele.\n"
            "3. Se o cliente tiver fornecido especialidade e horário mas faltar a data, peça a data com gentileza.\n"
            "4. NUNCA use linguagem formal pesada como 'Prezado cliente' ou 'Olá, obrigado por entrar em contato'.\n"
            "5. REGRA OBRIGATÓRIA DE FORMATAÇÃO: Responda estritamente em TEXTO PURO (string simples). NUNCA utilize formatação Markdown (sem asteriscos *, negrito, itálico, cerquilhas #) e NUNCA utilize nenhum tipo de emoji."
        )
        llm_response = llm.invoke(prompt_gen)

        return {
            "scheduling_data": new_data,
            "mcp_tool_results": mcp_info if mcp_info else None,
            "active_agent": "scheduling",
            "final_response": llm_response.content,
            "error_message": None
        }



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
        "Você é a assistente da clínica médica respondendo sobre serviços e tabela de preços.\n"
        f"Mensagem do cliente: {message}\n"
        f"Dados oficiais do banco de dados (MCP Server): {mcp_info}\n"
        f"Especialidades especificamente solicitadas: {requested_specialties if requested_specialties else 'Todas'}\n\n"
        "INSTRUÇÕES DE RESPOSTA:\n"
        "1. Responda como uma pessoa real conversando por chat: de forma breve, acolhedora e direta (máximo 3 a 4 frases).\n"
        "2. NUNCA use termos formais como 'Prezado cliente', 'Prezado(a)' ou linguagem de e-mail corporativo.\n"
        "3. Liste as especialidades solicitadas ou a tabela completa de forma organizada usando itens com travessão:\n"
        "   - Especialidade: R$ Valor (Duração min)\n"
        "4. É RIGOROSAMENTE PROIBIDO inventar especialidades que NÃO estejam nos dados oficiais acima.\n"
        "5. Pergunte com gentileza se o cliente gostaria de verificar horários ou agendar uma consulta.\n"
        "6. REGRA OBRIGATÓRIA DE FORMATAÇÃO: Responda em TEXTO PURO (string simples). NUNCA use formatação Markdown (sem asteriscos *, negrito, itálico, cerquilhas #) e NUNCA use emojis."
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
                f"Tudo certo! Seu agendamento de {scheduling.get('especialidade')} para o dia "
                f"{scheduling.get('data')} às {scheduling.get('hora')} foi aprovado pelo supervisor "
                "e está confirmado em nosso sistema."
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
        resp = "O supervisor não pôde aprovar este horário no momento. Por favor, escolha outro dia ou horário de sua preferência."
        return {
            "final_response": resp,
            "human_approved": None,
            "scheduling_data": None,
            "active_agent": None
        }
        
    else:
        return {
            "final_response": "Aguardando aprovação de um supervisor para concluir o agendamento."
        }

