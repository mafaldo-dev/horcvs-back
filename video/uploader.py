import logging
from pathlib import Path

from fastapi import UploadFile

from config import Config

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024  # 1MB por leitura


async def save_uploaded_file(file: UploadFile, job_id: str, max_size_bytes: int) -> Path:
    """
    Salva o vídeo enviado em streaming (sem carregar o arquivo inteiro
    em memória). Aborta e apaga o arquivo parcial se ultrapassar o
    tamanho máximo permitido pro plano do usuário.
    """
    job_dir = Config.OUTPUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(file.filename or "").suffix or ".mp4"
    dest_path = job_dir / f"source{ext}"

    total_written = 0

    try:
        with open(dest_path, "wb") as buffer:
            while chunk := await file.read(CHUNK_SIZE):
                total_written += len(chunk)

                if total_written > max_size_bytes:
                    raise ValueError(
                        f"Arquivo excede o limite de {max_size_bytes // (1024 * 1024)}MB."
                    )

                buffer.write(chunk)

    except Exception:
        dest_path.unlink(missing_ok=True)
        raise

    finally:
        await file.close()

    logger.info(f"[upload] Arquivo salvo: job={job_id} path={dest_path} size={total_written} bytes")

    return dest_path