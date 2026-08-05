import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5435/triage_db")

def create_db_engine():
    """Tenta conectar ao PostgreSQL. Se o container estiver desligado, faz fallback automático para SQLite."""
    if DATABASE_URL.startswith("sqlite"):
        return create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
    
    try:
        # Tenta uma rápida conexão de teste no Postgres
        test_engine = create_engine(DATABASE_URL, connect_args={"connect_timeout": 2})
        with test_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return test_engine
    except Exception as e:
        print(f"⚠️ Aviso: Não foi possível conectar ao Postgres ({e}). Usando banco de dados SQLite local de fallback (triage.db).")
        sqlite_url = "sqlite:///./triage.db"
        return create_engine(sqlite_url, connect_args={"check_same_thread": False})

engine = create_db_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

