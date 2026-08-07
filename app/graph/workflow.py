from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from .state import TriageState
from .nodes import (
    classify_intent_node,
    extract_entities_node,
    validate_postgres_node,
    clarify_request_node,
    generate_final_response_node,
    scheduling_agent_node,
    financial_agent_node,
    confirm_appointment_node
)

# Inicializa o construtor do grafo com o nosso State schema
workflow = StateGraph(TriageState)

# Adiciona os nós no grafo (Master e Sub-agentes)
workflow.add_node("classify_intent", classify_intent_node)
workflow.add_node("extract_entities", extract_entities_node)
workflow.add_node("validate_postgres", validate_postgres_node)
workflow.add_node("clarify_request", clarify_request_node)
workflow.add_node("generate_final_response", generate_final_response_node)
workflow.add_node("scheduling_agent", scheduling_agent_node)
workflow.add_node("financial_agent", financial_agent_node)
workflow.add_node("confirm_appointment", confirm_appointment_node)

# Define o ponto de entrada principal do fluxo
workflow.set_entry_point("classify_intent")

# A classificação flui diretamente para a extração
workflow.add_edge("classify_intent", "extract_entities")

# A extração flui diretamente para a validação no banco de dados local
workflow.add_edge("extract_entities", "validate_postgres")

# Função condicional para roteamento inteligente de permissões
def routing_after_validation(state: TriageState) -> str:
    intent = state.get("intent")
    
    # 0. Contexto conversacional: se já existe agendamento em andamento, continua no agendador
    scheduling = state.get("scheduling_data") or {}
    if scheduling and (scheduling.get("especialidade") or scheduling.get("data") or scheduling.get("hora")):
        return "scheduling_agent"
    
    # 1. Tabela de preços e faturas (FINANCEIRO) são informações públicas
    if intent == "FINANCEIRO":
        return "financial_agent"
        
    # 2. Informações de agendamento e horários públicos vão para o agente de agendamento
    if intent == "AGENDAMENTO":
        return "scheduling_agent"
        
    # 3. Saudações e suporte técnico geral
    if intent == "OUTROS" or intent == "SUPORTE_TECNICO":
        return "generate_final_response"
        
    return "generate_final_response"




# Adiciona a aresta condicional da validação direcionando para o sub-agente correto
workflow.add_conditional_edges(
    "validate_postgres",
    routing_after_validation,
    {
        "scheduling_agent": "scheduling_agent",
        "financial_agent": "financial_agent",
        "generate_final_response": "generate_final_response",
        "clarify_request": "clarify_request"
    }
)

# Função condicional para roteamento do sub-agente de agendamento
def routing_after_scheduling(state: TriageState) -> str:
    data = state.get("scheduling_data") or {}
    # Se temos especialidade, data e hora, vai para aprovação humana (HIL)
    if data.get("especialidade") and data.get("data") and data.get("hora"):
        return "confirm_appointment"
    else:
        return "__end__"

workflow.add_conditional_edges(
    "scheduling_agent",
    routing_after_scheduling,
    {
        "confirm_appointment": "confirm_appointment",
        "__end__": END
    }
)

# Nós finais apontam para o END (conclusão do fluxo)
workflow.add_edge("clarify_request", END)
workflow.add_edge("generate_final_response", END)
workflow.add_edge("financial_agent", END)
workflow.add_edge("confirm_appointment", END)

# Inicializa o checkpointer de memória para o HIL
memory = MemorySaver()

# Compila o grafo para execução com suporte a persistência e interrupção humana
triage_agent = workflow.compile(
    checkpointer=memory,
    interrupt_before=["confirm_appointment"]
)
