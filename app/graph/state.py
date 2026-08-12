from typing import TypedDict, Optional, Dict, Any
from pydantic import BaseModel, Field
from enum import Enum

class IntentCategory(str, Enum):
    SUPORTE_TECNICO = "SUPORTE_TECNICO"
    FINANCEIRO = "FINANCEIRO"
    AGENDAMENTO = "AGENDAMENTO"
    OUTROS = "OUTROS"

class RequestDetails(BaseModel):
    documento: Optional[str] = Field(None, description="Documento do cliente (CPF ou CNPJ)")
    nome_cliente: Optional[str] = Field(None, description="Nome do cliente")
    detalhes_suporte: Optional[str] = Field(None, description="Descrição do problema relatado")
    valor_financeiro: Optional[float] = Field(None, description="Valores financeiros citados na mensagem")

class TriageState(TypedDict):
    # Entrada do usuário
    user_message: str
    
    # Decisões tomadas pelos agentes (LLM)
    intent: Optional[IntentCategory]
    extracted_details: Optional[Dict[str, Any]]
    
    # Resultados de validações locais (banco de dados)
    client_verified: Optional[bool]
    client_details: Optional[Dict[str, Any]]
    error_message: Optional[str]
    
    # Resposta final para o usuário
    final_response: Optional[str]
    
    # Estados para arquitetura Multi-Agente e Human-in-the-Loop
    active_agent: Optional[str]
    scheduling_data: Optional[Dict[str, Any]]
    human_approved: Optional[bool]
    mcp_tool_results: Optional[Dict[str, Any]]
    
    # Estados para cadastro conversacional de novos clientes
    registration_pending: Optional[bool]
    registration_data: Optional[Dict[str, Any]]
    
    # Modo de contexto: True se a requisição vier do Copiloto da Recepcionista
    is_receptionist: Optional[bool]

