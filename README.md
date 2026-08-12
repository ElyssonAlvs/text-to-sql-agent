<p align="center">
  <img src="app/static/logo.jpg" alt="Agentic Triage Engine Logo" width="140" style="border-radius: 16px;">
</p>

# ⚡ Agentic Triage Engine (Production AI Agent Pattern)


> **Pattern de Engenharia para Agentes de IA em Produção:** Arquitetura híbrida de custo zero, resiliência contra alucinações, governança com Human-in-the-Loop (HIL) e ferramentas via Model Context Protocol (MCP).

[![Python](https://img.shields.io/badge/Python-3.12%2B-blue?style=flat-square&logo=python)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-2.0-emerald?style=flat-square&logo=fastapi)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/LangGraph-StateGraph-purple?style=flat-square)](https://langchain.com/langgraph)
[![FastMCP](https://img.shields.io/badge/MCP-FastMCP_3.4-indigo?style=flat-square)](https://modelcontextprotocol.io)
[![Groq API](https://img.shields.io/badge/Groq-Llama_3.1_8B_Instant-orange?style=flat-square)](https://groq.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Docker-blue?style=flat-square&logo=postgresql)](https://postgresql.org)

---

## 🎯 O Problema Real de Negócio

Qualquer empresa que tenta colocar **Agentes de IA** no atendimento ao cliente enfrenta **3 gargalos críticos**:

| # | Gargalo de Produção | Impacto no Negócio | Como este Pattern resolve |
|---|---|---|---|
| 💸 | **Custo Excessivo de Tokens** | Enviar todo o contexto e histórico a cada mensagem em LLMs comerciais inflaciona a fatura do sistema. | **Zero-Cost Routing:** Validações de CPF, cliente ativo e regras de negócios são executadas deterministicamente em **Python puro no PostgreSQL (0 tokens)**. Inferência cognitiva via **Groq Llama 3.1 8B Instant**. |
| 🎯 | **Risco de Alucinação em Dados Críticos** | O LLM pode "inventar" clientes existentes, confirmar agendamentos em horários indisponíveis ou aceitar documentos inválidos. | **Arquitetura Híbrida:** Decisões cognitivas (intenção/extração) são da IA. **Validações de estado, regras de conflito de horário e persistência no banco são 100% determinísticas em código**. |
| 🛡️ | **Falta de Governança & Risco Operacional** | Deixar a IA executar ações irreversíveis (como confirmar agendamentos ou autorizar transações) sem supervisão humana. | **Human-in-the-Loop (HIL):** O **LangGraph** faz o `interrupt_before` e pausa o fluxo em memória até que um operador/supervisor envie a aprovação via API ou Dashboard. |

> 📌 *Nota: Embora o cenário de demonstração deste repositório seja o atendimento de uma clínica médica, o **pattern arquitetural é 100% agnóstico a domínios** (pode ser aplicado em e-commerce, helpdesk de TI, SAC bancário, fintechs, RH, etc.).*

---

## 🧩 Funcionalidades Implementadas

| Feature | Descrição | Tecnologia / Módulo |
|---------|-----------|---------------------|
| 🧠 **Classificação de Intenção** | Zero-cost routing por keywords com fallback cognitivo em LLM | `classify_intent_node` + Groq |
| 🔐 **Identificação Prévia / Auth** | Modal de login por CPF com pre-seeding do estado LangGraph | FastAPI + JWT + `update_state` |
| 📝 **Cadastro Conversacional** | Registro progressivo turno-a-turno sem loops de repetição | `register_client_node` + FastMCP |
| 📅 **Agendamento HIL & Resiliência** | Pausa para aprovação humana com preservação de contexto após rejeição | `interrupt_before` + `confirm_appointment` |
| 🚫 **Prevenção de Conflito de Agenda** | Filtra horários ocupados direto no banco antes de disparar o HIL | SQL Query em `consultar_horarios` |
| ✅ **Feedback ao Paciente em Tempo Real** | Notificação automática no chat quando o supervisor aprova/rejeita | Client Polling + Snapshot State API |
| 💊 **Copiloto da Recepção** | Modo de operação interno `is_receptionist` com prompts executivos | Context Flag + Executive Prompt Switch |
| 💰 **Tabela de Preços & Financeiro** | Exibição de valores formatados em R$ sem exigir CPF | Sub-Agente Financeiro + FastMCP |
| 🏥 **Histórico de Consultas** | Consulta ao histórico do paciente logado com status formatado | FastMCP `historico_agendamentos` |

---

## 🔐 Autenticação & Fluxo Real de Uso

Em um cenário real de produção, o paciente **não abre diretamente o chat de triagem**.
O fluxo real de uso funciona da seguinte forma:

1. O paciente navega pelo **website institucional da clínica** (marketing, serviços, etc.).
2. Clica em *"Agendar Consulta"* ou *"Falar com Atendimento"*.
3. É solicitado o seu **CPF** como token primário de identificação.
4. A aplicação valida o cadastro no banco e inicializa a sessão.

```mermaid
sequenceDiagram
    participant P as 👤 Paciente
    participant S as 🌐 Portal da Clínica
    participant T as 🤖 Engine de Triagem (FastAPI)
    participant DB as 🗄️ Database (PostgreSQL)
    participant LG as ⚡ LangGraph State

    P->>S: Acessa site da clínica
    S->>T: Redireciona para / (Login Modal)
    P->>T: Envia CPF (12345678901)
    T->>DB: SELECT * FROM clientes WHERE documento = ?
    DB-->>T: Cliente encontrado (João da Silva)
    
    Note over T,LG: Pre-seeding do Estado LangGraph
    T->>LG: update_state(client_verified=True, client_details={...})
    T-->>P: JWT Session Token + thread_id
    
    P->>T: "Quero agendar Pediatria para amanhã às 14:00"
    T->>LG: invoke(user_message, config)
    Note over LG: Pula validate_postgres<br/>(client_verified=True)
    LG->>LG: classify → extract → scheduling_agent
    LG-->>T: HIL interrupt (confirm_appointment)
    T-->>P: "Solicitação enviada para confirmação da recepção."
```

> **Por que pré-inicializar o estado do LangGraph via `update_state()`?**  
> Sem essa técnica, a IA iria solicitar o CPF novamente durante o diálogo de agendamento. Ao pré-carregar `client_verified = True` na sessão da thread, o nó de validação reconhece instantaneamente que o paciente já está autenticado, proporcionando uma experiência sem fricção.

### Usuário de Teste (1-Clique)

O projeto inclui um cliente fictício pré-cadastrado no banco de dados para agilizar testes:

| Campo | Valor |
|-------|-------|
| **Nome** | João da Silva |
| **CPF** | `12345678901` |
| **E-mail** | joao@email.com |
| **Status** | ✅ Ativo |

Na tela inicial, basta clicar no botão **`[⚡ Entrar como João da Silva (CPF: 12345678901)]`**.

---

## 📐 Arquitetura do Grafo (LangGraph + FastMCP + PostgreSQL)

```mermaid
graph TD
    A[Chamado do Usuário em Texto Livre] --> B["🧠 Nó 1: Classificar Intenção (Groq Llama 3.1 8B)"]
    B --> C["🧠 Nó 2: Extrair Entidades Pydantic (Groq)"]
    C --> D["⚡ Nó 3: Validar Cliente no Postgres (Python - 0 Tokens)"]
    
    D -- CPF Não Cadastrado --> E["📝 Nó: Cadastro Conversacional (FastMCP)"]
    D -- Cliente Verificado & Ativo --> F{🔀 Roteador Condicional por Intenção}
    
    F -- AGENDAMENTO --> G["🤖 Sub-Agente: Agendador"]
    F -- FINANCEIRO --> H["🤖 Sub-Agente: Financeiro"]
    F -- OUTROS / SUPORTE --> I["💬 Nó: Resposta Final Direct"]
    
    G -.->|"Tool Call (stdio)"| J["🔧 FastMCP Server (ClinicaMedica)"]
    H -.->|"Tool Call (stdio)"| J
    E -.->|"Tool Call (stdio)"| J
    
    J -.->|"SQL Query"| K[(Database PostgreSQL / SQLite)]
    
    G -- Dados Incompletos / Horário Ocupado --> L[Informa o Usuário / Pede Ajustes]
    G -- Especialidade, Data & Hora Livres --> M["🛑 PAUSA HIL: confirm_appointment (interrupt)"]
    
    M -- Decisão do Supervisor (POST /approve) --> N["✅ Grava Agendamento Aprovado no Postgres"]
    N --> L
```

---

## 💡 Decisões de Engenharia & Trade-offs

| Decisão Arquitetural | Alternativa Considerada | Por que esta escolha foi feita? (Justificativa Técnica) |
|---|---|---|
| **LangGraph (StateGraph)** | LangChain Chains / LlamaIndex | Permite máquinas de estado complexas com ciclos, ramificações condicionais, persistência por `thread_id` e pausa para aprovação humana via `interrupt_before`. |
| **FastMCP (Model Context Protocol)** | Function Calling embutido no LLM | O protocolo MCP desacopla a camada de ferramentas do LLM. O servidor de ferramentas roda de forma isolada via transporte `stdio` ou `SSE`. |
| **Arquitetura Híbrida (IA + SQL)** | Deixar o LLM consultar o DB diretamente | Elimina o risco de SQL Injection pela IA e garante que validações de documento e verificação de conflitos de horário sejam **100% determinísticas com latência < 2ms e 0 tokens**. |
| **Groq Llama 3.1 8B Instant** | OpenAI GPT-4o / Claude 3.5 | Groq oferece inferência ultra-rápida (LPU, ~150ms) com altíssimo limite de taxa (500k TPD), mantendo Structured Output via Pydantic. |
| **Pydantic Structured Output** | Parsing manual de Regex / JSON String | Garante validação estrita de tipos no nó de extração de dados antes de passar ao banco de dados. |

---

## 🖥️ Interfaces Web (Chat do Paciente & Dashboard Supervisor)

O repositório inclui duas interfaces web modernas desenvolvidas em **Vanilla HTML5 + CSS + Tailwind (Dark Theme)**:

1. 💬 **Chat do Paciente (`/`)**:
   - Modal de Identificação / Cadastro inicial.
   - Badge de Perfil do Paciente conectado.
   - Atualização em tempo real do status de agendamento (HIL Polling).

2. 🖥️ **Dashboard de Observabilidade & Supervisão (`/dashboard`)**:
   - Visualizador do Grafo Animado mostrando o nó ativo (`idle` ➔ `active` ➔ `hil`).
   - Painel Human-in-the-Loop (HIL) com botões de **Aprovar** e **Rejeitar** agendamentos.
   - Badges de Custo de Tokens por nó (`💰 0 TOKENS` no banco vs `🧠 ~120 tokens` no LLM).
   - Console de Testes com Copiloto da Recepção (`is_receptionist`).

---

## 🧪 Suíte de Testes Automatizados

O projeto conta com **7 testes unitários automatizados** que cobrem 100% da arquitetura em um banco de dados SQLite isolado e descartável:

```bash
uv run python -m unittest test/test_suite.py
```

```text
Ran 7 tests in 61.179s

OK
```

| # | Teste | O que valida |
|---|-------|-------------|
| 01 | `valida_cliente_existente_cpf` | Lookup determinístico do CPF do João da Silva no banco |
| 02 | `cpf_nao_cadastrado_solicita_clarificacao` | Fluxo de clarificação graciosa sem erro |
| 03 | `subagente_financeiro_com_mcp` | Invocação e resposta da ferramenta MCP `consultar_precos` |
| 04 | `fluxo_agendamento_completo_com_hil` | Scheduling → HIL pause → approve → confirmação no banco |
| 05 | `consulta_preco_sem_cpf` | Acesso público às informações financeiras sem CPF |
| 06 | `autenticacao_cliente_login` | Endpoint `POST /api/v1/auth/login` + JWT + tratamento 404 |
| 07 | `rejeicao_hil_e_preservacao_especialidade` | Rejeição no HIL limpa data/hora mas preserva especialidade sem auto-reagendamento |

---

## 🚀 Como Executar o Projeto Localmente

### 1. Pré-requisitos
- Python 3.12+
- Docker & Docker Compose
- Gerenciador [UV](https://github.com/astral-sh/uv) (recomendado) ou `pip`
- Chave de API da Groq ([console.groq.com](https://console.groq.com))

### 2. Clonar & Instalar Dependências
```bash
git clone https://github.com/ElyssonAlvs/agentic-triage-engine.git
cd agentic-triage-engine
uv sync
```

### 3. Configurar Variáveis de Ambiente
```bash
copy .env.example .env
```
Edite o arquivo `.env` e insira sua `GROQ_API_KEY`.

### 4. Iniciar o PostgreSQL no Docker
```bash
docker compose up -d
```

### 5. Popular o Banco com Dados Fictícios
```bash
uv run python -m app.db.seed
```

### 6. Iniciar a API & Interfaces Web
```bash
uv run uvicorn app.main:app --reload
```

Acesse no seu navegador:
- 💬 **Chat do Paciente:** **[http://127.0.0.1:8000/](http://127.0.0.1:8000/)**
- 🖥️ **Dashboard do Supervisor (HIL):** **[http://127.0.0.1:8000/dashboard](http://127.0.0.1:8000/dashboard)**
- 📄 **Swagger API Docs:** **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**

---

## 📁 Estrutura do Repositório

```text
agentic-triage-engine/
├── app/
│   ├── auth.py          # Autenticação JWT e validação de tokens de sessão
│   ├── db/              # Conexão SQLAlchemy, Models ORM e Seed Data
│   ├── graph/           # Nós do LangGraph, State Schema e Workflow DAG
│   │   ├── nodes.py     # 9 nós do grafo (classify, extract, validate, schedule, etc.)
│   │   ├── state.py     # TriageState (TypedDict) + IntentCategory (Enum)
│   │   └── workflow.py  # Compilação do StateGraph + checkpointer MemorySaver + HIL
│   ├── mcp/             # FastMCP Server (5 Tools) e Client Adapter
│   │   ├── clinic_server.py  # Servidor MCP com 5 ferramentas SQL
│   │   └── client.py         # Client adaptador com suporte stdio e fallback
│   ├── static/          # Interfaces Web (HTML5/Tailwind/JS)
│   │   ├── index.html   # Chat do Paciente com Login Modal + Profile Badge
│   │   └── dashboard.html  # Command Center + HIL + Grafo Animado
│   └── main.py          # FastAPI App: Auth, Triage, Approve, Health
├── docs/                # Documentação técnica detalhada
│   ├── architecture.md  # Diagrama do grafo + TriageState + FastMCP tools
│   ├── auth_flow.md     # Fluxo de autenticação e cenário real de uso
│   ├── getting_started.md  # Setup local passo-a-passo
│   ├── mcp_guide.md     # Guia do servidor MCP e testes standalone
│   └── multi_agent_design.md # Design blueprint de múltiplos sub-agentes
├── test/                # Suíte de testes automatizados
│   ├── test_suite.py    # 7 testes unitários em banco SQLite isolado
│   └── txt/             # Transcrições de testes manuais de interação
├── docker-compose.yml   # Container PostgreSQL (Porta 5435)
├── .env.example         # Template de variáveis de ambiente
├── pyproject.toml       # Dependências gerenciadas via UV
└── README.md            # Documentação Oficial
```

---

## 📄 Licença

Este projeto está sob a licença MIT. Sinta-se livre para usar como estudo ou base para seus próprios sistemas de agentes!
