# 🧪 Guia de Testes do Agentic Triage Engine

Este documento contém o plano de testes completo do projeto, cobrindo **testes automatizados (E2E / Suíte Python)** e **cenários de testes manuais no Dashboard Web**.

---

## ⚡ 1. Como Executar a Suíte de Testes Automatizados

A suíte automatizada em [`test/test_suite.py`](test_suite.py) utiliza o `unittest` padrão do Python e testa todos os nós do LangGraph, a integração com o PostgreSQL e as ferramentas MCP.

### Executar a suíte de testes:
```bash
uv run python -m test.test_suite
```

### O que a suíte valida automaticamente:
- ✅ **Test 01 (`test_01_valida_cliente_existente_cpf`):** Valida a verificação determinística de CPF (`12345678901`) no banco de dados local com **0 consumo de tokens**.
- ✅ **Test 02 (`test_02_cpf_nao_cadastrado_solicita_clarificacao`):** Testa a resiliência a CPFs não cadastrados, acionando o nó de clarificação sem quebrar a execução.
- ✅ **Test 03 (`test_03_subagente_financeiro_com_mcp`):** Valida a chamada do sub-agente financeiro ao servidor **FastMCP** (`consultar_precos`).
- ✅ **Test 04 (`test_04_fluxo_agendamento_completo_com_hil`):** Testa o fluxo completo de agendamento, verificando o disparo da interrupção **Human-in-the-Loop (HIL)** e a gravação da consulta no PostgreSQL após a aprovação do supervisor.

---

## 🖥️ 2. Cenários de Testes Manuais no Dashboard Web

Acesse o Dashboard em **[http://127.0.0.1:8000/](http://127.0.0.1:8000/)** para executar os testes manuais interativos:

### 📋 Cenário A: Agendamento Completo + Human-in-the-Loop (HIL)
1. **Ação:** Clique no preset **`📅 Agendar Consulta (João - Válido)`**.
2. **Entrada enviada:** `"Olá, gostaria de agendar uma consulta com Cardiologista para amanhã às 14:00. Meu CPF é 12345678901"`
3. **Resultado Esperado no Grafo:**
   - Nós `classify_intent` e `extract_entities` acendem indicando extração dos dados.
   - Nó `validate_postgres` acende com badge `💰 0 TOKENS (SQL Puro)`.
   - Nó `scheduling_agent` é acionado e consulta horários no servidor MCP.
   - Nó `confirm_appointment` entra em estado **🛑 PAUSADO (HIL)** com card amarelo piscando.
4. **Ação do Supervisor:** Clique no botão verde **`✅ Aprovar Agendamento`**.
5. **Resultado Final:** A consulta é salva no banco PostgreSQL e a resposta final de confirmação aparece no chat.

---

### 💳 Cenário B: Consulta de Valores via FastMCP Server
1. **Ação:** Clique no preset **`💳 Tabela de Preços (MCP)`**.
2. **Entrada enviada:** `"Qual o valor da consulta com dermatologista e ortopedista?"`
3. **Resultado Esperado no Grafo:**
   - Nó `classify_intent` detecta a intenção `FINANCEIRO`.
   - Sub-agente `financial_agent` executa a ferramenta MCP `consultar_precos`.
   - O painel **Ferramentas FastMCP** na direita exibe a tabela de preços oficial retornada via JSON.
   - O assistente responde com os valores oficiais (ex: Cardiologia R$ 350, Dermatologia R$ 280).

---

### ❌ Cenário C: CPF Inválido ou Não Cadastrado
1. **Ação:** Clique no preset **`❌ CPF Não Cadastrado`**.
2. **Entrada enviada:** `"Quero agendar exames. Meu CPF é 99988877700"`
3. **Resultado Esperado no Grafo:**
   - Nó `validate_postgres` identifica que o cliente não existe no banco.
   - Nó `clarify_request` acende em vermelho/alerta.
   - O assistente responde educadamente solicitando a correção do documento ou cadastro.

---

### 🔄 Cenário D: Atendimento Multiturno (Por Etapas)
1. **Turno 1:** Digite `"Olá, meu CPF é 12345678901"` ➔ Valida o cliente no banco.
2. **Turno 2:** Digite `"Quero agendar uma consulta"` ➔ O sub-agente agendador identifica a falta de especialidade/data/hora e solicita as informações.
3. **Turno 3:** Digite `"Pode ser com Cardiologista amanhã às 15:30"` ➔ Preenche os dados pendentes e aciona a interrupção **Human-in-the-Loop**.

---

## 📊 Relatório de Cobertura de Testes

| Componente Testado | Tipo de Teste | Status |
|---|---|---|
| Classificação de Intenção (`classify_intent`) | Unitário / Automatizado | ✅ Passando |
| Extração Estruturada Pydantic (`extract_entities`) | Unitário / Automatizado | ✅ Passando |
| Validação Determinística DB (`validate_postgres`) | Unitário (0 tokens) | ✅ Passando |
| Sub-Agente Financeiro + FastMCP (`financial_agent`) | Integração MCP | ✅ Passando |
| Sub-Agente Agendador + HIL (`scheduling_agent`) | E2E + Interrupção | ✅ Passando |
| Persistência PostgreSQL (`Agendamento`) | Integração Banco | ✅ Passando |
