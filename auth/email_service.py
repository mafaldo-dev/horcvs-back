import logging
import secrets
import smtplib

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from config import (
    SMTP_USER,
    SMTP_PASS,
    SMTP_HOST,
    SMTP_PORT,
    SMTP_FROM,
    VERIFICATION_CODE_TTL_MIN,
)

logger = logging.getLogger(__name__)

def generate_verification_code() -> str:
    return f"{secrets.randbelow(1000000):06d}"

def send_verification_email(to_email: str, code: str) -> bool:
    if not SMTP_USER or not SMTP_PASS:
        logger.warning(f"[email] SMTP não configurado — código de {to_email}: {code}")
        return False
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "Confirme seu e-mail — HORCVS CLIPES"
        msg["From"] = SMTP_FROM
        msg["To"] = to_email

        html = f"""
        <div style="font-family:sans-serif;background:#070A0F;color:#E8F0FE;padding:32px;border-radius:12px">
          <h2 style="color:#00E5FF">HORCVS CLIPES</h2>
          <p>Seu código de confirmação é:</p>
          <div style="font-size:32px;font-weight:800;letter-spacing:6px;margin:16px 0;color:#00E5FF">{code}</div>
          <p style="color:#5A7296;font-size:13px">Esse código expira em {VERIFICATION_CODE_TTL_MIN} minutos. Se você não pediu isso, ignore este e-mail.</p>
        </div>
        """
        msg.attach(MIMEText(html, "html"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(SMTP_FROM, [to_email], msg.as_string())

        logger.info(f"[email] Código enviado para {to_email}")
        return True
    except Exception as exc:
        logger.error(f"[email] Falha ao enviar pra {to_email}: {exc}")
        return False

def send_reset_password_email(to_email: str, code: str) -> bool:
    if not SMTP_USER or not SMTP_PASS:
        logger.warning(f"[email] SMTP não configurado — código de redefinição de {to_email}: {code}")
        return False
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = "Redefinição de senha — HORCVS CLIPES"
        msg["From"] = SMTP_FROM
        msg["To"] = to_email
        html = f"""
        <div style="font-family:sans-serif;background:#0A0A0C;color:#F2F6F8;padding:32px;border-radius:12px">
          <h2 style="color:#F2F6F8">HORCVS CLIPES</h2>
          <p>Recebemos um pedido para redefinir sua senha. Use o código abaixo:</p>
          <div style="font-size:32px;font-weight:800;letter-spacing:6px;margin:16px 0;color:#F2F6F8">{code}</div>
          <p style="color:#9AA5AB;font-size:13px">Esse código expira em {VERIFICATION_CODE_TTL_MIN} minutos. Se você não pediu isso, ignore este e-mail — sua senha continua a mesma.</p>
        </div>
        """
        msg.attach(MIMEText(html, "html"))
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(SMTP_FROM, [to_email], msg.as_string())
        logger.info(f"[email] Código de redefinição enviado para {to_email}")
        return True
    except Exception as exc:
        logger.error(f"[email] Falha ao enviar redefinição pra {to_email}: {exc}")
        return False
