import os
import uuid
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any

import jwt
from fastapi import Request, HTTPException

# Configurações JWT
JWT_SECRET = os.getenv("JWT_SECRET", "")
if not JWT_SECRET:
    JWT_SECRET = secrets.token_urlsafe(32)
    print("⚠️ JWT_SECRET não definido no .env. Usando chave temporária gerada automaticamente.")

JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_MINUTES = int(os.getenv("JWT_EXPIRATION_MINUTES", "30"))


def create_session_token(thread_id: Optional[str] = None) -> Dict[str, Any]:
    """Gera um JWT de sessão contendo o thread_id e tempo de expiração."""
    if not thread_id:
        thread_id = str(uuid.uuid4())
    
    payload = {
        "thread_id": thread_id,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRATION_MINUTES),
    }
    
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return {
        "token": token,
        "thread_id": thread_id,
        "expires_in": JWT_EXPIRATION_MINUTES * 60
    }


def validate_token(request: Request) -> Dict[str, Any]:
    """Valida o token JWT do cabeçalho Authorization e retorna o payload decodificado."""
    auth_header = request.headers.get("Authorization")
    
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Token de sessão não fornecido. Obtenha um em GET /api/v1/session."
        )
    
    token = auth_header.split(" ", 1)[1]
    
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=401,
            detail="Sessão expirada. Solicite um novo token em GET /api/v1/session."
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Token de sessão inválido."
        )
