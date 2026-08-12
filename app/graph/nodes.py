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
MODEL = "llama-3.1-8b-instant"
llm = ChatGroq(
    model=MODEL,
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

def _weekday_name(d: date) -> str:
    """Retorna o nome do dia da semana em português."""
    days = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
    return days[d.weekday()]

def _generate_date_examples() -> str:
    """Gera 3 exemplos de datas úteis próximas para orientar o cliente."""
    examples = []
    current = date.today() + timedelta(days=1)
    while len(examples) < 3:
        if current.weekday() < 5:  # Apenas dias úteis
            examples.append(f"{current.strftime('%d/%m/%Y')} ({_weekday_name(current)})")
        current += timedelta(days=1)
    return ", ".join(examples)

def _resolve_weekday(text: str) -> Optional[str]:
    """Resolve referências a dias da semana (ex: 'segunda', 'próxima terça-feira') para a data real correspondente."""
    weekday_map = {
        "segunda-feira": 0, "segunda": 0,
        "terça-feira": 1, "terca-feira": 1, "terça": 1, "terca": 1,
        "quarta-feira": 2, "quarta": 2,
        "quinta-feira": 3, "quinta": 3,
        "sexta-feira": 4, "sexta": 4,
    }
    msg_lower = text.lower()
    for name, target_weekday in sorted(weekday_map.items(), key=lambda x: -len(x[0])):
        if name in msg_lower:
            today = date.today()
            days_ahead = target_weekday - today.weekday()
            if days_ahead <= 0:
                days_ahead += 7
            target_date = today + timedelta(days=days_ahead)
            return target_date.strftime("%d/%m/%Y")
    return None


class IntentOutput(BaseModel):
    category: IntentCategory = Field(description="A categoria de intenção detectada")

def classify_intent_node(state: TriageState) -> Dict[str, Any]:
    """Nó 1: Classifica a intenção do cliente a partir da mensagem."""
    message = state.get("user_message", "").strip().lower()
    
    # 1. Palavras-chave de serviços e financeiro têm prioridade se houver pergunta explícita sobre preço/fatura/valor
    financial_keywords = [
        "preco", "preço", "precos", "preços", "valor", "valores", "quanto custa", "tabela", "pagamento", "fatura", "cobrança",
        "servico", "serviço", "servicos", "serviços"
    ]
    if any(k in message for k in financial_keywords) and not any(k in message for k in ["agendar", "marcação", "marcar", "vaga", "horario", "horário"]):
        return {"intent": IntentCategory.FINANCEIRO, "error_message": None}

    # 2. Palavras-chave de confirmação mantêm fluxo de agendamento ativo
    confirm_keywords = ["sim", "confirmar", "confirmo", "pode ser", "isso mesmo", "aceito", "ok", "pode agendar", "quero sim", "quero agendar", "com certeza", "agendar"]
    if any(message == k or message.startswith(k + " ") for k in confirm_keywords):
        return {"intent": IntentCategory.AGENDAMENTO, "error_message": None}
    
    # 3. Palavras-chave de agendamento e exames
    schedule_keywords = [
        "horario", "horário", "horarios", "horários", "vaga", "vagas", "quando", "medico", "médico", 
        "medicos", "médicos", "disponivel", "disponível", "disponiveis", "disponíveis", "agendar", "exame", "exames", "marcação", "marcar"
    ]
    if any(k in message for k in schedule_keywords):
        return {"intent": IntentCategory.AGENDAMENTO, "error_message": None}

        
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


class RegistrationDetails(BaseModel):
    nome: Optional[str] = Field(None, description="Nome completo do cliente")
    email: Optional[str] = Field(None, description="Email do cliente")

def extract_entities_node(state: TriageState) -> Dict[str, Any]:
    """Nó 2: Extrai dados estruturados específicos da mensagem (incluindo dados de cadastro se houver)."""
    message = state["user_message"]
    registration_pending = state.get("registration_pending")
    
    # Se há um cadastro em andamento, tenta extrair Nome e Email
    if registration_pending:
        structured_llm = llm.with_structured_output(RegistrationDetails)
        prompt_reg = (
            "O cliente está preenchendo seu cadastro. Extraia o nome completo e o email da mensagem.\n"
            "Se apenas um deles estiver presente, extraia apenas o que encontrar.\n"
            f"Mensagem: {message}"
        )
        try:
            res = structured_llm.invoke(prompt_reg)
            reg_dict = res.model_dump() if hasattr(res, "model_dump") else (res if isinstance(res, dict) else dict(res))
            existing_reg = state.get("registration_data") or {}
            
            merged_reg = {
                "nome": reg_dict.get("nome") or existing_reg.get("nome"),
                "email": reg_dict.get("email") or existing_reg.get("email"),
                "documento": existing_reg.get("documento")
            }
            return {
                "extracted_details": {"documento": existing_reg.get("documento")},
                "registration_data": merged_reg,
                "error_message": None
            }
        except Exception:
            pass
    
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
    
    # Remove prefixo "dia" se seguido de espaço/números (ex: "dia 15/08" -> "15/08")
    s = re.sub(r'^dia\s+', '', s)
    
    # Se contiver interrogação, palavras de dúvida ou termos genéricos de busca, rejeita
    invalid_keywords = [
        "quais", "quaisquer", "qual", "data", "datas", "disponivel", "disponível", 
        "disponiveis", "disponíveis", "hoje?", "amanhã?", "dias", "quando"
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

def is_valid_time_format(val: Optional[str]) -> bool:
    """Valida se uma string está no formato de horário HH:MM (ex: 10:00, 14:30)."""
    if not val:
        return False
    val_str = str(val).strip()
    return bool(re.match(r'^(?:[01]?\d|2[0-3]):[0-5]\d$', val_str))

def register_client_node(state: TriageState) -> Dict[str, Any]:
    """Nó de cadastro conversacional: Registra um novo cliente via MCP acumulando Nome, Email e CPF turno a turno."""
    extracted = state.get("extracted_details") or {}
    reg_data = dict(state.get("registration_data") or {})
    
    # 1. Extração / Acúmulo do Nome
    if extracted.get("nome_cliente") and not reg_data.get("nome"):
        reg_data["nome"] = extracted.get("nome_cliente")
    elif extracted.get("nome") and not reg_data.get("nome"):
        reg_data["nome"] = extracted.get("nome")
    elif not reg_data.get("nome"):
        msg = state.get("user_message", "").strip()
        if len(msg) >= 3 and not msg.isdigit() and "@" not in msg and "cpf" not in msg.lower() and "não" not in msg.lower():
            reg_data["nome"] = msg

    # 2. Extração / Acúmulo do Email
    if extracted.get("email") and not reg_data.get("email"):
        reg_data["email"] = extracted.get("email")
    else:
        msg = state.get("user_message", "")
        email_match = re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', msg)
        if email_match:
            reg_data["email"] = email_match.group(0)

    # 3. Extração / Acúmulo do CPF (documento)
    if extracted.get("documento") and not reg_data.get("documento"):
        reg_data["documento"] = extracted.get("documento")
    else:
        msg = state.get("user_message", "")
        cpf_match = re.search(r'\b\d{11}\b', msg)
        if cpf_match:
            reg_data["documento"] = cpf_match.group(0)
            
    nome = reg_data.get("nome")
    email = reg_data.get("email")
    documento = reg_data.get("documento")
    
    missing = []
    if not nome:
        missing.append("nome completo")
    if not email:
        missing.append("e-mail")
    if not documento:
        missing.append("CPF (apenas os 11 números)")
        
    if missing:
        faltam = " e ".join(missing)
        nome_str = f", {nome}" if nome else ""
        resp = f"Obrigado{nome_str}! Para concluir o seu cadastro na clínica, por favor informe o seu {faltam}."
        return {
            "final_response": resp,
            "registration_pending": True,
            "registration_data": reg_data,
            "active_agent": "scheduling"
        }
    
    res = call_mcp_tool_sync("cadastrar_cliente", nome=nome, email=email, documento=documento)
    
    if res and res.get("sucesso"):
        cliente_info = res.get("cliente", {})
        resp = (
            f"Excelente, {nome}! Seu cadastro foi realizado com sucesso em nossa clínica. "
            "Sua solicitação de agendamento foi enviada para confirmação da nossa recepção. Por favor, aguarde um instante."
        )
        return {
            "final_response": resp,
            "client_verified": True,
            "client_details": {
                "id": cliente_info.get("id"),
                "nome": cliente_info.get("nome"),
                "email": cliente_info.get("email"),
                "ativo": True,
                "documento": documento
            },
            "registration_pending": False,
            "registration_data": None,
            "active_agent": "scheduling"
        }
    else:
        erro = res.get("erro", "Falha no sistema") if res else "Erro de comunicação com o servidor MCP"
        resp = f"Não foi possível concluir o cadastro: {erro}. Por favor, verifique os dados e tente novamente."
        return {
            "final_response": resp,
            "registration_pending": True,
            "registration_data": reg_data,
            "active_agent": "scheduling"
        }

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
    
    # 3. Data via keywords ("amanhã", "hoje", dias da semana ou "dd/mm/yyyy")
    det_data = None
    msg_lower = message.lower()
    if "amanhã" in msg_lower or "amanha" in msg_lower:
        det_data = (date.today() + timedelta(days=1)).strftime("%d/%m/%Y")
    elif "hoje" in msg_lower:
        det_data = date.today().strftime("%d/%m/%Y")
    elif _resolve_weekday(msg_lower):
        det_data = _resolve_weekday(msg_lower)
    else:
        msg_for_date = re.sub(r'\bdia\s+', '', msg_lower)
        data_match = re.search(r'(\d{1,2})[/\-](\d{1,2})(?:[/\-](\d{2,4}))?', msg_for_date)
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

    # ─── MERGE COM PRIORIDADE DETERMINÍSTICA E SANITIZAÇÃO ───
    new_data = {}
    
    # Normaliza especialidade vinda do LLM se houver
    llm_esp = llm_extracted.get("especialidade")
    if llm_esp and not det_especialidade:
        norm = extract_specialties_from_text(llm_esp)
        if norm:
            det_especialidade = norm[0]

    new_data["especialidade"] = det_especialidade or llm_extracted.get("especialidade") or current_data.get("especialidade") or extracted_details.get("especialidade")

    # Detecção de consulta informativa de horários (não é um re-agendamento)
    is_info_query = any(k in msg_lower for k in [
        "quais horários", "quais horarios", "horários disponíveis", "horarios disponiveis",
        "que horas", "quando posso", "tem horário", "tem horario",
        "mostrar horários", "mostrar horarios", "listar horários", "listar horarios"
    ])
    
    # Sanitização estrita de data: só aceita se for uma data válida real!
    raw_data = det_data or llm_extracted.get("data") or (None if is_info_query else current_data.get("data")) or extracted_details.get("data")
    if raw_data and is_valid_date_format(str(raw_data)):
        new_data["data"] = str(raw_data)
    else:
        new_data["data"] = None

    # Sanitização estrita de horário: só aceita se for no formato HH:MM!
    raw_hora = det_hora or (None if is_info_query else llm_extracted.get("hora")) or (None if is_info_query else current_data.get("hora")) or (None if is_info_query else extracted_details.get("hora"))
    if raw_hora and is_valid_time_format(str(raw_hora)):
        new_data["hora"] = str(raw_hora)
    else:
        new_data["hora"] = None

    especialidade = new_data.get("especialidade")
    
    mcp_info = {}
    
    # 1. Busca por CPF na mensagem se não foi extraído anteriormente
    documento = (state.get("extracted_details") or {}).get("documento") or (state.get("client_details") or {}).get("documento")
    if not documento:
        cpf_match = re.search(r'\b\d{11}\b', message)
        if cpf_match:
            documento = cpf_match.group(0)

    # 2. Chamada MCP para Histórico do Cliente se houver CPF ou solicitação explícita
    hist_keywords = [
        "histórico", "historico", "agendamentos", "consultas marcadas",
        "minhas consultas", "meus agendamentos", "tenho consulta",
        "consulta marcada", "minha agenda", "minhas marcações"
    ]
    if any(k in msg_lower for k in hist_keywords) and documento:
        hist_res = call_mcp_tool_sync("historico_agendamentos", documento=documento)
        if hist_res:
            mcp_info["historico_cliente"] = hist_res

    # 3. Chamadas MCP para Horários, Preços e Médicos
    if especialidade:
        horarios_res = call_mcp_tool_sync("consultar_horarios", especialidade=especialidade, data=new_data.get("data"), documento=documento)
        if horarios_res:
            mcp_info["horarios_e_medicos"] = horarios_res
            
        preco_res = call_mcp_tool_sync("consultar_precos", especialidade=especialidade)
        if preco_res:
            mcp_info["tabela_preco"] = preco_res
            
        medicos_res = call_mcp_tool_sync("listar_medicos", especialidade=especialidade)
        if medicos_res:
            mcp_info["medicos"] = medicos_res
    elif "médico" in msg_lower or "medico" in msg_lower or "doutor" in msg_lower:
        medicos_res = call_mcp_tool_sync("listar_medicos")
        if medicos_res:
            mcp_info["medicos"] = medicos_res

    # Se o cliente não tiver CPF ou informar que não tem cadastro, oferece cadastro conversacional
    no_cpf_keywords = [
        "não tenho cpf", "nao tenho cpf", "não sou cadastrado", "nao sou cadastrado",
        "não tenho cadastro", "nao tenho cadastro", "primeira vez", "nunca consultei",
        "nunca fiz cadastro", "não sou cliente", "nao sou cliente", "sem cpf"
    ]
    is_no_cpf = any(k in message.lower() for k in no_cpf_keywords) or (
        client_verified is False and state.get("error_message") and "Nenhum cliente" in str(state.get("error_message"))
    )

    if is_no_cpf:
        documento = (state.get("extracted_details") or {}).get("documento", "")
        resp = (
            "Sem problemas! Posso realizar o seu cadastro na clínica agora mesmo. "
            "Para isso, por favor informe o seu nome completo e o seu e-mail."
        )
        return {
            "scheduling_data": new_data,
            "mcp_tool_results": mcp_info if mcp_info else None,
            "active_agent": "scheduling",
            "final_response": resp,
            "error_message": None,
            "registration_pending": True,
            "registration_data": {"documento": documento}
        }

    # ─── TRAVA DE SEGURANÇA HIL: 3 campos completos E cliente verificado ───
    has_all_fields = new_data.get("especialidade") and new_data.get("data") and new_data.get("hora")

    if has_all_fields:
        if client_verified is True and client_info.get("nome"):
            # ─── VALIDAÇÃO DE CONFLITO ANTES DE ENVIAR PARA HIL ───
            horarios_check = call_mcp_tool_sync(
                "consultar_horarios",
                especialidade=new_data["especialidade"],
                data=new_data["data"],
                documento=documento
            )
            if isinstance(horarios_check, list) and len(horarios_check) > 0:
                item = horarios_check[0]
                if isinstance(item, dict) and "text" in item:
                    try:
                        import json
                        horarios_check = json.loads(item["text"])
                    except Exception:
                        horarios_check = item
                elif isinstance(item, dict):
                    horarios_check = item
            elif isinstance(horarios_check, dict) and "text" in horarios_check:
                try:
                    import json
                    horarios_check = json.loads(horarios_check["text"])
                except Exception:
                    pass

            horarios_livres = horarios_check.get("horarios_livres", []) if isinstance(horarios_check, dict) else []
            horarios_ocupados = horarios_check.get("horarios_ocupados", []) if isinstance(horarios_check, dict) else []
            
            if new_data["hora"] in horarios_ocupados or (horarios_livres and new_data["hora"] not in horarios_livres):
                resp = (
                    f"O horário {new_data['hora']} para {new_data['especialidade']} "
                    f"no dia {new_data['data']} não está disponível.\n"
                    f"Horários livres para este dia: {', '.join(horarios_livres)}.\n"
                    "Por favor, escolha um dos horários acima para agendarmos."
                )
                new_data["hora"] = None
                return {
                    "scheduling_data": new_data,
                    "mcp_tool_results": horarios_check,
                    "active_agent": "scheduling",
                    "final_response": resp,
                    "error_message": None,
                    "client_verified": client_verified,
                    "client_details": client_info
                }
                new_data["hora"] = None
                return {
                    "scheduling_data": new_data,
                    "mcp_tool_results": horarios_check,
                    "active_agent": "scheduling",
                    "final_response": resp,
                    "error_message": None,
                    "client_verified": client_verified,
                    "client_details": client_info
                }

            nome_cliente = client_info.get("nome")
            resp = (
                f"Excelente, {nome_cliente}! Registrei os detalhes do seu agendamento:\n"
                f"- Especialidade: {new_data['especialidade']}\n"
                f"- Data: {new_data['data']}\n"
                f"- Horário: {new_data['hora']}\n\n"
                "Sua solicitação foi enviada para confirmação da nossa recepção. Por favor, aguarde um instante."
            )
            return {
                "scheduling_data": new_data,
                "mcp_tool_results": mcp_info if mcp_info else None,
                "active_agent": "scheduling",
                "final_response": resp,
                "error_message": None,
                "client_verified": client_verified,
                "client_details": client_info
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
                "error_message": None,
                "client_verified": client_verified,
                "client_details": client_info
            }
    else:
        is_rec = state.get("is_receptionist", False)
        
        if is_rec:
            prompt_gen = (
                "MODO DE OPERAÇÃO: COPILOTO DA RECEPÇÃO DA CLÍNICA (Equipe Interna).\n"
                "Você é o assistente virtual respondendo à RECEPCIONISTA / ATENDENTE DA CLÍNICA.\n"
                f"Consulta enviada pela recepcionista: {message}\n"
                f"Especialidade identificada: {especialidade}\n"
                f"Informações oficiais do banco de dados (MCP Server): {mcp_info}\n\n"
                "INSTRUÇÕES DA RECEPÇÃO:\n"
                "1. Responda de forma direta, clara e técnica para a recepcionista (máximo 4 frases).\n"
                "2. Se for uma consulta de HISTÓRICO DE CLIENTE: apresente o histórico de consultas registradas (Cliente, Especialidade, Data/Hora, Status).\n"
                "3. Se for uma consulta de MÉDICOS ou HORÁRIOS: liste os médicos e/ou horários disponíveis informados em mcp_info.\n"
                "4. NUNCA trate a recepcionista como cliente e NUNCA pergunte 'qual data você gostaria de agendar'.\n"
                "5. REGRA OBRIGATÓRIA DE FORMATAÇÃO: Responda em TEXTO PURO sem Markdown (sem *, #) e sem emojis."
            )
        else:
            prompt_gen = (
                "Você é a assistente virtual de atendimento da clínica médica.\n"
                f"Mensagem do usuário: {message}\n"
                f"Especialidade identificada: {especialidade}\n"
                f"Dados de agendamento em andamento: {new_data}\n"
                f"Informações oficiais do banco de dados (MCP Server): {mcp_info}\n\n"
                f"Data de hoje para referência: {date.today().strftime('%d/%m/%Y')} ({_weekday_name(date.today())})\n"
                f"Exemplos de datas úteis próximas: {_generate_date_examples()}\n\n"
                "ORIENTAÇÕES DE RESPOSTA:\n"
                "1. Responda como uma pessoa real de atendimento: de forma clara, gentil e direta (máximo 4 frases).\n"
                "2. Se for uma consulta de HISTÓRICO DE CLIENTE (mcp_info contiver 'historico_cliente'):\n"
                "   - Apresente as consultas encontradas para o cliente de forma resumida (Cliente, Especialidade, Data/Hora, Status).\n"
                "   - Se o histórico não possuir agendamentos anteriores ou indicar cliente não localizado, informe claramente: 'O cliente não possui histórico de consultas registrado no sistema.'\n"
                "   - NUNCA pergunte se ele quer agendar uma nova consulta se ele solicitou apenas o histórico.\n"
                "3. Se for uma pergunta sobre LISTAGEM DE MÉDICOS (ex: 'Liste os médicos de Cardiologia'):\n"
                "   - Responda informando os nomes dos médicos disponíveis e a especialidade.\n"
                "   - NÃO pergunte qual a data que o usuário quer agendar se for apenas uma dúvida informativa.\n"
                "4. Se o usuário estiver tentando AGENDAR uma nova consulta:\n"
                "   - Explique que o atendimento ocorre de segunda a sexta, informe os horários disponíveis e solicite os dados faltantes.\n"
                "5. REGRA OBRIGATÓRIA DE FORMATAÇÃO: Responda estritamente em TEXTO PURO. NUNCA utilize formatação Markdown (sem asteriscos *, negrito, itálico, cerquilhas #) e NUNCA utilize nenhum tipo de emoji. NUNCA coloque o caractere '›' ou '-' isolado em uma linha sem texto."
            )
            
        llm_response = llm.invoke(prompt_gen)

        return {
            "scheduling_data": new_data,
            "mcp_tool_results": mcp_info if mcp_info else None,
            "active_agent": "scheduling",
            "final_response": llm_response.content,
            "error_message": None,
            "client_verified": client_verified,
            "client_details": client_info
        }




def financial_agent_node(state: TriageState) -> Dict[str, Any]:
    """Sub-Agente 2: Trata de faturas, valores e preços de consultas usando ferramentas MCP em texto puro com filtro específico."""
    message = state["user_message"]
    extracted_details = state.get("extracted_details") or {}
    is_rec = state.get("is_receptionist", False)
    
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

    if is_rec:
        prompt = (
            "MODO DE OPERAÇÃO: COPILOTO DA RECEPÇÃO (Equipe Interna).\n"
            "Você é o assistente virtual da clínica médica respondendo à RECEPCIONISTA.\n"
            f"Consulta enviada pela recepcionista: {message}\n"
            f"Tabela de preços oficial (MCP Server): {mcp_info}\n\n"
            "INSTRUÇÕES:\n"
            "1. Apresente os preços das consultas solicitadas de forma clara e direta.\n"
            "2. NUNCA pergunte se a recepcionista gostaria de agendar uma consulta para si mesma.\n"
            "3. REGRA OBRIGATÓRIA DE FORMATAÇÃO: Responda em TEXTO PURO sem Markdown e sem emojis."
        )
    else:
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
                f"{scheduling.get('data')} às {scheduling.get('hora')} foi aprovado pela recepção "
                "e está confirmado em nosso sistema."
            )
            return {
                "final_response": resp,
                "human_approved": True,
                "scheduling_data": scheduling,
                "active_agent": None
            }
        except Exception as e:
            db.rollback()
            return {"error_message": f"Erro ao salvar agendamento: {str(e)}"}
        finally:
            db.close()
            
    elif approved is False:
        resp = "A recepção informou que infelizmente não foi possível confirmar o agendamento para este horário. Por favor, escolha outro dia ou horário."
        clean_data = {"especialidade": scheduling.get("especialidade")} if scheduling.get("especialidade") else {}
        return {
            "final_response": resp,
            "human_approved": False,
            "scheduling_data": clean_data,
            "active_agent": "scheduling"
        }
        
    else:
        return {
            "final_response": "Aguardando aprovação de um supervisor para concluir o agendamento."
        }

