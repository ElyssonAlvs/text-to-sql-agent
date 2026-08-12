# Arquitetura do Agentic Triage Engine (v3.5 - Production Pattern)

Este documento detalha o funcionamento técnico, a estrutura de dados e a arquitetura do orquestrador de triagem baseado em **LangGraph**, **FastAPI**, **PostgreSQL** e **MCP (Model Context Protocol)**.

---

## 📐 Fluxo de Execução (Multi-Agentes + HIL + MCP)

A triagem é orquestrada como um grafo direcionado acíclico (DAG) através do **LangGraph**, com suporte a persistência por thread (`MemorySaver`), interrupção para aprovação humana (HIL) e consumo de ferramentas desacopladas via **FastMCP Server**.

```mermaid
graph TD
    A[Chamado do Usuário] --> B[Nó 1: Classificar Intenção]
    B --> C[Nó 2: Extrair Entidades]
    C --> D[Nó 3: Validar Cliente no Postgres]
    
    D -- CPF Não Cadastrado --> E[Nó: Cadastro Conversacional]
    D -- Cliente Verificado --> F{Roteador por Intenção}
    
    F -- AGENDAMENTO --> G[Sub-Agente: Agendador]
    F -- FINANCEIRO --> H[Sub-Agente: Financeiro]
    F -- OUTROS --> I[Nó: Resposta Final]
    
    G -.->|"Tool Call (stdio)"| J["🔧 FastMCP Server (ClinicaMedica)"]
    H -.->|"Tool Call (stdio)"| J
    E -.->|"Tool Call (stdio)"| J
    
    J -.->|"Consultas SQL"| K[(PostgreSQL Database)]
    
    G -- Dados Incompletos / Horário Ocupado --> L[Informa o Usuário / Pede Ajustes]
    G -- Especialidade, Data & Hora Livres --> M["🛑 PAUSA HIL: confirm_appointment"]
    
    M -- Aprovação Humana (POST /approve) --> N[Grava Agendamento no Postgres]
    N --> L
```

---

## 🗂️ Gerenciamento de Estado (`TriageState`)

O fluxo compartilha um estado (`TypedDict`) em memória que acumula os resultados à medida que cada nó é executado:

*   `user_message` (str): Mensagem inicial ou atual digitada pelo usuário.
*   `intent` (IntentCategory): Classificação da intenção (`AGENDAMENTO`, `FINANCEIRO`, `SUPORTE_TECNICO`, `OUTROS`).
*   `extracted_details` (dict): Metadados extraídos da mensagem (documento, nome, especialidade, data, hora).
*   `client_verified` (bool): Flag de confirmação de cadastro no banco.
*   `client_details` (dict): Dados do cliente carregados do PostgreSQL (id, nome, email, documento, ativo).
*   `error_message` (str): Armazena mensagens de erro ou avisos de validação.
*   `final_response` (str): Resposta gerada pelo assistente ou sub-agente para o usuário.
*   `active_agent` (str): Sub-agente ativo (`scheduling` ou `financial`).
*   `scheduling_data` (dict): Dados de agendamento em andamento (`especialidade`, `data`, `hora`).
*   `human_approved` (bool): Parecer do supervisor no fluxo de Human-in-the-Loop (`True`, `False` ou `None`).
*   `mcp_tool_results` (dict): Resultados retornados pelas ferramentas do MCP Server.
*   `registration_pending` (bool): Flag que indica cadastro conversacional em andamento.
*   `registration_data` (dict): Dados temporários do cadastro conversacional (nome, email, documento).
*   `is_receptionist` (bool): Flag de contexto (True se a consulta for enviada pelo Copiloto da Recepção).

---

## 🔧 Camada de Ferramentas (FastMCP Server)

O projeto conta com um servidor MCP em `app/mcp/clinic_server.py` construído com o SDK **FastMCP**. Ele expõe 5 ferramentas oficiais:

1. `listar_medicos(especialidade)`: Consulta o corpo médico ativo.
2. `consultar_horarios(especialidade, data)`: Retorna slots de horários livres filtrando agendamentos ocupados no banco.
3. `consultar_precos(especialidade)`: Consulta a tabela oficial de valores e duração das consultas.
4. `historico_agendamentos(documento)`: Retorna o histórico de consultas de um paciente pelo CPF com status formatado.
5. `cadastrar_cliente(nome, email, documento)`: Insere um novo cliente no banco de dados com validações de unicidade e formato de CPF.

---

## 🛠️ Tecnologias Utilizadas

*   **LangGraph (v1.2+):** Orquestração de grafos de estado com checkpointer e interrupções HIL.
*   **FastMCP (v3.4+):** SDK para construção do servidor MCP em Python.
*   **langchain-mcp-adapters (v0.3+):** Conector MCP para a ecologia LangChain/LangGraph.
*   **Groq API (Llama 3.1 8B Instant / Llama 3.3 70B):** Processador de inferência cognitiva.
*   **SQLAlchemy / PostgreSQL / SQLite:** ORM e banco de dados com fallback automático local.
*   **UV:** Gerenciador ultra-rápido de ambiente e dependências em Python.
