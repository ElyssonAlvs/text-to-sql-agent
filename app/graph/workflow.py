from langgraph.graph import StateGraph, END
from .state import TriageState
from .nodes import (
    classify_intent_node,
    extract_entities_node,
    validate_postgres_node,
    clarify_request_node,
    generate_final_response_node
)

# Inicializa o construtor do grafo com o nosso State schema
workflow = StateGraph(TriageState)

# Adiciona os nós no grafo
workflow.add_node("classify_intent", classify_intent_node)
workflow.add_node("extract_entities", extract_entities_node)
workflow.add_node("validate_postgres", validate_postgres_node)
workflow.add_node("clarify_request", clarify_request_node)
workflow.add_node("generate_final_response", generate_final_response_node)

# Define o ponto de entrada principal do fluxo
workflow.set_entry_point("classify_intent")

# A classificação flui diretamente para a extração
workflow.add_edge("classify_intent", "extract_entities")

# A extração flui diretamente para a validação no banco de dados local
workflow.add_edge("extract_entities", "validate_postgres")

# Função condicional para roteamento após validação no banco
def routing_after_validation(state: TriageState) -> str:
    if state.get("client_verified") is True:
        return "generate_final_response"
    else:
        return "clarify_request"

# Adiciona a aresta condicional da validação
workflow.add_conditional_edges(
    "validate_postgres",
    routing_after_validation,
    {
        "generate_final_response": "generate_final_response",
        "clarify_request": "clarify_request"
    }
)

# Os nós finais apontam para o END (conclusão do fluxo)
workflow.add_edge("clarify_request", END)
workflow.add_edge("generate_final_response", END)

# Compila o grafo para execução
triage_agent = workflow.compile()
