import uuid
from fastapi import FastAPI, HTTPException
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
    description="API com LangGraph de baixo custo para triagem e classificação de solicitações de clientes com Multi-Agentes e Human-in-the-Loop.",
    version="2.0.0"
)

class RequestInput(BaseModel):
    message: str
    thread_id: Optional[str] = None  # thread_id opcional para conversação contínua

class ApproveInput(BaseModel):
    thread_id: str
    approved: bool

class TriageOutput(BaseModel):
    thread_id: str
    intent: Optional[str]
    extracted_details: Optional[Dict[str, Any]]
    client_verified: bool
    client_details: Optional[Dict[str, Any]]
    error_message: Optional[str]
    final_response: str
    active_agent: Optional[str]
    scheduling_data: Optional[Dict[str, Any]]
    human_approved: Optional[bool]
    mcp_tool_results: Optional[Dict[str, Any]] = None

@app.post("/api/v1/triage", response_model=TriageOutput)
async def run_triage(payload: RequestInput):
    """Executa a orquestração do LangGraph com a mensagem do cliente, mantendo o histórico de conversa por thread."""
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="A mensagem não pode ser vazia.")
    
    # Se não for fornecido um thread_id, geramos um novo UUID
    thread_id = payload.thread_id or str(uuid.uuid4())
    
    # Configuração necessária do checkpointer para manter o estado da sessão
    config = {"configurable": {"thread_id": thread_id}}
    
    # Definimos os inputs atuais da mensagem e resetamos campos de status do ciclo anterior
    input_state = {
        "user_message": payload.message,
        "error_message": None,
        "final_response": None
    }
    
    try:
        # Invoca o agente passando os dados e o config com thread_id
        result_state = triage_agent.invoke(input_state, config)
        
        return TriageOutput(
            thread_id=thread_id,
            intent=result_state.get("intent"),
            extracted_details=result_state.get("extracted_details"),
            client_verified=result_state.get("client_verified", False),
            client_details=result_state.get("client_details"),
            error_message=result_state.get("error_message"),
            final_response=result_state.get("final_response", "Erro ao processar resposta."),
            active_agent=result_state.get("active_agent"),
            scheduling_data=result_state.get("scheduling_data"),
            human_approved=result_state.get("human_approved"),
            mcp_tool_results=result_state.get("mcp_tool_results")
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erro interno no processador do LangGraph: {str(e)}"
        )

@app.post("/api/v1/triage/approve", response_model=TriageOutput)
async def approve_triage(payload: ApproveInput):
    """Aprova ou rejeita uma solicitação de agendamento pendente no Human-in-the-Loop."""
    config = {"configurable": {"thread_id": payload.thread_id}}
    
    # Atualiza o estado da thread gravando a decisão do supervisor e limpando erros
    triage_agent.update_state(config, {"human_approved": payload.approved, "error_message": None})
    
    try:
        # Retoma a execução do grafo enviando None (pois o estado foi atualizado)
        result_state = triage_agent.invoke(None, config)
        
        return TriageOutput(
            thread_id=payload.thread_id,
            intent=result_state.get("intent"),
            extracted_details=result_state.get("extracted_details"),
            client_verified=result_state.get("client_verified", False),
            client_details=result_state.get("client_details"),
            error_message=result_state.get("error_message"),
            final_response=result_state.get("final_response", "Erro ao processar resposta."),
            active_agent=result_state.get("active_agent"),
            scheduling_data=result_state.get("scheduling_data"),
            human_approved=result_state.get("human_approved"),
            mcp_tool_results=result_state.get("mcp_tool_results")
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao aprovar agendamento no LangGraph: {str(e)}"
        )

@app.get("/health")
def health_check():
    return {"status": "ok", "service": "agentic-triage-engine"}
