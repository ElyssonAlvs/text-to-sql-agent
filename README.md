# Agentic Triage Engine (Orquestrador de Micro-Agentes de Baixo Custo)

Este projeto demonstra como construir um motor de triagem inteligente e de baixo custo utilizando **LangGraph**, **FastAPI** e **PostgreSQL**. A inferência do LLM é realizada de forma gratuita utilizando a API da **Groq** (com suporte aos modelos Llama 3.1 8B e Llama 3.3 70B).

O grande diferencial deste projeto é a arquitetura híbrida: decisões cognitivas são feitas pela IA (Classificação e Extração), enquanto validações de regras de negócios críticas são executadas de forma determinística em Python diretamente no banco de dados, eliminando custos desnecessários com tokens e o risco de alucinações.

---

## 📐 Arquitetura do Grafo (LangGraph)

O fluxo do agente é dividido em nós sequenciais e condicionais para garantir alta acurácia e resiliência:

```mermaid
graph TD
    A[Chamado do Usuário] --> B[Nó: Classificar Intenção]
    B --> C[Nó: Extrair Dados Estruturados]
    C --> D[Nó: Validar no PostgreSQL]
    D -- CPF Não Cadastrado/Inválido --> E[Nó: Solicitar Clarificação]
    D -- CPF Válido & Ativo --> F[Nó: Resposta Final / Sucesso]
```

Para mais detalhes sobre as responsabilidades de cada nó e o fluxo de dados, consulte o documento [`docs/architecture.md`](docs/architecture.md).

---

## 🛠️ Tecnologias Utilizadas

- **Gerenciador de Pacotes:** [UV](https://github.com/astral-sh/uv) (Ambiente virtual e dependências ultra-rápidos)
- **Backend:** Python 3.12+ & FastAPI
- **Orquestração de Agente:** LangGraph (Stateful Multi-Agent)
- **Modelos de Linguagem:** Groq API (Llama 3.3 70B / Llama 3.1 8B)
- **Banco de Dados:** PostgreSQL (Docker) com SQLAlchemy

---

## 🚀 Como Executar o Projeto

Consulte o documento completo [`docs/getting_started.md`](docs/getting_started.md) ou siga o resumo rápido abaixo:

### 1. Inicializar o Ambiente
O projeto é gerenciado com o **UV**. Sincronize o ambiente e instale as dependências com o comando:
```bash
uv sync
```

### 2. Configurar Variáveis de Ambiente
Crie um arquivo `.env` na raiz do projeto (um template foi fornecido):
```env
GROQ_API_KEY=sua_chave_groq_aqui
DATABASE_URL=postgresql://postgres:postgres@localhost:5435/triage_db
```
*(Nota: A porta padrão do banco de dados foi alterada para `5435` para evitar conflitos com instâncias de banco de dados locais).*

### 3. Iniciar o PostgreSQL (Docker)
```bash
docker compose up -d
```

### 4. Criar as Tabelas e Inserir Dados Fictícios
Rode o script de seed para popular o banco de dados com o cliente de teste `João da Silva` (CPF `12345678901`):
```bash
uv run python -m app.db.seed
```

### 5. Iniciar o Servidor API
```bash
uv run uvicorn app.main:app --reload
```

Acesse a documentação interativa para disparar as solicitações em: **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**
