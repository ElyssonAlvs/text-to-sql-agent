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
def consultar_horarios(especialidade: str, data: Optional[str] = None, documento: Optional[str] = None) -> Dict[str, Any]:
    """Consulta os horários de atendimento disponíveis para uma determinada especialidade médica verificando conflitos no banco de dados."""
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
                "horarios_ocupados": [],
                "possui_medicos": False,
                "mensagem": f"Nenhum médico cadastrado no banco de dados para {especialidade}."
            }
            
        medico_nomes = [m.nome for m in medicos]
        medico_count = len(medicos)
        todos_horarios = ["08:30", "10:00", "14:00", "15:30", "16:30"]
        
        # 1. Agendamentos existentes para a especialidade
        agendamentos_especialidade = db.query(Agendamento).filter(
            Agendamento.especialidade.ilike(f"%{especialidade}%")
        ).all()
        
        # 2. Se documento foi informado, busca agendamentos do próprio cliente (evita choque do mesmo cliente)
        agendamentos_cliente = []
        if documento:
            doc_limpo = "".join(filter(str.isdigit, documento))
            cliente = db.query(Cliente).filter(Cliente.documento == doc_limpo).first()
            if cliente:
                agendamentos_cliente = db.query(Agendamento).filter(
                    Agendamento.cliente_id == cliente.id
                ).all()

        todos_agendamentos = list({ag.id: ag for ag in (agendamentos_especialidade + agendamentos_cliente)}.values())
        
        horarios_ocupados = set()
        if data:
            data_limpa = data.strip()
            horario_counts = {}
            for ag in todos_agendamentos:
                if ag.data_hora and data_limpa in ag.data_hora:
                    for h in todos_horarios:
                        if h in ag.data_hora:
                            horario_counts[h] = horario_counts.get(h, 0) + 1
                            # Se for o agendamento do próprio cliente na mesma hora, bloqueia imediatamente
                            if cliente and ag.cliente_id == cliente.id:
                                horarios_ocupados.add(h)

            for h, count in horario_counts.items():
                if count >= medico_count:
                    horarios_ocupados.add(h)
                            
        horarios_livres = [h for h in todos_horarios if h not in horarios_ocupados]
        
        return {
            "especialidade": especialidade,
            "data_consultada": data or "próximos dias úteis",
            "medicos_disponiveis": medico_nomes,
            "horarios_livres": horarios_livres,
            "horarios_ocupados": sorted(list(horarios_ocupados)),
            "possui_medicos": True,
            "mensagem": f"Encontrados {len(medicos)} médico(s). Horários livres: {', '.join(horarios_livres)}."
        }
    except Exception as e:
        print(f"Erro ao consultar horarios: {e}")
        return {
            "especialidade": especialidade,
            "data_consultada": data or "próximos dias úteis",
            "medicos_disponiveis": [],
            "horarios_livres": [],
            "horarios_ocupados": [],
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
                    "confirmado": a.confirmado,
                    "status": "Confirmado" if a.confirmado else "Pendente",
                    "status_formatado": "✓ Confirmado" if a.confirmado else "⏳ Pendente de Confirmação"
                }
                for a in agendamentos
            ]
        }
    except Exception as e:
        return {"erro": f"Erro de banco: {str(e)}"}
    finally:
        db.close()

@mcp.tool()
def cadastrar_cliente(nome: str, email: str, documento: str) -> Dict[str, Any]:
    """Cadastra um novo cliente na clínica médica com nome, email e CPF (apenas números)."""
    documento_limpo = "".join(filter(str.isdigit, documento))
    
    if len(documento_limpo) != 11:
        return {"sucesso": False, "erro": "CPF deve conter exatamente 11 dígitos numéricos."}
    
    if not nome or len(nome.strip()) < 3:
        return {"sucesso": False, "erro": "Nome deve ter pelo menos 3 caracteres."}
    
    if not email or "@" not in email:
        return {"sucesso": False, "erro": "Email fornecido parece ser inválido."}
    
    db = SessionLocal()
    try:
        existente = db.query(Cliente).filter(Cliente.documento == documento_limpo).first()
        if existente:
            return {
                "sucesso": False,
                "erro": "Já existe um cliente cadastrado com este CPF.",
                "cliente": {"id": existente.id, "nome": existente.nome, "email": existente.email}
            }
        
        novo_cliente = Cliente(
            nome=nome.strip(),
            email=email.strip().lower(),
            ativo=True,
            documento=documento_limpo
        )
        db.add(novo_cliente)
        db.commit()
        db.refresh(novo_cliente)
        
        return {
            "sucesso": True,
            "mensagem": f"Cliente {nome} cadastrado com sucesso!",
            "cliente": {
                "id": novo_cliente.id,
                "nome": novo_cliente.nome,
                "email": novo_cliente.email,
                "documento": documento_limpo
            }
        }
    except Exception as e:
        db.rollback()
        return {"sucesso": False, "erro": f"Erro ao salvar no banco: {str(e)}"}
    finally:
        db.close()

if __name__ == "__main__":
    mcp.run()


