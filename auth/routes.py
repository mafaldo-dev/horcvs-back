import time
import calendar
from datetime import datetime, timedelta, timezone
import uuid
import shutil
import logging

from fastapi import APIRouter, HTTPException, Depends, UploadFile, Form, File

from config import Config, VERIFICATION_CODE_TTL_MIN, MAX_RESET_CODE_ATTEMPTS, REACTIVATION_WINDOW_SECONDS

from auth.models import (
    RegisterRequest,
    LoginRequest,
    VerifyEmailRequest,
    ResendCodeRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    UpdatePreferencesRequest,
    DeleteAccountRequest,
    UpdateUsernameRequest,
    VerifyResetCodeRequest
)

from auth.security import (
    hash_password,
    verify_password,
    create_token,
    get_user_by_email,
    deactivate_user,
    reactivate_user
)

from auth.email_service import (
    send_verification_email,
    send_reset_password_email,
    generate_verification_code,
)
from billing.credits import _add_one_month
from auth.dependencies import get_current_user_required,  save_user_photo
from db.database import get_db
from jobs.store import JOBS

router = APIRouter(prefix="/api/auth", tags=["auth"])
logger = logging.getLogger(__name__)

def get_next_credit_reset(created_at: float) -> float:
    dt = datetime.fromtimestamp(created_at)

    month = dt.month + 1
    year = dt.year

    if month > 12:
        month = 1
        year += 1

    day = min(
        dt.day,
        calendar.monthrange(year, month)[1]
    )

    next_reset = dt.replace(
        year=year,
        month=month,
        day=day
    )

    return next_reset.timestamp()

## REGISTRO
@router.post("/register")
async def api_register(req: RegisterRequest):
    username = req.username.strip()
    email = req.email.strip().lower()
    terms_accepted = req.terms_accepted  # Recebe do frontend

    # Validação do username
    if not username:
        raise HTTPException(400, "Username é obrigatório.")

    # Validação do email e senha
    if "@" not in email or len(req.password) < 6:
        raise HTTPException(
            400,
            "E-mail inválido ou senha muito curta (mín. 6 caracteres)."
        )

    # VALIDAÇÃO DOS TERMOS - OBRIGATÓRIO
    if not terms_accepted:
        raise HTTPException(
            400,
            "Você precisa aceitar os Termos e Condições para se registrar."
        )

    # Verifica se email já existe
    if get_user_by_email(email):
        raise HTTPException(400, "Já existe uma conta com esse e-mail.")

    # Gera IDs e códigos
    user_id = str(uuid.uuid4())
    code = generate_verification_code()
    expires = time.time() + VERIFICATION_CODE_TTL_MIN * 60
    created_at = time.time()
    terms_version = "1.0"  # Versão atual dos termos
    terms_accepted_at = time.time()  # Momento que aceitou

    # Calcula próximo reset de créditos
    next_reset = _add_one_month(
        datetime.fromtimestamp(created_at)
    ).timestamp()

    with get_db() as conn:
        conn.execute(
            "INSERT INTO users "
            "(id, username, email, password_hash, created_at, email_verified, "
            "verification_code, verification_expires, plan, monthly_credits, "
            "purchased_credits, credits_balance, credits_reset_at, credits_locked, "
            "terms_accepted, terms_accepted_at, terms_version) "
            "VALUES (?, ?, ?, ?, ?, 0, ?, ?, 'free', 100, 0, 100, ?, 0, ?, ?, ?)",
            (
                user_id,
                username,
                email,
                hash_password(req.password),
                created_at,
                code,
                expires,
                next_reset,
                1 if terms_accepted else 0,  # terms_accepted (INTEGER: 0 ou 1)
                terms_accepted_at,            # terms_accepted_at (timestamp)
                terms_version,                # terms_version (TEXT)
            )
        )

    # Envia email de verificação
    send_verification_email(email, code)

    logger.info(
        f"[auth] Novo cadastro pendente de verificação: {email} | "
        f"Terms accepted: {terms_accepted} | Version: {terms_version}"
    )

    return {
        "requires_verification": True,
        "email": email,
        "username": username,
        "terms_accepted": True,
        "terms_accepted_at": terms_accepted_at,
        "terms_version": terms_version,
    }

## ENVIO DE CODIGO DE CONFIRMAÇAO PRO EMAIL DO USUARIO
@router.post("/verify-email")
async def api_verify_email(req: VerifyEmailRequest):
    email = req.email.strip().lower()
    user = get_user_by_email(email)
    if not user:
        raise HTTPException(404, "Conta não encontrada.")

    if user["email_verified"]:
        return {
            "token": create_token(user["id"]),
            "username": user["username"],
            "email": email,
        }

    if not user["verification_code"] or user["verification_code"] != req.code.strip():
        raise HTTPException(400, "Código incorreto.")

    if time.time() > (user["verification_expires"] or 0):
        raise HTTPException(400, "Código expirado. Solicite um novo.")

    with get_db() as conn:
        conn.execute(
            "UPDATE users SET email_verified = 1, verification_code = NULL, "
            "verification_expires = NULL WHERE id = ?",
            (user["id"],)
        )

    logger.info(f"[auth] E-mail confirmado: {email}")
    return {"token": create_token(user["id"]), "username": user["username"],  "email": email}

## REENVIO DE CODIGO CASO NAO CHEGUE NO PRIMEIRO
@router.post("/resend-code")
async def api_resend_code(req: ResendCodeRequest):
    email = req.email.strip().lower()
    user = get_user_by_email(email)
    if not user:
        raise HTTPException(404, "Conta não encontrada.")
    if user["email_verified"]:
        raise HTTPException(400, "E-mail já confirmado.")

    code    = generate_verification_code()
    expires = time.time() + VERIFICATION_CODE_TTL_MIN * 60
    with get_db() as conn:
        conn.execute(
            "UPDATE users SET verification_code = ?, verification_expires = ? WHERE id = ?",
            (code, expires, user["id"])
        )
    send_verification_email(email, code)
    return {"sent": True}

# LOGIN
@router.post("/login")
async def api_login(req: LoginRequest):
    email = req.email.strip().lower()
    user = get_user_by_email(email)

    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(401, "E-mail ou senha incorretos.")

    if not user["email_verified"]:
        raise HTTPException(
            403,
            "E-mail ainda não confirmado. Verifique sua caixa de entrada."
        )

    reactivated = False

    if user["status"] == "deactivated":
        window_expired = (
            time.time() - user["deactivated_at"] > REACTIVATION_WINDOW_SECONDS
        )

        if window_expired:
            raise HTTPException(401, "E-mail ou senha incorretos.")

        reactivate_user(user["id"])
        reactivated = True

    token = create_token(user["id"])

    return {
        "token": token,
        "username": user["username"],
        "photo": user["photo"],
        "reactivated": reactivated,
    }

## ALTERAÇÃO DE SENHA LOGADO
@router.post("/change-password")
async def api_change_password(req: ChangePasswordRequest, user=Depends(get_current_user_required)):
    if not verify_password(req.current_password, user["password_hash"]):
        raise HTTPException(400, "Senha atual incorreta.")
    if len(req.new_password) < 6:
        raise HTTPException(400, "A nova senha precisa ter no mínimo 6 caracteres.")

    with get_db() as conn:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                     (hash_password(req.new_password), user["id"]))
    logger.info(f"[auth] Senha alterada: {user['email']}")
    return {"success": True}

## SOLICITAÇÃO DE ESQUECI MINHA SENHA
@router.post("/forgot-password")
async def api_forgot_password(req: ForgotPasswordRequest):
    email = req.email.strip().lower()
    user = get_user_by_email(email)
    # Sempre responde sucesso, exista ou não a conta — evita vazar quais e-mails têm cadastro
    if user:
        code = generate_verification_code()
        expires = time.time() + VERIFICATION_CODE_TTL_MIN * 60
        with get_db() as conn:
            conn.execute(
                "UPDATE users SET reset_code = ?, reset_code_expires = ?, "
                "reset_code_attempts = 0 WHERE id = ?",
                (code, expires, user["id"])
            )
        send_reset_password_email(email, code)
    return {"sent": True}

## CODIGO ENVIADO PARA CONFIRMAÇÃO DE EMAIL
@router.post("/verify-reset-code")
async def api_verify_reset_code(req: VerifyResetCodeRequest):
    email = req.email.strip().lower()
    code = req.code.strip()
    user = get_user_by_email(email)

    # Mesma resposta genérica do forgot-password: nunca revela se a conta existe
    if not user or not user["reset_code"]:
        raise HTTPException(400, "Código incorreto.")

    if time.time() > (user["reset_code_expires"] or 0):
        raise HTTPException(400, "Código expirado. Solicite um novo.")

    attempts = user["reset_code_attempts"] or 0
    if attempts >= MAX_RESET_CODE_ATTEMPTS:
        # Invalida o código de vez, mesmo que o TTL ainda não tenha vencido
        with get_db() as conn:
            conn.execute(
                "UPDATE users SET reset_code = NULL, reset_code_expires = NULL, "
                "reset_code_attempts = 0 WHERE id = ?",
                (user["id"],)
            )
        raise HTTPException(400, "Muitas tentativas incorretas. Solicite um novo código.")

    if user["reset_code"] != code:
        with get_db() as conn:
            conn.execute(
                "UPDATE users SET reset_code_attempts = reset_code_attempts + 1 WHERE id = ?",
                (user["id"],)
            )
        logger.warning(f"[auth] Tentativa de código incorreto para redefinição: {email}")
        raise HTTPException(400, "Código incorreto.")

    return {"valid": True}

## REDEFINIÇÃO DE SENHA
@router.post("/reset-password")
async def api_reset_password(req: ResetPasswordRequest):
    email = req.email.strip().lower()
    code = req.code.strip()
    user = get_user_by_email(email)

    if not user or not user["reset_code"]:
        raise HTTPException(400, "Código incorreto.")

    if time.time() > (user["reset_code_expires"] or 0):
        raise HTTPException(400, "Código expirado. Solicite um novo.")

    attempts = user["reset_code_attempts"] or 0
    if attempts >= MAX_RESET_CODE_ATTEMPTS:
        with get_db() as conn:
            conn.execute(
                "UPDATE users SET reset_code = NULL, reset_code_expires = NULL, "
                "reset_code_attempts = 0 WHERE id = ?",
                (user["id"],)
            )
        raise HTTPException(400, "Muitas tentativas incorretas. Solicite um novo código.")

    if user["reset_code"] != code:
        with get_db() as conn:
            conn.execute(
                "UPDATE users SET reset_code_attempts = reset_code_attempts + 1 WHERE id = ?",
                (user["id"],)
            )
        raise HTTPException(400, "Código incorreto.")

    if len(req.new_password) < 6:
        raise HTTPException(400, "A nova senha precisa ter no mínimo 6 caracteres.")

    with get_db() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, reset_code = NULL, "
            "reset_code_expires = NULL, reset_code_attempts = 0 WHERE id = ?",
            (hash_password(req.new_password), user["id"])
        )
    logger.info(f"[auth] Senha redefinida via código: {email}")
    return {"success": True}

## INFORMAÇÕES DO USUARIO
@router.get("/me")
async def api_me(user=Depends(get_current_user_required)):
    return {
        "id": user["id"],
        "username": user["username"],
        "email": user["email"],
        "photo": user["photo"],
        "plan": user["plan"],
        "credits_balance": user["credits_balance"],
        "credits_locked": bool(user["credits_locked"]),
        "credits_reset_at": user["credits_reset_at"],
        "created_at": user["created_at"],
        "watermark_removed": bool(user["watermark_removed"]),
        "notifications_enabled": bool(user["notifications_enabled"]),
        "theme": user["theme"],
    }

## SAVE USUARIOS PREFERENCIAS
@router.patch("/preferences")
async def api_update_preferences(req: UpdatePreferencesRequest, user=Depends(get_current_user_required)):
    updates, params = [], []
    if req.notifications_enabled is not None:
        updates.append("notifications_enabled = ?")
        params.append(1 if req.notifications_enabled else 0)
    if req.theme is not None:
        if req.theme not in ("dark", "light"):
            raise HTTPException(400, "Tema inválido.")
        updates.append("theme = ?")
        params.append(req.theme)

    if updates:
        params.append(user["id"])
        with get_db() as conn:
            conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)

    return {"success": True}

## DESATIVAR CONTA (exclusão = soft delete por 30 dias)
@router.delete("/account")
async def api_delete_account(req: DeleteAccountRequest, user=Depends(get_current_user_required)):
    if not verify_password(req.password, user["password_hash"]):
        raise HTTPException(400, "Senha incorreta.")

    deactivate_user(user["id"])

    logger.info(f"[auth] Conta desativada pelo próprio usuário: {user['email']}")
    return {"deactivated": True}

## UPDATE DE USERNAME
@router.patch("/account/username")
async def api_update_username(req: UpdateUsernameRequest, user=Depends(get_current_user_required)):

    if not verify_password(req.password, user["password_hash"]):
        raise HTTPException(
            status_code=400,
            detail="Senha incorreta."
        )

    username = req.username.strip()

    if not username:
        raise HTTPException(
            status_code=400,
            detail="Username não pode ficar vazio."
        )

    with get_db() as conn:
        # Verifica se o username já está sendo usado
        existing = conn.execute(
            """
            SELECT id
            FROM users
            WHERE username = ? AND id != ?
            """,
            (username, user["id"])
        ).fetchone()

        if existing:
            raise HTTPException(
                status_code=409,
                detail="Este username já está em uso."
            )

        conn.execute(
            """
            UPDATE users
            SET username = ?
            WHERE id = ?
            """,
            (username, user["id"])
        )

    logger.info(
        f"[auth] Username atualizado com sucesso: {user['email']}"
    )

    return {
        "success": True,
        "message": "Username atualizado com sucesso.",
        "username": username
    }

## UPDATE PROFILE ADICIONAR FOTO NO PERFIL
@router.patch("/account/photo")
async def api_update_photo(password: str = Form(...),photo: UploadFile = File(...),user=Depends(get_current_user_required)):
    if not verify_password(password, user["password_hash"]):
        raise HTTPException(
            status_code=400,
            detail="Senha incorreta."
        )

    photo_url = await save_user_photo(photo, user["id"])

    with get_db() as conn:
        conn.execute(
            """
            UPDATE users
            SET photo = ?
            WHERE id = ?
            """,
            (photo_url, user["id"])
        )

    logger.info(
        f"[auth] Foto atualizada com sucesso: {user['email']}"
    )

    return {
        "success": True,
        "message": "Foto atualizada com sucesso.",
        "photo": photo_url
    }



