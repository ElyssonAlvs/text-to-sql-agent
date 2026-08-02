# Guia Completo: Servidor MCP Customizado da Clínica

Este documento é o seu guia prático para entender e operar o **MCP Server (Model Context Protocol)** customizado da clínica médica.

---

## 💡 O que é o MCP neste projeto?

O **Model Context Protocol (MCP)** é um protocolo padrão de mercado que permite aos agentes de IA (como nosso LangGraph) consultar ferramentas externas de forma desassociada.

No nosso projeto, o **MCP Server** atua como uma "bolsa de ferramentas" oficial da clínica médica. Ele encapsula o acesso ao PostgreSQL e expõe 4 ferramentas bem definidas via transporte `stdio`:

1. `listar_medicos(especialidade)`: Consulta o corpo médico ativo.
2. `consultar_horarios(especialidade, data)`: Retorna os slots de horários livres para atendimento.
3. `consultar_precos(especialidade)`: Consulta a tabela oficial de valores e duração das consultas.
4. `historico_agendamentos(documento)`: Retorna o histórico de consultas de um paciente pelo CPF.

---

## 🛠️ Arquitetura do MCP Server

```text
LangGraph Agent (Orquestrador)
       │
   (stdio JSON-RPC)
       │
       ▼
FastMCP Server (`app/mcp/clinic_server.py`)
       │
 (SQLAlchemy)
       │
       ▼
PostgreSQL Database
  ├── clientes
  ├── medicos
  ├── precos_consulta
  └── agendamentos
```

---

## 🚀 Como testar o MCP Server isoladamente (Standalone)

Você pode inspecionar e testar as ferramentas do MCP Server sem precisar rodar a API web:

### 1. Inspecionar as ferramentas registradas no FastMCP
```powershell
uv run python -c "import asyncio; from app.mcp.clinic_server import mcp; print([t.name for t in asyncio.run(mcp.list_tools())])"
```

### 2. Invocar uma ferramenta MCP via client Python
```powershell
uv run python -c "from app.mcp.client import call_mcp_tool_sync; print(call_mcp_tool_sync('consultar_precos', especialidade='Cardiologia'))"
```

---

## 🧬 Como o LangGraph consome o MCP Server

No arquivo `app/mcp/client.py`, utilizamos o adaptador oficial `langchain-mcp-adapters` (`MultiServerMCPClient`). 

Quando um sub-agente (como o `scheduling_agent_node` ou `financial_agent_node`) é acionado no LangGraph:
1. O sub-agente chama `call_mcp_tool_sync("consultar_horarios", especialidade="...")`.
2. O adaptador abre uma sessão em segundo plano com o processo `python -m app.mcp.clinic_server`.
3. O FastMCP processa a query SQL e retorna os dados JSON.
4. O nó salva esses dados no estado em `mcp_tool_results` e responde ao usuário com dados oficiais da clínica.
