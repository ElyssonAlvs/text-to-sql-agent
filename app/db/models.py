from sqlalchemy import Column, Integer, String, Boolean
from .database import Base

class Cliente(Base):
    __tablename__ = "clientes"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, index=True)
    email = Column(String, unique=True, index=True)
    ativo = Column(Boolean, default=True)
    documento = Column(String, unique=True, index=True) # CPF ou CNPJ
