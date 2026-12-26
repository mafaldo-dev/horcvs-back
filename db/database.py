import sqlite3
from contextlib import contextmanager

from config import DB_PATH


@contextmanager
def get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_db() as conn:

        # ============================================================
        # USERS
        # ============================================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at REAL NOT NULL,
                email_verified INTEGER NOT NULL DEFAULT 0,
                verification_code TEXT,
                verification_expires REAL
            )
        """)

        existing_cols = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(users)"
            )
        }

        if "email_verified" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0
            """)

        if "username" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN username TEXT
            """)

        if "verification_code" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN verification_code TEXT
            """)

        if "verification_expires" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN verification_expires REAL
            """)

        if "plan" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN plan TEXT NOT NULL DEFAULT 'free'
            """)

        if "credits_balance" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN credits_balance INTEGER NOT NULL DEFAULT 100
            """)

        if "credits_reset_at" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN credits_reset_at REAL
            """)

        if "credits_locked" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN credits_locked INTEGER NOT NULL DEFAULT 0
            """)

        if "watermark_removed" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN watermark_removed INTEGER NOT NULL DEFAULT 0
            """)

        if "reset_code" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN reset_code TEXT
            """)

        if "reset_code_expires" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN reset_code_expires REAL
            """)

        if "notifications_enabled" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN notifications_enabled
                INTEGER NOT NULL DEFAULT 1
            """)
        
        if "photo" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN photo TEXT NULL 
            """)

        if "theme" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN theme TEXT NOT NULL DEFAULT 'dark'
            """)

        if "monthly_credits" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN monthly_credits
                INTEGER NOT NULL DEFAULT 100
            """)

            conn.execute("""
                UPDATE users
                SET monthly_credits = COALESCE(credits_balance, 100)
                WHERE monthly_credits = 100
            """)

        if "purchased_credits" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN purchased_credits
                INTEGER NOT NULL DEFAULT 0
            """)
        if "status" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN status TEXT NOT NULL DEFAULT 'active'
            """)

        if "deactivated_at" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN deactivated_at REAL
            """)

        # ============================================================
        # TERMOS E CONDIÇÕES
        # ============================================================

        if "terms_accepted" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN terms_accepted
                INTEGER NOT NULL DEFAULT 1
            """)

        if "terms_accepted_at" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN terms_accepted_at REAL
            """)

        if "terms_version" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN terms_version TEXT DEFAULT '1.0'
            """)

        if "terms" not in existing_cols:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN terms TEXT
            """)

            conn.execute("""
                UPDATE users
                SET
                    terms_accepted = 1,
                    terms_accepted_at = COALESCE(
                        terms_accepted_at,
                        created_at,
                        strftime('%s', 'now')
                    )
                WHERE terms = 'accepted'
                   OR terms = 'true'
                   OR terms = '1'
            """)

        # ============================================================
        # JOBS
        # ============================================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id                  TEXT PRIMARY KEY,
                user_id             TEXT,
                youtube_url         TEXT,

                status              TEXT,
                progress            INTEGER,
                message             TEXT,

                video_title         TEXT,
                video_description   TEXT,
                video_duration      REAL,
                thumbnail            TEXT,

                video_path          TEXT,
                video_quality       INTEGER DEFAULT 720,
                video_format        TEXT DEFAULT 'mp4',
                video_downloaded    INTEGER NOT NULL DEFAULT 0,

                processing_mode     TEXT DEFAULT 'ai',
                output_format       TEXT DEFAULT '9:16',
                duration_min        INTEGER DEFAULT 20,
                duration_max        INTEGER DEFAULT 40,

                shorts_json         TEXT,

                created_at          REAL NOT NULL,
                expires_at          REAL NOT NULL,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
            )
        """)

        # ============================================================
        # MIGRAÇÃO DA TABELA JOBS
        # ============================================================

        existing_job_cols = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(jobs)"
            )
        }

        # ------------------------------------------------------------
        # Informações do vídeo
        # ------------------------------------------------------------

        if "video_description" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN video_description TEXT
            """)

        if "video_path" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN video_path TEXT
            """)
        if "status" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN status TEXT
            """)

        if "video_quality" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN video_quality INTEGER DEFAULT 720
            """)

        if "video_format" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN video_format TEXT DEFAULT 'mp4'
            """)

        if "video_downloaded" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN video_downloaded
                INTEGER NOT NULL DEFAULT 0
            """)

        # ------------------------------------------------------------
        # Configuração de processamento
        # ------------------------------------------------------------

        if "processing_mode" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN processing_mode TEXT DEFAULT 'ai'
            """)

        if "output_format" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN output_format TEXT DEFAULT '9:16'
            """)

        if "duration_min" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN duration_min INTEGER DEFAULT 20
            """)

        if "duration_max" not in existing_job_cols:
            conn.execute("""
                ALTER TABLE jobs
                ADD COLUMN duration_max INTEGER DEFAULT 40
            """)

        # ============================================================
        # ÍNDICES
        # ============================================================

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_jobs_user
            ON jobs(user_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_jobs_expires
            ON jobs(expires_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_status
            ON users(status, deactivated_at)
        """)


# ============================================================
# INICIALIZAÇÃO
# ============================================================

init_db()