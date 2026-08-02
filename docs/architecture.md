# Arquitetura do Agentic Triage Engine (v3.0 - MCP & HIL)

Este documento detalha o funcionamento técnico, o fluxo de dados e a arquitetura do orquestrador de triagem baseado em **LangGraph**, **FastAPI**, **PostgreSQL** e **MCP (Model Context Protocol)**.

---

## 📐 Fluxo de Execução (Multi-Agentes + HIL + MCP)

A triagem é orquestrada como um grafo direcionado acíclico (DAG) através do **LangGraph**, com suporte a persistência por thread (`MemorySaver`), interrupção para aprovação humana (HIL) e consumo de ferramentas desacopladas via **FastMCP Server**.

```mermaid
graph TD
    A[Chamado do Usuário] --> B[Nó Master: Classificar Intenção]
    B --> C[Nó: Extrair Entidades]
    C --> D[Nó: Validar Cliente no Postgres]
    
    D -- CPF Inválido/Ausente --> E[Nó: Solicitar Clarificação]
    D -- Cliente Verificado --> F{Roteador por Intenção}
    
    F -- AGENDAMENTO --> G[Sub-Agente: Agendador]
    F -- FINANCEIRO --> H[Sub-Agente: Financeiro]
    F -- OUTROS --> I[Nó: Resposta Final]
    
    G -.->|"Tool Call (stdio)"| J["🔧 FastMCP Server (ClinicaMedica)"]
    H -.->|"Tool Call (stdio)"| J
    
    J -.->|"Consultas SQL"| K[(PostgreSQL Database)]
    
    G -- Dados Incompletos --> L[Fim do Turno / Pede Dados]
    G -- Dados Completos --> M["PAUSA HIL: confirm_appointment"]
    
    M -- Aprovação Humana (POST /approve) --> N[Grava Agendamento no Postgres]
    N --> L
```

---

## 🗂️ Gerenciamento de Estado (`TriageState`)

O fluxo compartilha um estado (`TypedDict`) em memória que acumula os resultados à medida que cada nó é executado:

*   `user_message` (str): Mensagem inicial digitada pelo usuário.
*   `intent` (IntentCategory): Classificação da intenção (ex: `AGENDAMENTO`, `FINANCEIRO`).
*   `extracted_details` (dict): Metadados extraídos da mensagem (CPF/CNPJ, nome).
*   `client_verified` (bool): Flag de confirmação de cadastro no banco.
*   `client_details` (dict): Dados do cliente carregados do PostgreSQL.
*   `error_message` (str): Armazena erros ocorridos no fluxo.
*   `final_response` (str): Resposta gerada pelo assistente para o usuário.
*   `active_agent` (str): Sub-agente ativo (`scheduling` ou `financial`).
*   `scheduling_data` (dict): Dados de agendamento (especialidade, data, hora).
*   `human_approved` (bool): Parecer do supervisor no fluxo de Human-in-the-Loop.
*   `mcp_tool_results` (dict): Resultados retornados pelas ferramentas do MCP Server.

---

## 🔧 Camada de Ferramentas (FastMCP Server)

O projeto conta com um servidor MCP em `app/mcp/clinic_server.py` construído com o SDK **FastMCP**. Ele expõe 4 ferramentas oficiais:

1. `listar_medicos(especialidade)`: Consulta o corpo médico ativo.
2. `consultar_horarios(especialidade, data)`: Retorna slots de atendimento livres.
3. `consultar_precos(especialidade)`: Tabela de preços e duração de consultas.
4. `historico_agendamentos(documento)`: Histórico de agendamentos pelo CPF.

---

## 🛠️ Tecnologias Utilizadas

*   **LangGraph (v1.2+):** Orquestração de grafos de estado com checkpointer e interrupções.
*   **FastMCP (v3.4+):** SDK para construção do servidor MCP em Python.
*   **langchain-mcp-adapters (v0.3+):** Conector MCP para a ecologia LangChain/LangGraph.
*   **Groq API (Llama 3.3 70B):** Processador de inferência cognitiva.
*   **SQLAlchemy / Psycopg2:** ORM e driver para manipulação do PostgreSQL em Docker.
*   **UV:** Gerenciador ultra-rápido de ambiente e dependências.
