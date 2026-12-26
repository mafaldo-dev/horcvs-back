# jobs/store.py

import json
from typing import Optional, Dict, Any

from db.database import get_db


# ============================================================
# MEMÓRIA
# ============================================================

JOBS: Dict[str, Dict[str, Any]] = {}


# ============================================================
# SALVAR JOB
# ============================================================

def save_job_to_db(job: dict):
    """
    Persiste um job completo no SQLite.

    Visitantes sem user_id não são persistidos.
    """

    if not job.get("user_id"):
        return

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                id,
                user_id,
                youtube_url,

                status,
                progress,
                message,

                video_title,
                video_description,
                video_duration,
                thumbnail,

                video_path,
                video_quality,
                video_format,
                video_downloaded,

                processing_mode,
                output_format,
                duration_min,
                duration_max,

                shorts_json,

                created_at,
                expires_at
            )

            VALUES (
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?,
                ?, ?
            )

            ON CONFLICT(id) DO UPDATE SET

                status = excluded.status,
                progress = excluded.progress,
                message = excluded.message,

                video_title = excluded.video_title,
                video_description = excluded.video_description,
                video_duration = excluded.video_duration,
                thumbnail = excluded.thumbnail,

                video_path = excluded.video_path,
                video_quality = excluded.video_quality,
                video_format = excluded.video_format,
                video_downloaded = excluded.video_downloaded,

                processing_mode = excluded.processing_mode,
                output_format = excluded.output_format,
                duration_min = excluded.duration_min,
                duration_max = excluded.duration_max,

                shorts_json = excluded.shorts_json
            """,
            (
                job["id"],
                job["user_id"],
                job.get("url"),

                job.get("status", "queued"),
                job.get("progress", 0),
                job.get("message"),

                job.get("video_title"),
                job.get("video_description"),
                job.get("video_duration", 0),
                job.get("thumbnail"),

                job.get("video_path"),
                job.get("video_quality", 720),
                job.get("video_format", "mp4"),
                1 if job.get("video_downloaded") else 0,

                job.get("processing_mode", "ai"),
                job.get("output_format", "9:16"),
                job.get("duration_min", 20),
                job.get("duration_max", 40),

                json.dumps(
                    job.get("shorts", []),
                    ensure_ascii=False
                ),

                job["created_at"],
                job["expires_at"],
            ),
        )


# ============================================================
# CARREGAR JOB DO BANCO
# ============================================================

def load_job_from_db(
    job_id: str,
    user_id: Optional[str] = None
) -> Optional[dict]:

    with get_db() as conn:

        if user_id is not None:
            row = conn.execute(
                """
                SELECT *
                FROM jobs
                WHERE id = ?
                  AND user_id = ?
                """,
                (job_id, user_id),
            ).fetchone()

        else:
            row = conn.execute(
                """
                SELECT *
                FROM jobs
                WHERE id = ?
                  AND user_id IS NULL
                """,
                (job_id,),
            ).fetchone()

    if not row:
        return None

    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "url": row["youtube_url"],

        "status": row["status"],
        "progress": row["progress"],
        "message": row["message"],

        "video_title": row["video_title"],
        "video_description": row["video_description"],
        "video_duration": row["video_duration"],
        "thumbnail": row["thumbnail"],

        "video_path": row["video_path"],
        "video_quality": row["video_quality"],
        "video_format": row["video_format"],
        "video_downloaded": bool(row["video_downloaded"]),

        "processing_mode": row["processing_mode"],
        "output_format": row["output_format"],
        "duration_min": row["duration_min"],
        "duration_max": row["duration_max"],

        "shorts": json.loads(
            row["shorts_json"] or "[]"
        ),

        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
    }


# ============================================================
# BUSCAR JOB
# ============================================================

def get_job(
    job_id: str,
    user_id: Optional[str] = None
) -> Optional[dict]:
    """
    Busca um job respeitando ownership.

    Usuário autenticado:
        retorna somente jobs pertencentes a ele.

    Visitante/anônimo:
        retorna somente jobs sem user_id.
    """

    job = JOBS.get(job_id)

    if job:

        job_user_id = job.get("user_id")

        if user_id is not None:
            if job_user_id != user_id:
                return None

        else:
            if job_user_id is not None:
                return None

        return job

    return load_job_from_db(
        job_id,
        user_id
    )


def update_job_status_atomic(
    job_id: str,
    user_id: Optional[str],
    expected_statuses: tuple[str, ...],
    new_status: str,
    progress: int = 0,
    message: Optional[str] = None,
) -> bool:
    """
    Atualiza o status de um job de forma atômica.

    Retorna:
        True  -> o job foi atualizado e o processamento pode continuar.
        False -> o job não existe, não pertence ao usuário ou
                 já está em um estado que impede o processamento.
    """

    if not expected_statuses:
        raise ValueError("expected_statuses não pode ser vazio.")

    placeholders = ", ".join(
        "?" for _ in expected_statuses
    )

    with get_db() as conn:

        if user_id is not None:

            cursor = conn.execute(
                f"""
                UPDATE jobs
                SET
                    status = ?,
                    progress = ?,
                    message = ?
                WHERE id = ?
                  AND user_id = ?
                  AND status IN ({placeholders})
                """,
                (
                    new_status,
                    progress,
                    message,
                    job_id,
                    user_id,
                    *expected_statuses,
                ),
            )

        else:

            cursor = conn.execute(
                f"""
                UPDATE jobs
                SET
                    status = ?,
                    progress = ?,
                    message = ?
                WHERE id = ?
                  AND user_id IS NULL
                  AND status IN ({placeholders})
                """,
                (
                    new_status,
                    progress,
                    message,
                    job_id,
                    *expected_statuses,
                ),
            )

        return cursor.rowcount == 1