import json
import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def extract_local_video_info(video_path: Path) -> dict | None:
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "quiet",
                "-print_format", "json",
                "-show_format", "-show_streams",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(result.stdout)

        video_stream = next(
            (s for s in data.get("streams", []) if s.get("codec_type") == "video"),
            None,
        )
        if not video_stream:
            return None

        duration = float(data.get("format", {}).get("duration", 0))

        return {
            "duration": duration,
            "width": video_stream.get("width"),
            "height": video_stream.get("height"),
            "title": None,
            "thumbnail": "",
        }
    except Exception:
        logger.exception(f"[ffprobe] Falha ao extrair info de {video_path}")
        return None


def resolve_quality_from_resolution(width: int | None, height: int | None) -> int:
    if not height:
        return 720
    if height >= 1440:
        return 1440
    if height >= 1080:
        return 1080
    return 720