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
    finally:
        db.close()

@mcp.tool()
def consultar_horarios(especialidade: str, data: Optional[str] = None) -> Dict[str, Any]:
    """Consulta os horários de atendimento disponíveis para uma determinada especialidade médica."""
    db = SessionLocal()
    try:
        # Busca médicos da especialidade
        medicos = db.query(Medico).filter(
            Medico.especialidade.ilike(f"%{especialidade}%"),
            Medico.ativo == True
        ).all()
        
        medico_nomes = [m.nome for m in medicos]
        
        # Gera slots disponíveis padrão para demonstração
        horarios_disponiveis = ["08:30", "10:00", "14:00", "15:30", "16:30"]
        
        return {
            "especialidade": especialidade,
            "data_consultada": data or "próximos dias úteis",
            "medicos_disponiveis": medico_nomes,
            "horarios_livres": horarios_disponiveis
        }
    finally:
        db.close()

@mcp.tool()
def consultar_precos(especialidade: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retorna os valores e a duração das consultas médicas por especialidade."""
    db = SessionLocal()
    try:
        query = db.query(PrecoConsulta)
        if especialidade:
            query = query.filter(PrecoConsulta.especialidade.ilike(f"%{especialidade}%"))
            
        precos = query.all()
        return [
            {
                "especialidade": p.especialidade,
                "valor_reais": p.valor,
                "duracao_minutos": p.duracao_minutos
            }
            for p in precos
        ]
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
    finally:
        db.close()

if __name__ == "__main__":
    mcp.run()
