# 🔐 Fluxo de Autenticação & Integração Real de Produção

Este documento explica como a autenticação de pacientes funciona no **Agentic Triage Engine**, detalhando a ponte entre o **cenário real de uso** e a **arquitetura de demonstração**.

---

## 🌐 Cenário Real de Produção vs. Arquitetura do Repositório

### Como seria em um sistema de produção real:
1. O paciente navega pelo **website institucional da clínica** (portal comercial/marketing).
2. Ao clicar em *"Agendar Consulta"* ou *"Falar com Atendimento"*, ele informa seu **CPF** no portal da clínica.
3. O portal realiza a autenticação e redireciona o paciente para a **plataforma de triagem** (este motor LangGraph).
4. O CPF do paciente atua como **token de sessão e identificador único**.

### Como está implementado neste repositório:
Para demonstrar todo o ciclo de vida sem necessidade de montar dois sites separados, a própria interface de chat (`index.html`) inclui um **Modal de Identificação do Paciente** que simula exatamente essa entrada.

```mermaid
sequenceDiagram
    participant P as 👤 Paciente
    participant S as 🌐 Site da Clínica (Portal)
    participant T as 🤖 Engine de Triagem (FastAPI)
    participant DB as 🗄️ Database (PostgreSQL)
    participant LG as ⚡ LangGraph State

    P->>S: Accessa site da clínica
    S->>T: Redireciona para /triagem (Login Modal)
    P->>T: Informa CPF (12345678901)
    T->>DB: SELECT * FROM clientes WHERE documento = '12345678901'
    DB-->>T: Retorna cliente (João da Silva)
    
    Note over T,LG: Pre-seeding do Estado LangGraph
    T->>LG: update_state(client_verified=True, client_details={...})
    T-->>P: JWT Session Token + thread_id
    
    P->>T: "Quero agendar Pediatria para amanhã às 14:00"
    T->>LG: invoke(user_message, config)
    Note over LG: Pula validate_postgres<br/>(client_verified=True)
    LG->>LG: classify → extract → scheduling_agent
    LG-->>T: HIL interrupt (confirm_appointment)
    T-->>P: "Agendamento enviado para confirmação da recepção."
```

---

## ⚡ Pré-inicialização do Estado no LangGraph (`update_state`)

Uma das maiores dores de cabeça ao construir assistentes conversacionais autenticados é o agente **"esquecer" que o usuário já está logado** e perguntar o CPF novamente no meio da conversa.

No nosso ecossistema, resolvemos isso via **Pre-seeding do Checkpointer**:

```python
# app/main.py — Rota POST /api/v1/auth/login
config = {"configurable": {"thread_id": thread_id}}

triage_agent.update_state(config, {
    "client_verified": True,
    "client_details": cliente_dict,
    "registration_pending": False,
    "final_response": f"Olá, {cliente.nome}! Seu cadastro está ativo em nosso sistema."
})
```

### O que acontece no Grafo com o Estado Pré-carregado:

1. Quando o nó `validate_postgres_node` executa, ele verifica:
   ```python
   if state.get("client_verified") is True and not documento:
       return {"client_verified": True, "error_message": None}
   ```
2. O nó reconhece imediatamente que o paciente é confiável e **evita chamadas redundantes ao banco ou ao LLM**.
3. O fluxo transiciona direto para o roteador por intenção (`routing_after_validation`).

---

## 🔑 Segurança da Sessão

- **JWT (JSON Web Token)**: Cada sessão aberta gera um JWT contendo o `thread_id` assinado digitalmente.
- **Isolamento por Thread**: O LangGraph utiliza o `thread_id` para salvar checkpoints independentes no `MemorySaver`. Dois pacientes conversando simultaneamente possuem históricos e estados 100% isolados.
- **Validação no Cabeçalho**: As rotas `/api/v1/triage`, `/api/v1/triage/approve` e `/api/v1/triage/state` exigem o cabeçalho `Authorization: Bearer <token>`.

---

## ⚡ Usuário de Teste (1-Clique)

Para agilizar avaliações e testes de demonstração, o banco inclui por padrão o cliente de teste:

| Propriedade | Valor |
|-------------|-------|
| **Nome** | João da Silva |
| **CPF** | `12345678901` |
| **E-mail** | joao@email.com |
| **Status** | Ativo |

Na tela inicial, basta clicar no botão **`[⚡ Entrar como João da Silva (CPF: 12345678901)]`** para autenticar instantaneamente.
