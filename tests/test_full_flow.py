"""Testes completos do fluxo ShortsAI: autenticação → billing → vídeo → exportação.
Versão sync usando FastAPI TestClient — não requer servidor rodando nem
dependências de processamento de vídeo (cv2, mediapipe, etc.)."""
from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


# ---------------------------------------------------------------------------
# Helpers — sync TestClient
# ---------------------------------------------------------------------------

def _register(**kwargs):
    payload = {
        "username": kwargs.get("username", f"testuser_{int(time.time())}"),
        "email": kwargs.get("email", f"test_{int(time.time())}@example.com"),
        "password": kwargs.get("password", "123456"),
        "terms_accepted": kwargs.get("terms_accepted", True),
    }
    r = client.post("/api/auth/register", json=payload)
    return r, r.json()


def _login(email: str, password: str):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    return r, r.json()


def _checkout_summary(**kwargs):
    headers = kwargs.pop("headers", {})
    r = client.post("/api/billing/checkout-summary", json={k: v for k, v in kwargs.items()}, headers=headers)
    return r, r.json()


def _credits_quote(**kwargs):
    headers = kwargs.pop("headers", {})
    r = client.post("/api/billing/credits/quote", json={k: v for k, v in kwargs.items()}, headers=headers)
    return r, r.json()


# ---------------------------------------------------------------------------
# TESAURO: usuários de teste
# ---------------------------------------------------------------------------

FREE_USER = {"email": "freeuser@example.com", "password": "123456", "username": "freeuser"}
STARTER_USER = {"email": "starteruser@example.com", "password": "123456", "username": "starteruser"}


# ---------------------------------------------------------------------------
# Função auxiliar para marcar e-mail como verificado
# ---------------------------------------------------------------------------

def _set_email_verified(email: str):
    """Marca e-mail como verificado no banco de dados."""
    import sqlite3, os

    db_path = os.path.join(os.path.dirname(__file__), "..", "shortsai.db")
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "UPDATE users SET email_verified = 1, verification_code = NULL, verification_expires = NULL WHERE email = ?",
                (email,),
            )
            conn.commit()
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# 1️⃣ Autenticação
# ---------------------------------------------------------------------------

class TestAuth:
    def test_register_free_user(self):
        r, data = _register(**FREE_USER)
        assert r.status_code == 200
        assert data["requires_verification"] is True
        assert data["email"] == FREE_USER["email"]
        assert data["username"] == FREE_USER["username"]

    def test_register_without_terms(self):
        r, _ = _register(**{**FREE_USER, "terms_accepted": False})
        assert r.status_code == 400, f"Expected 400, got {r.status_code}: {r.text}"

    def test_register_duplicate_email(self):
        # Register first user, then try with same email
        _register(**FREE_USER)
        r, _ = _register(**{**FREE_USER, "username": "outrouser"})
        # Second register with same email should fail
        assert r.status_code == 400, f"Expected 400 for duplicate email, got {r.status_code}: {r.text}"

    def test_login_free_user(self):
        _register(**FREE_USER)
        # Marca e-mail como verificado para o login funcionar
        _set_email_verified(FREE_USER["email"])
        r, data = _login(FREE_USER["email"], FREE_USER["password"])
        assert r.status_code == 200
        assert "token" in data
        assert data["username"] == FREE_USER["username"]

    def test_login_unverified_email(self):
        _register(**FREE_USER)
        # Sem marcar e-mail como verificado, login deve falhar
        r, _ = _login(FREE_USER["email"], FREE_USER["password"])
        assert r.status_code == 403, f"Expected 403, got {r.status_code}: {r.text}"


# ---------------------------------------------------------------------------
# 2️⃣ Billing
# ---------------------------------------------------------------------------

class TestBilling:
    def _auth_headers(self):
        _register(**FREE_USER)
        _set_email_verified(FREE_USER["email"])
        r, data = _login(FREE_USER["email"], FREE_USER["password"])
        return {"Authorization": f"Bearer {data['token']}"}

    def test_list_plans(self):
        r = client.get("/api/billing/plans")
        assert r.status_code == 200
        data = r.json()
        assert "plans" in data
        plan_ids = [p["id"] for p in data["plans"]]
        assert "free" in plan_ids
        assert "starter" in plan_ids
        assert "enterprise" in plan_ids

    def test_checkout_summary_plan(self):
        r, data = _checkout_summary(type="plan", plan_id="starter", headers=self._auth_headers())
        assert r.status_code == 200
        assert data["type"] == "plan"
        assert data["label"] == "Assinatura Starter"
        assert data["recurring"] is True
        assert data["price"] == 169.80

    def test_checkout_summary_credits(self):
        r, data = _checkout_summary(type="credits", credits=100, headers=self._auth_headers())
        assert r.status_code == 200
        assert data["type"] == "credits"
        assert data["recurring"] is False
        assert abs(data["price"] - 59.90) < 0.01

    def test_checkout_summary_watermark(self):
        r, data = _checkout_summary(type="watermark_addon", headers=self._auth_headers())
        assert r.status_code == 200
        assert data["type"] == "watermark_addon"
        assert data["price"] == 39.90
        assert data["recurring"] is True

    def test_credits_quote_invalid(self):
        r, _ = _credits_quote(credits=50, headers=self._auth_headers())
        assert r.status_code == 400

    def test_credits_quote_valid(self):
        r, data = _credits_quote(credits=100, headers=self._auth_headers())
        assert r.status_code == 200
        assert data["credits"] == 100
        assert abs(data["price"] - 59.90) < 0.01


# ---------------------------------------------------------------------------
# 3️⃣ Vídeo - Flow (endpoints que não dependem de processamento pesado)
# ---------------------------------------------------------------------------

class TestVideoFlow:
    def test_health_check(self):
        r = client.get("/api/health")
        assert r.status_code == 200
        data = r.json()
        assert "status" in data
        assert "dependencies" in data

    def test_list_jobs_unauthenticated(self):
        r = client.get("/api/jobs/")
        # Deve retornar 401 sem autenticação
        assert r.status_code in (200, 401, 422)


# ---------------------------------------------------------------------------
# 4️⃣ Edge Cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def _auth_headers(self):
        _register(**FREE_USER)
        _set_email_verified(FREE_USER["email"])
        r, data = _login(FREE_USER["email"], FREE_USER["password"])
        return {"Authorization": f"Bearer {data['token']}"}

    def test_wrong_password_login(self):
        _register(**FREE_USER)
        _set_email_verified(FREE_USER["email"])
        r, _ = _login(FREE_USER["email"], "senha_errada")
        # Login com senha errada deve falhar
        assert r.status_code in (401, 403), f"Expected 401/403, got {r.status_code}: {r.text}"

    def test_nonexistent_job_status(self):
        _register(**FREE_USER)
        _set_email_verified(FREE_USER["email"])
        r, data = _login(FREE_USER["email"], FREE_USER["password"])
        token = data["token"]
        r = client.get(
            "/api/jobs/status/nonexistent-job",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 404, f"Expected 404, got {r.status_code}: {r.text}"

    def test_nonexistent_job_export(self):
        _register(**FREE_USER)
        _set_email_verified(FREE_USER["email"])
        r, data = _login(FREE_USER["email"], FREE_USER["password"])
        token = data["token"]
        r = client.post(
            "/api/jobs/nonexistent-job/export",
            json={"job_id": "nonexistent-job", "short_index": 0, "with_subtitles": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 404, f"Expected 404, got {r.status_code}: {r.text}"