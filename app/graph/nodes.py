import os
from typing import Dict, Any
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field
from .state import TriageState, IntentCategory, RequestDetails
from ..db.database import SessionLocal
from ..db.models import Cliente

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
