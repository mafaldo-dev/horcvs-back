# scripts/purge_deactivated_accounts.py
import time
import shutil
import asyncio
from datetime import datetime, timedelta, timezone
from config import REACTIVATION_WINDOW_SECONDS

from db.database import get_connection 

def purge_deactivated_accounts():
    cutoff = time.time() - REACTIVATION_WINDOW_SECONDS

    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id FROM users
            WHERE status = 'deactivated' AND deactivated_at < ?
            """,
            (cutoff,),
        ).fetchall()

        user_ids = [row["id"] for row in rows]

        if not user_ids:
            print("Nenhuma conta pra apagar hoje.")
            return

        for user_id in user_ids:
            job_rows = conn.execute(
                "SELECT id FROM jobs WHERE user_id = ?", (user_id,)
            ).fetchall()

            for row in job_rows:
                shutil.rmtree(Config.OUTPUT_DIR / row["id"], ignore_errors=True)
                # JOBS.pop(row["id"], None)  # só se esse script rodar no mesmo processo do servidor

            conn.execute("DELETE FROM jobs WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

        print(f"{len(user_ids)} conta(s) apagada(s) permanentemente.")


if __name__ == "__main__":
    purge_deactivated_accounts()