# auth/dependencies.py
import sqlite3
from fastapi import Request, HTTPException, UploadFile
from typing import Optional
from pathlib import Path
import uuid

from auth.security import decode_token, get_user_by_id
from db.database import get_db
import logging
from config import Config, UPLOAD_DIR

logger = logging.getLogger(__name__)

def get_current_user_optional(request: Request) -> Optional[sqlite3.Row]:
    """Retorna o usuário logado se houver token válido no header, senão None
    (usado nas rotas onde login é opcional, ex: /api/process)."""
    auth = request.headers.get("Authorization", "")

    if not auth.startswith("Bearer "):
        return None
    token = auth.removeprefix("Bearer ").strip()

    user_id = decode_token(token)
    if not user_id:
        return None
    return get_user_by_id(user_id)

def get_current_user_required(request: Request) -> sqlite3.Row:
    """Igual ao acima, mas lança 401 se não houver usuário logado
    (usado nas rotas que exigem login, ex: /api/jobs, dashboard)."""
    user = get_current_user_optional(request)
    if not user:
        raise HTTPException(401, "Não autenticado. Faça login para continuar.")
    return user

async def save_user_photo(photo: UploadFile, user_id: int) -> str:
    if not photo.filename:
        raise HTTPException(
            status_code=400,
            detail="Arquivo de imagem inválido.",
        )

    allowed_extensions = {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".gif",
    }

    extension = Path(photo.filename).suffix.lower()

    if extension not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail="Formato de imagem não permitido.",
        )

    filename = f"{user_id}_{uuid.uuid4().hex}{extension}"

    file_path = UPLOAD_DIR / filename

    contents = await photo.read()

    # Limite de 5 MB
    if len(contents) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail="A imagem deve ter no máximo 5 MB.",
        )

    with open(file_path, "wb") as f:
        f.write(contents)

    return f"/uploads/users/photos/{filename}"


