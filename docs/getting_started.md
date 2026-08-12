# Como Iniciar e Testar o Projeto

Este guia explica como colocar o **Agentic Triage Engine** para rodar localmente e realizar os primeiros testes usando o gerenciador de pacotes **UV**.

---

## 📋 Pré-requisitos

1. **Python 3.12+** instalado.
2. **Docker** e **Docker Compose** instalados e em execução.
3. Chave de API da **Groq** (obtenha em [console.groq.com](https://console.groq.com)).

---

## 🚀 Passo a Passo de Inicialização

### 1. Clonar o Repositório & Instalar Dependências
Como o projeto está utilizando o **UV**, você não precisa instalar o virtualenv manualmente:
```powershell
git clone https://github.com/ElyssonAlvs/agentic-triage-engine.git
cd agentic-triage-engine
uv sync
```

### 2. Configurar Variáveis de Ambiente
Copie o arquivo de exemplo `.env.example` para `.env`:
```powershell
copy .env.example .env
```
Abra o arquivo `.env` e insira sua chave `GROQ_API_KEY`.

### 3. Subir o Banco de Dados (PostgreSQL)
Inicie o container do PostgreSQL em segundo plano:
```powershell
docker compose up -d
```
> *Nota: O banco está configurado para expor a porta externa `5435` no host para evitar conflitos com instalações locais padrão.*

### 4. Criar as Tabelas e Popular Dados de Teste
Rode o script de seed para criar as tabelas e registrar o corpo médico, preços e o paciente de teste (`João da Silva` com CPF `12345678901`):
```powershell
uv run python -m app.db.seed
```

### 5. Executar a Suíte de Testes Automatizados
Rode a suíte unitária para validar toda a arquitetura (6 testes unitários isolados em banco SQLite temporário):
```powershell
uv run python -m unittest test/test_suite.py
```

### 6. Iniciar o Servidor API & Dashboard
Inicie o servidor Uvicorn:
```powershell
uv run uvicorn app.main:app --reload
```

---

## 🖥️ Acessando a Aplicação

Abra o seu navegador nos links:

*   💬 **Interface de Chat do Paciente (com Login Modal):** **[http://127.0.0.1:8000/](http://127.0.0.1:8000/)**
*   🖥️ **Dashboard de Observabilidade & Supervisão (HIL):** **[http://127.0.0.1:8000/dashboard](http://127.0.0.1:8000/dashboard)**
*   📄 **Swagger API Docs (FastAPI):** **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**

---

## 🧪 Testando os Principais Cenários

### Cenário A: Teste Rápido de Agendamento Autenticado (1-Clique)
1. Acesse `http://127.0.0.1:8000/`.
2. No modal de login, clique no botão **`[⚡ Entrar como João da Silva (CPF: 12345678901)]`**.
3. No chat, digite: *"Quero agendar Pediatria para amanhã às 14:00"*.
4. O assistente confirmará que os dados estão completos e enviará para a recepção.
5. Em outra aba, acesse `http://127.0.0.1:8000/dashboard` e clique em **"✅ Aprovar Agendamento"**.
6. Volte ao chat do paciente e observe o status confirmado!

### Cenário B: Prevenção de Conflito de Horários
1. Tente agendar exatamente a mesma consulta no mesmo horário (`Pediatria` amanhã às `14:00`).
2. O sistema consultará o banco via MCP, identificará que o horário já está ocupado e responderá informando os horários restantes disponíveis!

### Cenário C: Consulta de Preços sem Autenticação
1. No chat ou via Swagger API (`POST /api/v1/financial`), pergunte: *"Quais são os valores das consultas?"*.
2. O sub-agente financeiro chamará a ferramenta MCP `consultar_precos` e apresentará a tabela oficial sem exigir CPF.
