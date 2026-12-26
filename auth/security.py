import os
import time
import sqlite3
import jwt
import bcrypt
import secrets
from typing import Optional
from db.database import get_db

from config import Config
import logging

logger = logging.getLogger(__name__)

JWT_SECRET = os.getenv("JWT_SECRET", Config.SECRET_KEY)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False

def create_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "exp": time.time() + Config.JWT_EXPIRE_H * 3600,
        "iat": time.time(),
    }
    return jwt.encode(payload, Config.JWT_SECRET, algorithm=Config.JWT_ALGORITHM)

def decode_token(token: str) -> Optional[str]:
    try:
        logger.info(f"[JWT DEBUG] Token: {repr(token)}")
        logger.info(f"[JWT DEBUG] Segmentos: {len(token.split('.'))}")

        payload = jwt.decode(token, Config.JWT_SECRET, algorithms=[Config.JWT_ALGORITHM])

        logger.info(f"[JWT DEBUG] Payload: {payload}")
        logger.info(f"[JWT] Token válido - sub={payload.get('sub')}")
        return payload.get("sub")

    except jwt.ExpiredSignatureError:
        logger.error("[JWT] Token expirado")
        return None

    except jwt.InvalidTokenError as e:
        logger.error(f"[JWT] Token inválido: {e}")
        return None

def get_user_by_email(email: str) -> Optional[sqlite3.Row]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        return row

def get_user_by_id(user_id: str) -> Optional[sqlite3.Row]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return row

def deactivate_user(user_id: str) -> None:
    with get_db() as conn:
        conn.execute(
            """
            UPDATE users
            SET status = 'deactivated', deactivated_at = ?
            WHERE id = ?
            """,
            (time.time(), user_id),
        )

def reactivate_user(user_id: str) -> None:  
    with get_db() as conn:
        conn.execute(
            """
            UPDATE users
            SET status = 'active', deactivated_at = NULL
            WHERE id = ?
            """,
            (user_id,),
        )