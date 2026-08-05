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
        self.assertEqual(result1["scheduling_data"].get("especialidade"), "Cardiologista")
        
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

if __name__ == "__main__":
    unittest.main()

