<p align="center">
  <img src="app/static/logo.jpg" alt="Agentic Triage Engine Logo" width="140" style="border-radius: 16px;">
</p>

# ⚡ Agentic Triage Engine (Production AI Agent Pattern)


> **Pattern de Engenharia para Agentes de IA em Produção:** Arquitetura híbrida de custo zero, resiliência contra alucinações e governança com Human-in-the-Loop (HIL).

[![Python](https://img.shields.io/badge/Python-3.12%2B-blue?style=flat-square&logo=python)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-2.0-emerald?style=flat-square&logo=fastapi)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/LangGraph-StateGraph-purple?style=flat-square)](https://langchain.com/langgraph)
[![FastMCP](https://img.shields.io/badge/MCP-FastMCP_3.4-indigo?style=flat-square)](https://modelcontextprotocol.io)
[![Groq API](https://img.shields.io/badge/Groq-Llama_3.3_70B-orange?style=flat-square)](https://groq.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Docker-blue?style=flat-square&logo=postgresql)](https://postgresql.org)

---

## 🎯 O Problema Real de Negócio

Qualquer empresa que tenta colocar **Agentes de IA** no atendimento ao cliente enfrenta **3 gargalos críticos**:

| # | Gargalo de Produção | Impacto no Negócio | Como este Pattern resolve |
|---|---|---|---|
| 💸 | **Custo Excessivo de Tokens** | Enviar todo o contexto e histórico a cada mensagem em LLMs comerciais inflaciona a fatura do sistema. | **Zero-Cost Routing:** Validações de CPF, cliente ativo e regras de negócios são executadas deterministicamente em **Python puro no PostgreSQL (0 tokens)**. Inferência cognitiva gratuita via **Groq Llama 3.3 70B**. |
| 🎯 | **Risco de Alucinação em Dados Críticos** | O LLM pode "inventar" clientes existentes, confirmar agendamentos com horários inexistentes ou aceitar documentos inválidos. | **Arquitetura Híbrida:** Decisões cognitivas (intenção/extração) são da IA. **Validações de estado e persistência no banco são 100% determinísticas em código**. |
| 🛡️ | **Falta de Governança & Risco Operacional** | Deixar a IA executar ações irreversíveis (como confirmar agendamentos ou autorizar transações) sem supervisão. | **Human-in-the-Loop (HIL):** O **LangGraph** faz o `interrupt_before` e pausa o fluxo em memória até que um operador/supervisor envie a aprovação via API ou Dashboard. |

> 📌 *Nota: Embora o cenário de demonstração deste repositório seja o atendimento de uma clínica médica, o **pattern arquitetural é 100% agnóstico a domínios** (pode ser aplicado em e-commerce, helpdesk de TI, SAC bancário, fintechs, RH, etc.).*

---

## 📐 Arquitetura do Grafo (LangGraph + FastMCP + PostgreSQL)

```mermaid
graph TD
    A[Chamado do Usuário em Texto Livre] --> B["🧠 Nó 1: Classificar Intenção (Groq Llama 3.3)"]
    B --> C["🧠 Nó 2: Extrair Entidades Pydantic (Groq)"]
    C --> D["⚡ Nó 3: Validar Cliente no Postgres (Python - 0 Tokens)"]
    
    D -- CPF Não Cadastrado / Inválido --> E["💬 Nó: Solicitar Clarificação"]
    D -- Cliente Verificado & Ativo --> F{🔀 Roteador Condicional por Intenção}
    
    F -- AGENDAMENTO --> G["🤖 Sub-Agente: Agendador"]
    F -- FINANCEIRO --> H["🤖 Sub-Agente: Financeiro"]
    F -- OUTROS --> I["💬 Nó: Resposta Final Direct"]
    
    G -.->|"Tool Call (stdio)"| J["🔧 FastMCP Server (Tools ClinicaMedica)"]
    H -.->|"Tool Call (stdio)"| J
    
    J -.->|"SQL Query"| K[(Database PostgreSQL)]
    
    G -- Dados Incompletos --> L[Pede dados adicionais ao Usuário]
    G -- Especialidade, Data & Hora Coletados --> M["🛑 PAUSA HIL: confirm_appointment (interrupt)"]
    
    M -- Decisão do Supervisor (POST /approve) --> N["✅ Grava Agendamento Aprovado no Postgres"]
    N --> L
```

---

## 💡 Decisões de Engenharia & Trade-offs

Em entrevistas técnicas e revisões de arquitetura, surgem perguntas sobre por que determinadas tecnologias foram escolhidas. A tabela abaixo sintetiza a justificativa técnica:

| Decisão Arquitetural | Alternativa Considerada | Por que esta escolha foi feita? (Justificativa Técnica) |
|---|---|---|
| **LangGraph (StateGraph)** | LangChain Chains / LlamaIndex | Permite máquinas de estado complexas com ciclos, ramificações condicionais, persistência por `thread_id` e pausa para aprovação humana via `interrupt_before`. |
| **FastMCP (Model Context Protocol)** | Function Calling embutido no LLM | O protocolo MCP desacopla a camada de ferramentas do LLM. O servidor de ferramentas pode rodar em processo/container isolado via transporte `stdio` / `SSE`. |
| **Arquitetura Híbrida (IA + SQL)** | Deixar o LLM consultar o DB diretamente | Elimina o risco de SQL Injection pela IA e garante que a verificação de documento/cadastro seja **100% determinística com latência < 2ms e 0 tokens**. |
| **Groq Llama 3.3 70B Versatile** | OpenAI GPT-4o / Claude 3.5 | Groq oferece inferência ultra-rápida (LPU) de modelos abertos com custo zero de API, mantendo Structured Output via Pydantic. |
| **Pydantic Structured Output** | Parsing manual de Regex / JSON String | Garante validação estrita de tipos no nó de extração de dados antes de passar ao banco de dados. |

---

## 🖥️ AI Command Center (Dashboard Interativo)

O repositório inclui um **Dashboard de Observabilidade e Controle** em tempo real no estilo **Shadcn UI Dark**:

- 💬 **Interface de Chat com Presets (1-Clique):** Permite testar cenários (Cliente Válido, Tabela de Preços MCP, CPF Inválido) sem precisar digitar payload.
- 🕸️ **Visualizador de Grafo Animado:** Exibe o avanço sequencial dos nós (`idle` ➔ `processing` ➔ `active` / `hil`).
- 🛑 **Painel Human-in-the-Loop (HIL):** Modal/Card de ação que aparece com botões de **Aprovar** ou **Rejeitar** quando a máquina de estado atinge o nó pausado.
- 💰 **Badges de Consumo de Tokens:** Indica visualmente em cada nó o gasto de tokens (ex: `💰 0 TOKENS` no nó de banco vs `🧠 ~120 tokens` no nó de LLM).
- 📜 **Timeline de Execução (Audit Log):** Log no estilo terminal registrando cada nó com timestamp, tempo de execução e consumo.

```
[ Cole aqui a sua captura de tela ou GIF do Dashboard ]
```

---

## 🚀 Como Executar o Projeto Localmente

### 1. Pré-requisitos
- Python 3.12+
- Docker & Docker Compose
- Gerenciador [UV](https://github.com/astral-sh/uv) (recomendado) ou `pip`

### 2. Clonar & Instalar Dependências
```bash
git clone https://github.com/ElyssonAlvs/agentic-triage-engine.git
cd agentic-triage-engine
uv sync
```

### 3. Configurar Variáveis de Ambiente
Crie um arquivo `.env` na raiz:
```env
GROQ_API_KEY=sua_chave_groq_aqui
DATABASE_URL=postgresql://postgres:postgres@localhost:5435/triage_db
```

### 4. Iniciar o PostgreSQL no Docker
```bash
docker compose up -d
```

### 5. Popular o Banco com Dados Fictícios
```bash
uv run python -m app.db.seed
```

### 6. Iniciar o Servidor API & Dashboard Command Center
```bash
uv run uvicorn app.main:app --reload
```

Acesse no seu navegador:
- 🖥️ **Dashboard Interativo:** **[http://127.0.0.1:8000/](http://127.0.0.1:8000/)**
- 📄 **Swagger API Docs:** **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**

---

## 🛠️ Como capturar screenshots/GIFs incríveis para o seu README e LinkedIn

Para deixar a apresentação visual do seu repositório impecável, siga estas dicas:

1. **Gravando um GIF animado (Recomendado para o LinkedIn & README):**
   - Baixe o **[ScreenToGif](https://www.screentogif.com/)** (gratuito para Windows).
   - Abra a tela em `http://127.0.0.1:8000/`.
   - Grave uma conversa clicando no preset *"Agendar Consulta (João - Válido)"*.
   - Mostre os nós acendendo sequencialmente e clique no botão **"✅ Aprovar Agendamento"** no painel HIL.
   - Salve o GIF como `dashboard_demo.gif` dentro da pasta `docs/` do seu projeto.

2. **Captura de Screenshot Estática:**
   - Abra o Dashboard no navegador, aperte `F12` (DevTools) e acione a visualização limpa ou use a ferramenta de captura do Windows (`Win + Shift + S`).
   - Salve a imagem na pasta `docs/dashboard_preview.png`.
   - No `README.md`, substitua a linha do placeholder por:
     ```markdown
     ![AI Command Center Dashboard](docs/dashboard_preview.png)
     ```

---

## 📁 Estrutura do Repositório

```text
agentic-triage-engine/
├── app/
│   ├── db/              # Conexão SQLAlchemy, Models e Seed Data
│   ├── graph/           # Nós do LangGraph, State Schema e Workflow DAG
│   ├── mcp/             # FastMCP Server (Ferramentas) e Client Adapter
│   ├── static/          # Dashboard Command Center (HTML/Tailwind/JS)
│   └── main.py          # Endpoints FastAPI e Inicialização do Servidor
├── docs/                # Guias de Arquitetura, MCP e Design Multi-Agentes
├── test/                # Script de testes E2E com HIL
├── docker-compose.yml   # Container PostgreSQL (Porta 5435)
├── pyproject.toml       # Dependências gerenciadas via UV
└── README.md            # Documentação Oficial
```

---

## 📄 Licença
Este projeto está sob a licença MIT. Sinta-se livre para usar como estudo ou base para seus próprios sistemas de agentes!
