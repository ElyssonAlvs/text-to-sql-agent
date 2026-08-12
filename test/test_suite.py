import os
import sys
import unittest
from dotenv import load_dotenv

load_dotenv()

# Usa SQLite para testes isolados e independentes do container Postgres
os.environ["DATABASE_URL"] = "sqlite:///./test_triage.db"

from app.db.database import Base, engine, SessionLocal
from app.db.seed import seed_database
from app.graph.workflow import triage_agent
from app.db.models import Cliente, Agendamento

class TestAgenticTriageEngine(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        """Garante a criação das tabelas e população de seed no banco SQLite de testes."""
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        seed_database()

    @classmethod
    def tearDownClass(cls):
        """Remove o arquivo de banco temporário após os testes."""
        try:
            db_file = "./test_triage.db"
            if os.path.exists(db_file):
                os.remove(db_file)
        except Exception:
            pass

    def setUp(self):
        """Limpa agendamentos antes de cada teste."""
        db = SessionLocal()
        try:
            db.query(Agendamento).delete()
            db.commit()
        finally:
            db.close()

    def test_01_valida_cliente_existente_cpf(self):
        """Testa se o nó de validação do banco reconhece o CPF do João da Silva."""
        thread_id = "test-unit-01"
        config = {"configurable": {"thread_id": thread_id}}
        
        input_state = {
            "user_message": "Olá, meu nome é João da Silva e meu CPF é 12345678901.",
            "error_message": None,
            "final_response": None
        }
        
        result = triage_agent.invoke(input_state, config)
        
        self.assertTrue(result.get("client_verified"), "O cliente com CPF 12345678901 deve ser verificado.")
        self.assertIsNotNone(result.get("client_details"))
        self.assertEqual(result["client_details"]["nome"], "João da Silva")

    def test_02_cpf_nao_cadastrado_solicita_clarificacao(self):
        """Testa se um CPF não cadastrado gera o nó de clarificação sem quebrar o fluxo."""
        thread_id = "test-unit-02"
        config = {"configurable": {"thread_id": thread_id}}
        
        input_state = {
            "user_message": "Quero marcar consulta com CPF 99988877700.",
            "error_message": None,
            "final_response": None
        }
        
        result = triage_agent.invoke(input_state, config)
        
        self.assertFalse(result.get("client_verified"), "CPF 99988877700 não deve ser verificado.")
        self.assertIsNotNone(result.get("final_response"), "Deve retornar uma resposta de clarificação.")

    def test_03_subagente_financeiro_com_mcp(self):
        """Testa o sub-agente financeiro consultando a tabela de preços via MCP Server."""
        thread_id = "test-unit-03"
        config = {"configurable": {"thread_id": thread_id}}
        
        input_state = {
            "user_message": "Quero saber os valores das faturas e a tabela de preços de cobrança. Meu CPF é 12345678901",
            "error_message": None,
            "final_response": None
        }
        
        result = triage_agent.invoke(input_state, config)
        
        self.assertEqual(result.get("active_agent"), "financial")
        self.assertIsNotNone(result.get("final_response"))

    def test_04_fluxo_agendamento_completo_com_hil(self):
        """Testa o fluxo completo de agendamento com pausa HIL e confirmação no banco."""
        thread_id = "test-unit-04"
        config = {"configurable": {"thread_id": thread_id}}
        
        # Turno 1: Mensagem completa com CPF, Especialidade, Data e Hora
        msg = "Olá, meu CPF é 12345678901. Quero agendar uma consulta com Cardiologista para amanhã às 14:00."
        result1 = triage_agent.invoke({
            "user_message": msg,
            "error_message": None,
            "final_response": None
        }, config)
        
        self.assertTrue(result1.get("client_verified"))
        self.assertEqual(result1.get("active_agent"), "scheduling")
        self.assertIsNotNone(result1.get("scheduling_data"))
        self.assertIn(result1["scheduling_data"].get("especialidade"), ["Cardiologia", "Cardiologista"])
        
        # Turno 2: Executa aprovação do Supervisor no HIL
        triage_agent.update_state(config, {"human_approved": True, "error_message": None})
        result2 = triage_agent.invoke(None, config)
        
        self.assertIsNotNone(result2.get("final_response"))

    def test_05_consulta_preco_sem_cpf(self):
        """Testa se a consulta de preços funciona sem que o usuário precise fornecer um CPF."""
        thread_id = "test-unit-05"
        config = {"configurable": {"thread_id": thread_id}}
        
        input_state = {
            "user_message": "Qual é o valor das consultas na clínica?",
            "error_message": None,
            "final_response": None
        }
        
        result = triage_agent.invoke(input_state, config)
        
        self.assertEqual(result.get("active_agent"), "financial")
        self.assertIsNotNone(result.get("mcp_tool_results"))
        self.assertIsNotNone(result.get("final_response"))
        self.assertFalse(result.get("client_verified", False))

    def test_06_autenticacao_cliente_login(self):
        """Testa o login prévio do cliente por CPF e inicialização de sessão verificada."""
        from fastapi.testclient import TestClient
        from app.main import app
        
        client = TestClient(app)
        
        # Teste 1: Login com CPF do João da Silva
        res = client.post("/api/v1/auth/login", json={"documento": "12345678901"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data.get("success"))
        self.assertEqual(data["cliente"]["nome"], "João da Silva")
        self.assertIsNotNone(data.get("token"))
        self.assertIsNotNone(data.get("thread_id"))
        
        # Teste 2: Tenta login com CPF inexistente
        res_fail = client.post("/api/v1/auth/login", json={"documento": "00000000000"})
        self.assertEqual(res_fail.status_code, 404)

    def test_07_rejeicao_hil_e_preservacao_especialidade(self):
        """Testa se a rejeição HIL limpa data/hora mas preserva especialidade sem auto-reagendamento."""
        thread_id = "test-unit-07"
        config = {"configurable": {"thread_id": thread_id}}
        
        # Pré-carrega cliente verificado
        triage_agent.update_state(config, {
            "client_verified": True,
            "client_details": {"id": 1, "nome": "João da Silva", "documento": "12345678901"}
        })
        
        # Turno 1: Tenta agendar Pediatria para dia 17 às 10:00
        triage_agent.invoke({
            "user_message": "Quero agendar Pediatria para 17/08/2026 às 10:00",
            "error_message": None,
            "final_response": None
        }, config)
        
        # Turno 2: Rejeição no HIL pelo supervisor
        triage_agent.update_state(config, {"human_approved": False, "error_message": None})
        state_after_rej = triage_agent.invoke(None, config)
        
        # Verifica que o agendamento foi rejeitado e data/hora foram limpos, mas especialidade permaneceu
        sched_data = state_after_rej.get("scheduling_data") or {}
        self.assertEqual(sched_data.get("especialidade"), "Pediatria")
        self.assertIsNone(sched_data.get("data"))
        self.assertIsNone(sched_data.get("hora"))
        
        # Turno 3: Cliente pergunta "quais os horários disponíveis?"
        res_query = triage_agent.invoke({
            "user_message": "quais os horários disponíveis?",
            "error_message": None,
            "final_response": None,
            "human_approved": None
        }, config)
        
        # Não deve disparar HIL novamente (não deve ter data e hora preenchidos)
        new_sched = res_query.get("scheduling_data") or {}
        self.assertIsNone(new_sched.get("data"))
        self.assertIsNone(new_sched.get("hora"))
        self.assertIn("Pediatria", res_query.get("final_response", ""))

    def test_08_bloqueio_horario_duplicado_no_banco(self):
        """Testa se uma consulta já existente no banco de dados impede o agendamento no mesmo horário."""
        db = SessionLocal()
        try:
            # 1. Cria um agendamento prévio de Pediatria no banco para 17/08/2026 às 10:00
            novo_ag = Agendamento(
                cliente_id=1,
                especialidade="Pediatria",
                data_hora="17/08/2026 às 10:00",
                confirmado=True
            )
            db.add(novo_ag)
            db.commit()
        finally:
            db.close()

        thread_id = "test-unit-08"
        config = {"configurable": {"thread_id": thread_id}}
        
        # Pré-carrega cliente verificado
        triage_agent.update_state(config, {
            "client_verified": True,
            "client_details": {"id": 1, "nome": "João da Silva", "documento": "12345678901"}
        })
        
        # Tenta agendar Pediatria exatamente no mesmo horário já ocupado (17/08/2026 às 10:00)
        res = triage_agent.invoke({
            "user_message": "Quero agendar Pediatria para 17/08/2026 às 10:00",
            "error_message": None,
            "final_response": None
        }, config)
        
        # Deve recusar o agendamento por horário ocupado sem avançar para HIL (hora é zerada)
        sched = res.get("scheduling_data") or {}
        self.assertIsNone(sched.get("hora"))
        self.assertIn("não está disponível", res.get("final_response", ""))
        self.assertIn("Horários livres", res.get("final_response", ""))

if __name__ == "__main__":
    unittest.main()

