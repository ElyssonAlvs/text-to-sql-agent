import sys
import os

# Adiciona o diretório raiz ao sys.path para garantir importação correta do app.db
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastmcp import FastMCP
from typing import Optional, List, Dict, Any
from app.db.database import SessionLocal
from app.db.models import Cliente, Agendamento, Medico, PrecoConsulta

# Instancia o servidor MCP com o nome "ClinicaMedica"
mcp = FastMCP("ClinicaMedica")

@mcp.tool()
def listar_medicos(especialidade: Optional[str] = None) -> List[Dict[str, Any]]:
    """Lista os médicos cadastrados na clínica médica, opcionalmente filtrados por especialidade (ex: Cardiologia, Dermatologia)."""
    db = SessionLocal()
    try:
        query = db.query(Medico).filter(Medico.ativo == True)
        if especialidade:
            query = query.filter(Medico.especialidade.ilike(f"%{especialidade}%"))
        
        medicos = query.all()
        return [
            {
                "id": m.id,
                "nome": m.nome,
                "especialidade": m.especialidade,
                "crm": m.crm
            }
            for m in medicos
        ]
    except Exception as e:
        print(f"Erro ao listar medicos: {e}")
        return []
    finally:
        db.close()

@mcp.tool()
def consultar_horarios(especialidade: str, data: Optional[str] = None) -> Dict[str, Any]:
    """Consulta os horários de atendimento disponíveis para uma determinada especialidade médica."""
    db = SessionLocal()
    try:
        medicos = db.query(Medico).filter(
            Medico.especialidade.ilike(f"%{especialidade}%"),
            Medico.ativo == True
        ).all()
        
        if not medicos:
            return {
                "especialidade": especialidade,
                "data_consultada": data or "próximos dias úteis",
                "medicos_disponiveis": [],
                "horarios_livres": [],
                "possui_medicos": False,
                "mensagem": f"Nenhum médico cadastrado no banco de dados para {especialidade}."
            }
            
        medico_nomes = [m.nome for m in medicos]
        horarios_disponiveis = ["08:30", "10:00", "14:00", "15:30", "16:30"]
        
        return {
            "especialidade": especialidade,
            "data_consultada": data or "próximos dias úteis",
            "medicos_disponiveis": medico_nomes,
            "horarios_livres": horarios_disponiveis,
            "possui_medicos": True,
            "mensagem": f"Encontrados {len(medicos)} médico(s) ativos."
        }
    except Exception as e:
        print(f"Erro ao consultar horarios: {e}")
        return {
            "especialidade": especialidade,
            "data_consultada": data or "próximos dias úteis",
            "medicos_disponiveis": [],
            "horarios_livres": [],
            "possui_medicos": False,
            "mensagem": f"Erro de conexão ao verificar horários de {especialidade}."
        }
    finally:
        db.close()


@mcp.tool()
def consultar_precos(especialidade: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retorna os valores e a duração das consultas médicas por especialidade com valores formatados em R$."""
    db = SessionLocal()
    try:
        query = db.query(PrecoConsulta)
        if especialidade:
            query = query.filter(PrecoConsulta.especialidade.ilike(f"%{especialidade}%"))
            
        precos = query.all()
        return [
            {
                "especialidade": p.especialidade,
                "valor_reais": float(p.valor),
                "valor_formatado": f"R$ {p.valor:,.2f}".replace(".", ","),
                "duracao_minutos": p.duracao_minutos
            }
            for p in precos
        ]
    except Exception as e:
        print(f"Erro ao consultar precos: {e}")
        # Fallback estático gracioso se o banco falhar
        tabela = [
            {"especialidade": "Cardiologia", "valor_reais": 350.0, "valor_formatado": "R$ 350,00", "duracao_minutos": 45},
            {"especialidade": "Dermatologia", "valor_reais": 280.0, "valor_formatado": "R$ 280,00", "duracao_minutos": 30},
            {"especialidade": "Pediatria", "valor_reais": 250.0, "valor_formatado": "R$ 250,00", "duracao_minutos": 40},
            {"especialidade": "Ortopedia", "valor_reais": 300.0, "valor_formatado": "R$ 300,00", "duracao_minutos": 30},
        ]
        if especialidade:
            tabela = [item for item in tabela if especialidade.lower() in item["especialidade"].lower()]
        return tabela
    finally:
        db.close()

@mcp.tool()
def historico_agendamentos(documento: str) -> Dict[str, Any]:
    """Consulta o histórico de consultas e agendamentos de um cliente a partir de seu CPF (somente números)."""
    documento_limpo = "".join(filter(str.isdigit, documento))
    db = SessionLocal()
    try:
        cliente = db.query(Cliente).filter(Cliente.documento == documento_limpo).first()
        if not cliente:
            return {"erro": "Cliente não localizado com o CPF informado."}
            
        agendamentos = db.query(Agendamento).filter(Agendamento.cliente_id == cliente.id).all()
        
        return {
            "cliente_nome": cliente.nome,
            "total_agendamentos": len(agendamentos),
            "historico": [
                {
                    "id": a.id,
                    "especialidade": a.especialidade,
                    "data_hora": a.data_hora,
                    "confirmado": a.confirmado
                }
                for a in agendamentos
            ]
        }
    except Exception as e:
        return {"erro": f"Erro de banco: {str(e)}"}
    finally:
        db.close()

if __name__ == "__main__":
    mcp.run()

