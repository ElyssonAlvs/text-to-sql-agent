# Como Iniciar e Testar o Projeto

Este guia explica como colocar o Agentic Triage Engine para rodar localmente e realizar os primeiros testes usando o gerenciador de pacotes **UV**.

---

## 📋 Pré-requisitos

1. **Python 3.12+** instalado.
2. **Docker** e **Docker Compose** instalados e em execução.
3. Chave de API da **Groq** configurada no arquivo `.env`.

---

## 🚀 Passo a Passo

### 1. Inicializar o Ambiente
Como o projeto está utilizando o **UV**, você não precisa instalar o virtualenv manualmente. O UV cuida de tudo.

Instale as dependências declaradas no `pyproject.toml`:
```powershell
uv sync
```

### 2. Subir o Banco de Dados (PostgreSQL)
Inicie o container do PostgreSQL em segundo plano:
```powershell
docker compose up -d
```
> *Nota: O banco está configurado para expor a porta externa `5435` para evitar conflitos com outras instalações locais.*

### 3. Criar as Tabelas e Popular Dados de Teste
Rode o script de seed para criar a tabela de clientes e registrar um cliente fictício (`João da Silva` com CPF `12345678901`):
```powershell
uv run python -m app.db.seed
```

### 4. Executar Teste de Integração E2E
Você pode rodar o teste de integração automatizado para validar todo o fluxo do LangGraph e a aprovação de ponta a ponta:
```powershell
uv run python -m test.test_e2e
```

### 5. Iniciar a API FastAPI
Inicie o servidor de desenvolvimento:
```powershell
uv run uvicorn app.main:app --reload
```

---

## 🧪 Realizando Testes

Acesse a documentação interativa oficial do FastAPI em:
👉 **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**

### Exemplo de Teste 1 (Falta de Documento)
*   **Endpoint:** `POST /api/v1/triage`
*   **Payload:**
    ```json
    {
      "message": "Gostaria de agendar uma consulta médica para amanhã."
    }
    ```
*   **Resposta esperada:** O bot identificará que falta o CPF/CNPJ e gerará uma resposta curta solicitando o documento.

### Exemplo de Teste 2 (Sucesso - Validação Completa)
*   **Endpoint:** `POST /api/v1/triage`
*   **Payload:**
    ```json
    {
      "message": "Olá, meu nome é João da Silva, meu CPF é 123.456.789-01 e eu gostaria de agendar uma consulta."
    }
    ```
*   **Resposta esperada:** O bot extrairá o CPF, validará no PostgreSQL, retornará a confirmação do cliente de ID 1 e gerará uma mensagem curta de sucesso.
