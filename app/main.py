from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional, Dict, Any
from .graph.workflow import triage_agent
from .db.database import Base, engine

# Inicialização simplificada das tabelas (cria se não existirem)
try:
    Base.metadata.create_all(bind=engine)
except Exception as e:
    print(f"Aviso: Não foi possível conectar ao banco de dados para criar as tabelas. Detalhes: {e}")

app = FastAPI(
    title="Agentic Triage Engine API",
    description="API com LangGraph de baixo custo para triagem e classificação de solicitações de clientes.",
    version="1.0.0"
)

class RequestInput(BaseModel):
    message: str

class TriageOutput(BaseModel):
    intent: Optional[str]
    extracted_details: Optional[Dict[str, Any]]
    client_verified: bool
    client_details: Optional[Dict[str, Any]]
    error_message: Optional[str]
    final_response: str

@app.post("/api/v1/triage", response_model=TriageOutput)
async def run_triage(payload: RequestInput):
    """Executa a orquestração do LangGraph com a mensagem do cliente."""
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="A mensagem não pode ser vazia.")
    
    # Inicia o estado inicial do grafo
    initial_state = {
        "user_message": payload.message,
        "intent": None,
        "extracted_details": None,
        "client_verified": None,
        "client_details": None,
        "error_message": None,
        "final_response": None
    }
    
    try:
        # Invoca o agente compilado
        result_state = triage_agent.invoke(initial_state)
        
        return TriageOutput(
            intent=result_state.get("intent"),
            extracted_details=result_state.get("extracted_details"),
            client_verified=result_state.get("client_verified", False),
            client_details=result_state.get("client_details"),
            error_message=result_state.get("error_message"),
            final_response=result_state.get("final_response", "Erro ao processar resposta.")
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erro interno no processador do LangGraph: {str(e)}"
        )

@app.get("/health")
def health_check():
    return {"status": "ok", "service": "agentic-triage-engine"}
