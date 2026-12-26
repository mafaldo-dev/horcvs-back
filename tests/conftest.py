"""Configuração de testes para o ShortsAI — com gerenciamento de banco de dados."""
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

from main import app


# Remove banco de dados existente antes dos testes para garantir estado limpo
DB_PATH = os.path.join(os.path.dirname(__file__), "..", "shortsai.db")
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)


client = TestClient(app)


@pytest.fixture(autouse=True, scope="function")
def clean_db():
    """Limpa as tabelas de usuários e jobs entre testes."""
    from db.database import get_db, init_db

    # Reinicializa o banco (cria tabelas se não existirem)
    init_db()

    # Remove todos os usuários para isolamento
    with get_db() as conn:
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM jobs")
        conn.commit()

    yield

    # Limpeza pós-teste
    with get_db() as conn:
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM jobs")
        conn.commit()


def _set_email_verified(email: str):
    """Marca e-mail como verificado no banco de dados."""
    from db.database import get_db
    with get_db() as conn:
        conn.execute(
            "UPDATE users SET email_verified = 1, verification_code = NULL, verification_expires = NULL WHERE email = ?",
            (email,),
        )


@pytest.fixture(scope="session")
def test_client():
    return client