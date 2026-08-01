# Agentic Triage Engine (Orquestrador de Micro-Agentes de Baixo Custo)

Este projeto foi projetado especificamente para rodar com **custo zero de inferência de LLM** e em ambiente local/gratuito. Ele demonstra como orquestrar múltiplos nós de decisão usando **LangGraph**, **FastAPI** e **PostgreSQL**, utilizando o modelo **Llama 3.1 8B** (via API gratuita da Groq) e validação de regras determinísticas em Python.

## 📐 Arquitetura do Grafo (LangGraph)

O fluxo do agente é dividido em micro-tarefas para garantir alta acurácia do modelo de 8B:

```mermaid
graph TD
    A[Chamado do Usuário] --> B[Nó: Categorizar Intenção]
    B --> C[Nó: Extrair Dados Estruturados]
    C --> D[Nó: Validar no PostgreSQL]
    D -- Erro ou Não Cadastrado --> E[Nó: Solicitar Clarificação]
    D -- Sucesso/Cadastro Válido --> F[Nó: Executar Ação & Resposta]
```

## 🛠️ Tecnologias Utilizadas
- **Backend:** Python 3.11+ & FastAPI
- **Orquestração de Agente:** LangGraph (Stateful Multi-Agent Orchestration)
- **Modelos de Linguagem (SLMs):** Groq API (Llama 3.1 8B ou Llama 3.3 70B gratuito) / Ollama Local
- **Validação de Schemas:** Pydantic V2
- **Banco de Dados:** PostgreSQL (rodando em Docker)
- **ORM:** SQLAlchemy com PostgreSQL

## 📂 Estrutura do Projeto

Abaixo está a estrutura criada no diretório `C:\Users\elyss\Desktop\Projects\agentic-triage-engine\`:
- `docker-compose.yml`: Sobe o banco PostgreSQL localmente.
- `requirements.txt`: Dependências do projeto.
- `app/main.py`: Endpoints HTTP do FastAPI para receber as solicitações.
- `app/graph/state.py`: Definição de estados e schemas Pydantic.
- `app/graph/nodes.py`: Lógica de execução de cada nó.
- `app/graph/workflow.py`: Montagem do grafo LangGraph.
- `app/db/database.py`: Conexão com o banco de dados.
- `app/db/models.py`: Modelos das tabelas do Postgres.

## 🚀 Como Executar o Projeto

1. **Configurar o ambiente virtual:**
   ```bash
   python -m venv venv
   .\venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Configurar as Variáveis de Ambiente:**
   Crie um arquivo `.env` na raiz do projeto:
   ```env
   GROQ_API_KEY=sua_chave_aqui
   DATABASE_URL=postgresql://postgres:postgres@localhost:5432/triage_db
   ```

3. **Subir o Banco de Dados (Docker):**
   ```bash
   docker-compose up -d
   ```

4. **Popular o banco de dados (Opcional):**
   Crie uma tabela `clientes` e insira dados fictícios para testar a validação.

5. **Iniciar a API:**
   ```bash
   uvicorn app.main:app --reload
   ```

Acesse a documentação interativa em: `http://127.0.0.1:8000/docs`
