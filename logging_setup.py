import logging
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler

from config import Config, FFMPEG_BINARY, FACE_DETECTION_AVAILABLE

def setup_logging() -> logging.Logger:
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s [%(filename)s:%(lineno)d]"
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    fh = TimedRotatingFileHandler(
        Config.LOGS_DIR / "app.log", when="midnight",
        interval=1, backupCount=7, encoding="utf-8"
    )
    fh.setFormatter(fmt); fh.setLevel(logging.INFO)
    root.addHandler(fh)

    eh = RotatingFileHandler(
        Config.LOGS_DIR / "error.log", maxBytes=5*1024*1024,
        backupCount=3, encoding="utf-8"
    )
    eh.setFormatter(fmt); eh.setLevel(logging.ERROR)
    root.addHandler(eh)

    ch = logging.StreamHandler()
    ch.setFormatter(fmt); ch.setLevel(logging.INFO)
    root.addHandler(ch)

    root.info(f"ShortsAI iniciado. FFmpeg: {FFMPEG_BINARY}")
    if not FACE_DETECTION_AVAILABLE:
        root.warning(
            "[smart_crop] opencv-python / mediapipe não instalados — "
            "crop inteligente desativado, usando zoom_crop fixo. "
            "Instale com: pip install opencv-python mediapipe"
        )
    return root

logger = setup_logging()
