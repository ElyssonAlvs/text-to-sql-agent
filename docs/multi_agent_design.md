# Design Blueprint: Multi-Agentes com Human-in-the-Loop (HIL)

Este documento detalha o planejamento arquitetural para expandir o **Agentic Triage Engine** de um fluxo linear simples para uma arquitetura de múltiplos sub-agentes com suporte para aprovação humana (Human-in-the-Loop).

---

## 🏗️ Nova Arquitetura do Sistema

```mermaid
graph TD
    A[Chamado do Usuário] --> B[Nó Master: Triagem]
    B --> C{Direcionar por Intenção}
    
    %% Sub-Agente de Agendamento
    C -- AGENDAMENTO --> D[Sub-Agente: Agendador]
    D --> E{Solicitação de Agenda Completa?}
    E -- Sim --> F["Nó de Aprovação Humana (INTERRUPT)"]
    E -- Não --> D
    
    %% Sub-Agente Financeiro
    C -- FINANCEIRO --> H[Sub-Agente: Financeiro]
    
    %% Fluxo de Aprovação Humana
    F -- Aprovado pelo Admin --> G[Nó: Gravar Agendamento no Banco]
    F -- Rejeitado/Alterado --> I[Nó: Notificar Usuário]
```

---

## 🛠️ Novas Peças de Código Necessárias

### 1. Extensão do Estado (`TriageState`)
Adicionaremos novos campos em [`app/graph/state.py`](file:///C:/Users/elyss/Desktop/Projects/agentic-triage-engine/app/graph/state.py) para gerenciar o estado dos sub-agentes e da aprovação humana:
*   `active_agent` (str): Qual sub-agente está controlando a conversa atualmente.
*   `scheduling_data` (dict): Detalhes temporários da consulta antes da confirmação (Ex: especialidade, data, hora).
*   `human_approved` (bool): Flag que determina se a ação foi validada por um supervisor.

### 2. Implementação do Checkpointer (LangGraph Persistence)
Para o suporte de interrupção (HIL), precisamos salvar o estado da conversa a cada passo. Usaremos o `MemorySaver` do LangGraph, que gerencia sessões através de um identificador de thread (`thread_id`).

```python
from langgraph.checkpoint.memory import MemorySaver
memory = MemorySaver()
triage_agent = workflow.compile(checkpointer=memory, interrupt_before=["confirm_appointment"])
```

### 3. Criação dos Sub-Agentes
Criaremos nós especialistas dedicados:
*   `scheduling_agent_node`: Conversa com o usuário para extrair especialidade e horário desejado.
*   `financial_agent_node`: Oferece suporte financeiro, consulta faturas ou emite PIX de consulta.

---

## 🔄 Fluxo de Trabalho (Workflow) do HIL

1.  **Usuário:** *"Gostaria de marcar uma consulta com cardiologista dia 10 às 15h, meu CPF é 12345678901"*
2.  **Triador Master:** Identifica o usuário no Postgres e encaminha para o **Sub-Agente Agendador**.
3.  **Sub-Agente Agendador:** Preenche os dados de `scheduling_data`. Como as informações estão completas, o fluxo vai para o nó `confirm_appointment`.
4.  **Sistema (LangGraph):** Devido à configuração `interrupt_before`, o LangGraph **pausa a execução** antes do nó e salva o estado. A requisição HTTP responde que a ação está pendente de aprovação humana.
5.  **Admin / Médico:** Envia um comando na API `POST /api/v1/triage/approve` informando se aprova ou cancela.
6.  **Sistema (LangGraph):** O fluxo é retomado, grava no banco (se aprovado) ou pede novas informações (se rejeitado).
