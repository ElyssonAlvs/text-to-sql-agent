from sqlalchemy.orm import Session
from app.db.database import SessionLocal, engine, Base
from app.db.models import Cliente, Agendamento, Medico, PrecoConsulta

def seed_database():
    print("Iniciando a criação de tabelas...")
    Base.metadata.create_all(bind=engine)
    
    db: Session = SessionLocal()
    try:
        # 1. Cliente de teste
        test_doc = "12345678901"
        cliente_existente = db.query(Cliente).filter(Cliente.documento == test_doc).first()
        if not cliente_existente:
            print("Inserindo cliente de teste no banco...")
            novo_cliente = Cliente(
                nome="João da Silva",
                email="joao.silva@email.com",
                ativo=True,
                documento=test_doc
            )
            db.add(novo_cliente)
            print("Cliente 'João da Silva' (CPF: 12345678901) criado com sucesso!")
        else:
            print(f"Cliente de teste com documento {test_doc} já existe no banco.")

        # 2. Médicos fictícios
        if db.query(Medico).count() == 0:
            print("Inserindo corpo médico de teste...")
            medicos = [
                Medico(nome="Dr. Roberto Carlos", especialidade="Cardiologia", crm="CRM-SP 12345", ativo=True),
                Medico(nome="Dra. Ana Paula", especialidade="Cardiologia", crm="CRM-SP 67890", ativo=True),
                Medico(nome="Dra. Mariana Souza", especialidade="Dermatologia", crm="CRM-SP 11223", ativo=True),
                Medico(nome="Dr. Carlos Eduardo", especialidade="Pediatria", crm="CRM-SP 44556", ativo=True),
                Medico(nome="Dr. Fernando Mendes", especialidade="Ortopedia", crm="CRM-SP 77889", ativo=True),
            ]
            db.add_all(medicos)
            print("Corpo médico inserido com sucesso!")

        # 3. Tabela de preços de consultas
        if db.query(PrecoConsulta).count() == 0:
            print("Inserindo tabela de preços...")
            precos = [
                PrecoConsulta(especialidade="Cardiologia", valor=350.00, duracao_minutos=45),
                PrecoConsulta(especialidade="Dermatologia", valor=280.00, duracao_minutos=30),
                PrecoConsulta(especialidade="Pediatria", valor=250.00, duracao_minutos=40),
                PrecoConsulta(especialidade="Ortopedia", valor=300.00, duracao_minutos=30),
            ]
            db.add_all(precos)
            print("Tabela de preços inserida com sucesso!")

        db.commit()
    except Exception as e:
        print(f"Erro ao popular o banco de dados: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
