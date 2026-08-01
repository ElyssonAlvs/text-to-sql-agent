import os
from sqlalchemy.orm import Session
from app.db.database import SessionLocal, engine, Base
from app.db.models import Cliente

def seed_database():
    print("Iniciando a criação de tabelas...")
    Base.metadata.create_all(bind=engine)
    
    db: Session = SessionLocal()
    try:
        # Verifica se o cliente de teste já existe
        test_doc = "12345678901"
        cliente_existente = db.query(Cliente).filter(Cliente.documento == test_doc).first()
        
        if not cliente_existente:
            print("Inserindo cliente de teste no banco de dados...")
            novo_cliente = Cliente(
                nome="João da Silva",
                email="joao.silva@email.com",
                ativo=True,
                documento=test_doc
            )
            db.add(novo_cliente)
            db.commit()
            print("Cliente 'João da Silva' (CPF: 12345678901) criado com sucesso!")
        else:
            print(f"Cliente de teste com documento {test_doc} já existe no banco.")
            
    except Exception as e:
        print(f"Erro ao popular o banco de dados: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
