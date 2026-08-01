# Arquitetura do Agentic Triage Engine

Este documento detalha o funcionamento técnico, o fluxo de dados e a arquitetura do orquestrador de triagem baseado em LangGraph, FastAPI e PostgreSQL.

---

## 📐 Fluxo de Execução (Grafo de Estados)

A triagem é orquestrada como um grafo direcionado acíclico (DAG) através do **LangGraph**. A grande vantagem dessa abordagem é dividir um problema complexo em micro-etapas de responsabilidade única.

```mermaid
graph TD
    A[Chamado do Usuário] --> B[Nó: Classificar Intenção]
    B --> C[Nó: Extrair Dados Estruturados]
    C --> D[Nó: Validar no PostgreSQL]
    D -- CPF Não Encontrado/Inválido --> E[Nó: Solicitar Clarificação]
    D -- CPF Válido & Ativo --> F[Nó: Resposta Final / Sucesso]
    E --> G[Fim do Fluxo]
    F --> G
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
*   `final_response` (str): Resposta curta gerada pelo assistente para o usuário.

---

## ⚙️ Funcionamento dos Nós (Nodes)

### 1. Classificação de Intenção (`classify_intent_node`)
*   **Ação:** Envia a mensagem do usuário ao LLM (Groq) solicitando a categoria ideal.
*   **Diferencial:** Utiliza a técnica de *Structured Output* com Pydantic para garantir que o retorno seja mapeado diretamente para uma chave do Enum `IntentCategory`.

### 2. Extração de Entidades (`extract_entities_node`)
*   **Ação:** Analisa a mensagem para mapear CPF/CNPJ, nomes e valores financeiros citados.
*   **Tratamento de Dados:** Filtra os caracteres não numéricos de documentos para validação no banco.

### 3. Validação no Banco de Dados (`validate_postgres_node`)
*   **Ação:** Executa uma query SQL direta (via SQLAlchemy) usando o CPF extraído.
*   **Custo Zero:** Não utiliza inteligência artificial nesta etapa, eliminando custos de token e garantindo acurácia absoluta (100% livre de alucinações).

### 4A. Clarificação (`clarify_request_node`)
*   **Ação:** Caso o cliente não seja encontrado ou falte o CPF, o LLM gera uma resposta solicitando o dado que falta de forma sucinta e direta.

### 4B. Resposta de Sucesso (`generate_final_response_node`)
*   **Ação:** Gera o feedback profissional resumindo os dados cadastrais validados no banco e o sucesso da triagem.

---

## 🛠️ Tecnologias Utilizadas

*   **LangGraph:** Gerenciador do ciclo de vida e navegação do grafo de estados.
*   **Groq API (Llama 3.3 70B / Llama 3.1 8B):** Processador de inferência rápida.
*   **SQLAlchemy / Psycopg2:** ORM e driver para manipulação do PostgreSQL.
*   **UV:** Gerenciador ultra-rápido de ambiente e dependências Python.
