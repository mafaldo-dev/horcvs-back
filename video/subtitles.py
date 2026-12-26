# video/subtitles.py

from pathlib import Path
import logging

from config import Config, FFMPEG_BINARY
from video.models import SubtitleConfig
from utils.text import _sanitize_subtitle_text
from system.process_manager import run_ffmpeg_command

logger = logging.getLogger(__name__)


def burn_subtitles(
    src: Path,
    dst: Path,
    segments: list,
    config: SubtitleConfig
) -> bool:

    ass_path = dst.parent / f"subs_{dst.stem}.ass"

    _generate_ass(segments, ass_path, config)

    vf = f"ass={ass_path}:fontsdir={Config.FONTS_DIR}"

    cmd = [
        FFMPEG_BINARY,
        "-y",
        "-i", str(src),
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", Config.FFMPEG_PRESET,
        "-crf", "22",
        "-c:a", "copy",
        str(dst)
    ]

    res = run_ffmpeg_command(
        cmd,
        timeout=Config.SUBTITLE_TIMEOUT
    )

    try:
        ass_path.unlink(missing_ok=True)
    except Exception:
        pass

    return res["success"] and dst.exists()



def _generate_ass(
    segments: list,
    ass_path: Path,
    cfg: SubtitleConfig
):
    def hex_to_ass(hx: str, alpha: str = "00") -> str:
        hx = hx.lstrip("#")

        if len(hx) == 8:
            alpha = f"{255 - int(hx[6:8], 16):02X}"
            hx = hx[:6]

        r = hx[0:2]
        g = hx[2:4]
        b = hx[4:6]

        return f"&H{alpha}{b}{g}{r}"

    align_map = {
        "bottom": 2,
        "center": 5,
        "top": 7
    }

    align = align_map.get(cfg.position, 2)

    margin_v = (
        cfg.margin_bottom
        if cfg.position == "bottom"
        else 40
        if cfg.position == "top"
        else 0
    )

    primary = hex_to_ass(cfg.font_color)
    outline = hex_to_ass(cfg.stroke_color)

    back = (
        hex_to_ass(cfg.background_color)
        if cfg.background
        else "&H00000000"
    )

    content = (
        f"[Script Info]\n"
        f"ScriptType: v4.00+\n"
        f"PlayResX: 1080\n"
        f"PlayResY: 1920\n"
        f"ScaledBorderAndShadow: yes\n\n"

        f"[V4+ Styles]\n"
        f"Format: Name, Fontname, Fontsize, PrimaryColour, "
        f"SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        f"Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        f"BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        f"MarginV, Encoding\n"

        f"Style: Default,{cfg.font_family},{cfg.font_size},{primary},"
        f"&H000000FF,{outline},{back},-1,0,0,0,100,100,0,0,1,"
        f"{cfg.stroke_width},0,{align},80,80,{margin_v},1\n\n"

        f"[Events]\n"
        f"Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        f"MarginV, Effect, Text\n"
    )

    def ts(s: float) -> str:
        h = int(s // 3600)
        m = int((s % 3600) // 60)
        sc = s % 60

        return f"{h}:{m:02d}:{sc:05.2f}"

    clip_start = segments[0]["start"] if segments else 0

    for seg in segments:

        t0 = seg["start"] - clip_start
        t1 = seg["end"] - clip_start

        text = (
            _sanitize_subtitle_text(seg["text"])
            .replace("\n", "\\N")
        )

        if cfg.style == "word":

            words = text.split()

            if words:
                wd = (t1 - t0) / len(words)

                line = "".join(
                    f"{{\\k{int(wd * 100)}}}{w} "
                    for w in words
                ).strip()

                content += (
                    f"Dialogue: 0,{ts(t0)},{ts(t1)},"
                    f"Default,,0,0,0,,{line}\n"
                )

        else:

            content += (
                f"Dialogue: 0,{ts(t0)},{ts(t1)},"
                f"Default,,0,0,0,,{text}\n"
            )

    ass_path.write_text(
        content,
        encoding="utf-8-sig"
    )