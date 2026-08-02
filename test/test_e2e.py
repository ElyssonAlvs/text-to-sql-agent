import os
from dotenv import load_dotenv
load_dotenv()

# Configura o DATABASE_URL para usar a porta 5435 do compose
os.environ["DATABASE_URL"] = "postgresql://postgres:postgres@localhost:5435/triage_db"

from app.graph.workflow import triage_agent
from app.db.database import SessionLocal, Base, engine
from app.db.models import Cliente, Agendamento

# Garante que as tabelas existem
Base.metadata.create_all(bind=engine)

def run_e2e():
    print("=== INICIANDO TESTE INTEGRAÇÃO E2E ===")
    
    # 1. Limpa agendamentos anteriores para testar de forma limpa
    db = SessionLocal()
    db.query(Agendamento).delete()
    db.commit()
    db.close()
    
    thread_id = "test-thread-e2e-1"
    config = {"configurable": {"thread_id": thread_id}}
    
    # --- TURNO 1: Envio do CPF ---
    print("\n[Turno 1] Enviando CPF...")
    msg1 = "Olá, meu nome é João da Silva e meu CPF é 12345678901."
    state1 = triage_agent.invoke({
        "user_message": msg1,
        "error_message": None,
        "final_response": None
    }, config)
    
    print(f"Intent: {state1.get('intent')}")
    print(f"Extracted: {state1.get('extracted_details')}")
    print(f"Client Verified: {state1.get('client_verified')}")
    print(f"Client Details: {state1.get('client_details')}")
    print(f"Error Message: {state1.get('error_message')}")
    print(f"Response: {state1.get('final_response')}")
    
    # --- TURNO 2: Solicitar agendamento ---
    print("\n[Turno 2] Solicitando agendamento...")
    msg2 = "Quero marcar uma consulta com o Cardiologista."
    state2 = triage_agent.invoke({
        "user_message": msg2,
        "error_message": None,
        "final_response": None
    }, config)
    
    print(f"Intent: {state2.get('intent')}")
    print(f"Extracted: {state2.get('extracted_details')}")
    print(f"Client Verified: {state2.get('client_verified')}")
    print(f"Active Agent: {state2.get('active_agent')}")
    print(f"Scheduling Data: {state2.get('scheduling_data')}")
    print(f"MCP Tool Results: {state2.get('mcp_tool_results')}")
    print(f"Response: {state2.get('final_response')}")
    
    # --- TURNO 3: Enviar data e hora (Gera a interrupção HIL) ---
    print("\n[Turno 3] Enviando data e hora...")
    msg3 = "Pode ser amanhã às 14:00."
    state3 = triage_agent.invoke({
        "user_message": msg3,
        "error_message": None,
        "final_response": None
    }, config)
    
    print(f"Intent: {state3.get('intent')}")
    print(f"Client Verified: {state3.get('client_verified')}")
    print(f"Active Agent: {state3.get('active_agent')}")
    print(f"Scheduling Data: {state3.get('scheduling_data')}")
    print(f"Response: {state3.get('final_response')}")
    
    # --- TURNO 4: Aprovação do Supervisor ---
    print("\n[Turno 4] Supervisor aprovando o agendamento...")
    # Atualiza o estado gravando a aprovação
    triage_agent.update_state(config, {"human_approved": True, "error_message": None})
    # Retoma a execução
    state4 = triage_agent.invoke(None, config)
    
    print(f"Response: {state4.get('final_response')}")
    print(f"Active Agent: {state4.get('active_agent')}")
    print(f"Scheduling Data: {state4.get('scheduling_data')}")
    
    # --- Verificação no banco ---
    db = SessionLocal()
    agendamentos = db.query(Agendamento).all()
    print(f"\nAgendamentos no banco: {len(agendamentos)}")
    for a in agendamentos:
        print(f"- ID: {a.id}, Cliente ID: {a.cliente_id}, Especialidade: {a.especialidade}, Data/Hora: {a.data_hora}, Confirmado: {a.confirmado}")
    db.close()

if __name__ == "__main__":
    run_e2e()
