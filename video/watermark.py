# video/watermark.py
import shutil
import logging
from pathlib import Path

from config import (
    Config,
    FFMPEG_BINARY,
    WATERMARK_ENABLED,
    WATERMARK_TEXT,
    WATERMARK_FONT,
    WATERMARK_FONTSIZE,
    WATERMARK_OPACITY,
    WATERMARK_LOGO_PATH,
    WATERMARK_LOGO_SIZE,
    WATERMARK_GAP,
    WATERMARK_TEXT_WIDTH_ESTIMATE,
    WATERMARK_TOP_Y,
    WATERMARK_BOTTOM_OFFSET,
)

from system.process_manager import run_ffmpeg_command

LOGO_PATH = Config.BASE_DIR / "assets" / "images" / "logo.png"

logger = logging.getLogger(__name__)


def _build_watermark_filter_complex(output_label: str = "outv") -> str:
    """
    Filtro complexo que sobrepõe LOGO + TEXTO no topo e no rodapé do vídeo.
    Espera que o segundo input do ffmpeg ([1:v]) seja a imagem do logo
    (adicionada com -loop 1 -i logo.png no comando).
    """
    text = WATERMARK_TEXT.replace("'", r"\'").replace(":", r"\:")
    logo_w = WATERMARK_LOGO_SIZE
    gap = WATERMARK_GAP
    combined_w = logo_w + gap + WATERMARK_TEXT_WIDTH_ESTIMATE

    # No filtro overlay: W/H (maiúsculo) = dimensões do VÍDEO PRINCIPAL;
    # w/h (minúsculo) = dimensões da imagem sobreposta (o logo).
    # No drawtext (só enxerga o frame principal): w/h minúsculo já é o frame todo.
    overlay_x = f"(W-{combined_w})/2"
    text_x    = f"((w-{combined_w})/2)+{logo_w}+{gap}"

    top_y            = WATERMARK_TOP_Y
    bottom_y_drawtext = f"h-{WATERMARK_BOTTOM_OFFSET}"
    bottom_y_overlay  = f"H-{WATERMARK_BOTTOM_OFFSET}"

    return (
        # Duplica o logo em 2 streams (split) — obrigatório pra reutilizar
        # o mesmo label em dois overlays diferentes.
        f"[1:v]scale={logo_w}:{logo_w},split=2[wmlogo1][wmlogo2];"
        f"[0:v][wmlogo1]overlay=x={overlay_x}:y={top_y}[wm1];"
        f"[wm1]drawtext=fontfile={WATERMARK_FONT}:text='{text}':"
        f"fontsize={WATERMARK_FONTSIZE}:fontcolor=white@{WATERMARK_OPACITY}:"
        f"x={text_x}:y={top_y}+({logo_w}-{WATERMARK_FONTSIZE})/2:"
        f"shadowcolor=black@0.6:shadowx=2:shadowy=2[wm2];"
        f"[wm2][wmlogo2]overlay=x={overlay_x}:y={bottom_y_overlay}[wm3];"
        f"[wm3]drawtext=fontfile={WATERMARK_FONT}:text='{text}':"
        f"fontsize={WATERMARK_FONTSIZE}:fontcolor=white@{WATERMARK_OPACITY}:"
        f"x={text_x}:y={bottom_y_drawtext}+({logo_w}-{WATERMARK_FONTSIZE})/2:"
        f"shadowcolor=black@0.6:shadowx=2:shadowy=2[{output_label}]"
    )

def apply_watermark(src: Path, dst: Path, enabled: bool = True) -> bool:
    """
    Aplica logo + texto num vídeo já pronto (o preview ainda sem marca d'água).
    Se enabled=False (usuário Starter ou com o addon de remoção ativo),
    só copia o arquivo sem aplicar nada.
    """
    if not (WATERMARK_ENABLED and enabled):   # ← linha que mudou (antes era só "if not WATERMARK_ENABLED:")
        shutil.copy(src, dst)
        return True
    
    cmd = [
        FFMPEG_BINARY, "-y",
        "-i", str(src),
        "-loop", "1", "-i", WATERMARK_LOGO_PATH,
        "-filter_complex", _build_watermark_filter_complex(),
        "-map", "[outv]", "-map", "0:a",
        "-shortest",
        "-c:v", "libx264", "-preset", Config.FFMPEG_PRESET,
        "-crf", "22", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-threads", str(Config.FFMPEG_THREADS),
        str(dst)
    ]
    res = run_ffmpeg_command(cmd, timeout=Config.PROCESS_TIMEOUT)
    return res["success"] and dst.exists()
