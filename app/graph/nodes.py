import os
from typing import Dict, Any
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field
from .state import TriageState, IntentCategory, RequestDetails
from ..db.database import SessionLocal
from ..db.models import Cliente

# Inicializa o modelo da Groq. Llama 3.1 8B é excelente e gratuito.
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
llm = ChatGroq(
    model="llama-3.1-8b-instant",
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
        return {"intent": result.category}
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
        return {"extracted_details": result.model_dump()}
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
    """Nó 4A: Solicita dados que faltam ou corrige erros identificados."""
    error = state.get("error_message") or "Dados insuficientes."
    
    prompt = (
        "Você é um atendente virtual. A solicitação do cliente não pôde ser completada devido ao seguinte erro:\n"
        f"Erro: {error}\n\n"
        "Escreva uma mensagem de resposta educada, explicando o que deu errado e solicitando as informações corretas."
    )
    
    response = llm.invoke(prompt)
    return {"final_response": response.content}

def generate_final_response_node(state: TriageState) -> Dict[str, Any]:
    """Nó 4B: Gera a ação e a resposta final de sucesso ao usuário."""
    details = state.get("extracted_details") or {}
    client_info = state.get("client_details") or {}
    intent = state.get("intent")
    
    prompt = (
        "Você é um assistente virtual inteligente corporativo.\n"
        f"Categoria de Intenção: {intent}\n"
        f"Dados do Cliente: {client_info}\n"
        f"Detalhes da Solicitação: {details}\n\n"
        "Escreva uma resposta profissional informando que a solicitação foi validada no banco de dados "
        "e será processada pelo time correspondente. Resuma os dados processados para confirmação."
    )
    
    response = llm.invoke(prompt)
    return {"final_response": response.content}
