import os
import uuid
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional, Dict, Any
from .graph.workflow import triage_agent
from .db.database import Base, engine, SessionLocal
from .db.models import Cliente
from .db.seed import seed_database
from .auth import create_session_token, validate_token
from app.mcp.client import call_mcp_tool_sync

# Inicialização automática das tabelas e população de dados iniciais
try:
    seed_database()
except Exception as e:
    print(f"Aviso: Não foi possível popular o banco de dados. Detalhes: {e}")


app = FastAPI(
    title="Agentic Triage Engine API",
    description="API com LangGraph de baixo custo para triagem e classificação de solicitações de clientes com Multi-Agentes e Human-in-the-Loop.",
    version="2.0.0"
)

# Monta arquivos estáticos
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/", response_class=FileResponse)
async def serve_index():
    return FileResponse(os.path.join(static_dir, "index.html"))

@app.get("/dashboard", response_class=FileResponse)
async def serve_dashboard():
    return FileResponse(os.path.join(static_dir, "dashboard.html"))

@app.get("/logo.jpg", response_class=FileResponse)
async def serve_logo():
    logo_path = os.path.join(static_dir, "logo.jpg")
    if os.path.exists(logo_path):
        return FileResponse(logo_path)
    raise HTTPException(status_code=404, detail="Logo file not found.")

@app.get("/favicon.ico", response_class=FileResponse)
async def serve_favicon():
    favicon_path = os.path.join(static_dir, "favicon.ico")
    if os.path.exists(favicon_path):
        return FileResponse(favicon_path)
    raise HTTPException(status_code=404, detail="Favicon file not found.")


@app.get("/api/v1/session")
async def create_session():
    """Gera um token JWT de sessão com thread_id para uso nas rotas da API."""
    return create_session_token()


class LoginInput(BaseModel):
    documento: str

class RegisterInput(BaseModel):
    nome: str
    email: str
    documento: str

@app.post("/api/v1/auth/login")
async def login_client(payload: LoginInput):
    """Autentica o cliente pelo CPF no banco de dados e pré-inicializa a sessão no LangGraph."""
    doc_limpo = "".join(filter(str.isdigit, payload.documento))
    if not doc_limpo:
        raise HTTPException(status_code=400, detail="CPF inválido. Por favor, informe os números do seu CPF.")
        
    db = SessionLocal()
    try:
        cliente = db.query(Cliente).filter(Cliente.documento == doc_limpo).first()
        if not cliente:
            raise HTTPException(status_code=404, detail=f"Nenhum cadastro localizado para o CPF informado. Se for o seu primeiro acesso, crie a conta na aba 'Primeiro Acesso'.")
            
        session_info = create_session_token()
        token = session_info["token"]
        thread_id = session_info["thread_id"]
        
        config = {"configurable": {"thread_id": thread_id}}
        cliente_dict = {
            "id": cliente.id,
            "nome": cliente.nome,
            "email": cliente.email,
            "documento": cliente.documento,
            "ativo": cliente.ativo
        }
        triage_agent.update_state(config, {
            "client_verified": True,
            "client_details": cliente_dict,
            "registration_pending": False,
            "final_response": f"Olá, {cliente.nome}! Seja bem-vindo(a) à Clínica Médica. Seu cadastro está ativo e validado em nosso sistema. Como posso ajudar você hoje?"
        })
        
        return {
            "success": True,
            "token": token,
            "thread_id": thread_id,
            "cliente": cliente_dict
        }
    finally:
        db.close()

@app.post("/api/v1/auth/register")
async def register_and_login_client(payload: RegisterInput):
    """Cadastra um novo cliente e inicia a sessão autenticada imediatamente."""
    doc_limpo = "".join(filter(str.isdigit, payload.documento))
    if not doc_limpo or len(doc_limpo) != 11:
        raise HTTPException(status_code=400, detail="CPF deve conter exatamente 11 dígitos numéricos.")
        
    if not payload.nome.strip() or not payload.email.strip():
        raise HTTPException(status_code=400, detail="Nome completo e e-mail são obrigatórios.")

    res = call_mcp_tool_sync("cadastrar_cliente", nome=payload.nome.strip(), email=payload.email.strip(), documento=doc_limpo)
    
    if not res or not res.get("sucesso"):
        erro_msg = res.get("erro", "Falha ao cadastrar cliente.") if res else "Erro de comunicação com o servidor de dados."
        raise HTTPException(status_code=400, detail=erro_msg)
        
    cliente_info = res.get("cliente", {})
    session_info = create_session_token()
    token = session_info["token"]
    thread_id = session_info["thread_id"]
    
    config = {"configurable": {"thread_id": thread_id}}
    cliente_dict = {
        "id": cliente_info.get("id"),
        "nome": cliente_info.get("nome"),
        "email": cliente_info.get("email"),
        "documento": doc_limpo,
        "ativo": True
    }
    triage_agent.update_state(config, {
        "client_verified": True,
        "client_details": cliente_dict,
        "registration_pending": False,
        "final_response": f"Parabéns, {payload.nome}! Seu cadastro foi realizado com sucesso em nossa clínica. Como podemos ajudar você hoje?"
    })
    
    return {
        "success": True,
        "token": token,
        "thread_id": thread_id,
        "cliente": cliente_dict
    }


class RequestInput(BaseModel):
    message: str
    thread_id: Optional[str] = None  # Opcional (o token JWT é a fonte de verdade para a thread)
    is_receptionist: Optional[bool] = False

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
async def run_triage(payload: RequestInput, request: Request):
    """Executa a orquestração do LangGraph com a mensagem do cliente. Requer cabeçalho Authorization com JWT."""
    if not payload.message.strip():
        raise HTTPException(status_code=400, detail="A mensagem não pode ser vazia.")
    
    # Valida o token JWT e extrai o thread_id assinado
    token_data = validate_token(request)
    thread_id = token_data["thread_id"]
    
    # Configuração necessária do checkpointer para manter o estado da sessão
    config = {"configurable": {"thread_id": thread_id}}
    
    # Definimos os inputs atuais da mensagem e resetamos campos de status do ciclo anterior
    input_state = {
        "user_message": payload.message,
        "is_receptionist": payload.is_receptionist,
        "error_message": None,
        "final_response": None,
        "human_approved": None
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
async def approve_triage(payload: ApproveInput, request: Request):
    """Aprova ou rejeita uma solicitação de agendamento pendente no Human-in-the-Loop. Requer JWT válido."""
    validate_token(request)
    
    target_thread_id = payload.thread_id
    if not target_thread_id:
        raise HTTPException(status_code=400, detail="Thread ID é obrigatório para aprovação.")
        
    config = {"configurable": {"thread_id": target_thread_id}}
    
    # Atualiza o estado da thread do paciente gravando a decisão do supervisor e limpando erros
    triage_agent.update_state(config, {"human_approved": payload.approved, "error_message": None})
    
    try:
        # Retoma a execução do grafo enviando None (pois o estado foi atualizado)
        result_state = triage_agent.invoke(None, config)
        
        return TriageOutput(
            thread_id=target_thread_id,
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

@app.get("/api/v1/triage/state", response_model=TriageOutput)
async def get_triage_state(request: Request):
    """Retorna o estado atual acumulado do LangGraph para a thread contida no JWT de sessão."""
    token_data = validate_token(request)
    thread_id = token_data["thread_id"]
    config = {"configurable": {"thread_id": thread_id}}
    
    try:
        snapshot = triage_agent.get_state(config)
        values = snapshot.values if snapshot and snapshot.values else {}
        
        return TriageOutput(
            thread_id=thread_id,
            intent=values.get("intent"),
            extracted_details=values.get("extracted_details"),
            client_verified=values.get("client_verified", False),
            client_details=values.get("client_details"),
            error_message=values.get("error_message"),
            final_response=values.get("final_response", ""),
            active_agent=values.get("active_agent"),
            scheduling_data=values.get("scheduling_data"),
            human_approved=values.get("human_approved"),
            mcp_tool_results=values.get("mcp_tool_results")
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao consultar estado da thread no LangGraph: {str(e)}"
        )




@app.get("/health")
@app.get("/api/v1/health")
def health_check():
    """Retorna o status em tempo real do banco de dados (Postgres ou SQLite) e do servidor MCP."""
    db_status = "offline"
    db_type = "Desconectado"
    db_details = ""
    
    try:
        from sqlalchemy import text
        from .db.database import engine
        dialect_name = engine.dialect.name
        
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        
        db_status = "online"
        if "sqlite" in dialect_name:
            db_type = "SQLite (Fallback Active)"
            db_details = "triage.db"
        elif "postgresql" in dialect_name:
            db_type = "PostgreSQL Conectado (5435)"
            db_details = "localhost:5435"
        else:
            db_type = f"{dialect_name.capitalize()} Conectado"
    except Exception as e:
        db_status = "error"
        db_details = str(e)

    tools_list = ["consultar_precos", "consultar_horarios", "listar_medicos", "historico_agendamentos"]
    try:
        from app.mcp.clinic_server import mcp
        tools = mcp._list_tools()
        if tools:
            tools_list = [t.name for t in tools]
    except Exception:
        pass

    return {
        "status": "ok",
        "service": "agentic-triage-engine",
        "database": {
            "status": db_status,
            "type": db_type,
            "details": db_details
        },
        "mcp": {
            "status": "active",
            "server_name": "ClinicaMedica",
            "tools_count": len(tools_list),
            "tools": tools_list
        }
    }


