import subprocess
import threading
import time
import shutil
import logging

from fastapi import APIRouter

from config import (
    Config,
    FFMPEG_BINARY,
    FIT_MODE,
    SMART_REFRAME,
    SMART_REFRAME_SEGMENT_SECS,
    SMART_REFRAME_SAMPLE_FPS,
    FACE_DETECTION_AVAILABLE,
    NUMPY_AVAILABLE,
)

from system.process_manager import process_manager


router = APIRouter(tags=["system"])
logger = logging.getLogger(__name__)


def _cleanup_loop():
    while True:
        try:
            cutoff = time.time() - Config.CLEANUP_HOURS * 3600

            for job_dir in Config.OUTPUT_DIR.iterdir():
                if job_dir.is_dir():
                    try:
                        if job_dir.stat().st_mtime < cutoff:
                            shutil.rmtree(job_dir, ignore_errors=True)
                            logger.info(f"[cleanup] Removido: {job_dir.name}")
                    except Exception:
                        pass

        except Exception as exc:
            logger.warning(f"[cleanup] Erro: {exc}")

        time.sleep(3600)


threading.Thread(target=_cleanup_loop, daemon=True).start()


@router.get("/api/health")
async def api_health():
    deps = {}

    for tool in ["ffmpeg", "ffprobe", "yt-dlp"]:
        try:
            r = subprocess.run(
                [tool, "--version"],
                capture_output=True,
                timeout=3
            )
            deps[tool] = r.returncode == 0
        except Exception:
            deps[tool] = False

    try:
        import faster_whisper
        deps["faster-whisper"] = True
    except ImportError:
        deps["faster-whisper"] = False

    deps["opencv-mediapipe"] = FACE_DETECTION_AVAILABLE
    deps["numpy"] = NUMPY_AVAILABLE

    cookies_ok = Config.COOKIES_FILE.exists()

    return {
        "status": "ok",
        "ffmpeg_path": FFMPEG_BINARY,
        "dependencies": deps,
        "system": process_manager.status(),
        "fit_mode": FIT_MODE,
        "smart_crop": {
            "enabled": SMART_REFRAME,
            "active": (
                SMART_REFRAME
                and FACE_DETECTION_AVAILABLE
                and NUMPY_AVAILABLE
            ),
            "segment_secs": SMART_REFRAME_SEGMENT_SECS,
            "sample_fps": SMART_REFRAME_SAMPLE_FPS,
            "message": (
                "Crop inteligente ativo (posição de rosto)"
                if (
                    SMART_REFRAME
                    and FACE_DETECTION_AVAILABLE
                    and NUMPY_AVAILABLE
                )
                else
                "Crop inteligente desativado — instale opencv-python, mediapipe e numpy"
            ),
        },
        "cookies": {
            "enabled": cookies_ok,
            "path": str(Config.COOKIES_FILE),
            "message": (
                "Cookies ativos"
                if cookies_ok
                else
                "cookies.txt não encontrado — exporte do Firefox e copie para a pasta do projeto"
            ),
        },
    }


@router.get("/api/system")
async def api_system():
    return process_manager.status()