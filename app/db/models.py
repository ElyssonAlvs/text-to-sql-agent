from sqlalchemy import Column, Integer, String, Boolean, Float, ForeignKey
from sqlalchemy.orm import relationship
from .database import Base

class Cliente(Base):
    __tablename__ = "clientes"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, index=True)
    email = Column(String, unique=True, index=True)
    ativo = Column(Boolean, default=True)
    documento = Column(String, unique=True, index=True) # CPF ou CNPJ

class Agendamento(Base):
    __tablename__ = "agendamentos"

    id = Column(Integer, primary_key=True, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id"))
    especialidade = Column(String)
    data_hora = Column(String)
    confirmado = Column(Boolean, default=False)

    cliente = relationship("Cliente")

class Medico(Base):
    __tablename__ = "medicos"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, index=True)
    especialidade = Column(String, index=True)
    crm = Column(String, unique=True)
    ativo = Column(Boolean, default=True)

class PrecoConsulta(Base):
    __tablename__ = "precos_consulta"

    id = Column(Integer, primary_key=True, index=True)
    especialidade = Column(String, unique=True, index=True)
    valor = Column(Float)
    duracao_minutos = Column(Integer, default=30)
