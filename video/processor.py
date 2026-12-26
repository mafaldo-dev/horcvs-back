# video/processor.py
import json
import subprocess
from pathlib import Path
from typing import Optional, Tuple
import shutil
from concurrent.futures import ThreadPoolExecutor
from system.process_manager import (
    process_manager,
    _build_scale_filter,
    run_ffmpeg_command,
)

from config import (
    Config,
    FFMPEG_BINARY,
    FIT_MODE,
    CLIP_HEIGHT,
    SMART_REFRAME,
    SMART_REFRAME_SEGMENT_SECS,
    SMART_REFRAME_SAMPLE_FPS,
    SMART_REFRAME_MIN_SAMPLES,
    SMART_REFRAME_SMOOTH_WINDOW,
    FACE_DETECTION_AVAILABLE,
    NUMPY_AVAILABLE,
    WATERMARK_ENABLED,
)
from system.process_manager import process_manager
from video.watermark import apply_watermark
from video.smart_crop import detect_face_positions, smooth_positions, build_crop_segments
import logging

logger = logging.getLogger(__name__)

class VideoProcessor:
    def __init__(self):
        self.executor = ThreadPoolExecutor(max_workers=Config.MAX_CONCURRENT_PROCS)

    def get_duration(self, video_path: Path) -> float:
        cmd = ["ffprobe", "-v", "quiet", "-print_format", "json",
               "-show_streams", str(video_path)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True)
            data = json.loads(r.stdout)
            for s in data.get("streams", []):
                if s.get("codec_type") == "video":
                    return float(s.get("duration", 0))
        except Exception:
            pass
        return 600.0

    def _probe_dimensions(self, video_path: Path) -> Optional[tuple]:
        """Retorna (width, height) do vídeo, ou None se não conseguir ler."""
        cmd = ["ffprobe", "-v", "quiet", "-print_format", "json",
               "-show_streams", str(video_path)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True)
            data = json.loads(r.stdout)
            for s in data.get("streams", []):
                if s.get("codec_type") == "video":
                    return int(s["width"]), int(s["height"])
        except Exception:
            pass
        return None

    def extract_clip(self, src: Path, start: float, end: float,
                dst: Path, out_w: int = 1080, out_h: int = 1920,
                fit_mode: str = FIT_MODE, watermark_enabled: bool = True,
                max_duration: int = 60) -> bool:
        duration = end - start
        if duration > max_duration:
            end = start + max_duration
            duration = max_duration

        vf = _build_scale_filter(out_w, out_h, fit_mode)
        logger.info(f"[extract_clip] out_w={out_w} out_h={out_h} vf={vf}")

        raw_path = dst.parent / f"_raw_{dst.stem}.mp4"
        cmd = [
            FFMPEG_BINARY, "-y",
            "-ss", str(start), "-i", str(src), "-t", str(duration),
            "-vf", vf,
            "-c:v", "libx264", "-preset", Config.FFMPEG_PRESET,
            "-crf", "22", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            "-threads", str(Config.FFMPEG_THREADS),
            str(raw_path)
        ]
        res = run_ffmpeg_command(cmd, timeout=Config.PROCESS_TIMEOUT)
        if not (res["success"] and raw_path.exists()):
            return False

        ok = apply_watermark(raw_path, dst, enabled=watermark_enabled)
        raw_path.unlink(missing_ok=True)
        return ok

    def extract_clip_smart(self, src: Path, start: float, end: float, dst: Path,
                    out_w: int = 1080, out_h: int = 1920,
                    watermark_enabled: bool = True, max_duration: int = 60) -> bool:
        duration = end - start
        if duration > max_duration:
            end = start + max_duration
            duration = max_duration

        if not FACE_DETECTION_AVAILABLE or not NUMPY_AVAILABLE:
            logger.info(f"[smart_crop] Dependências ausentes, usando crop fixo: {dst.name}")
            return self.extract_clip(src, start, end, dst, out_w, out_h,
                                    watermark_enabled=watermark_enabled, max_duration=max_duration)

        dims = self._probe_dimensions(src)
        if not dims:
            return self.extract_clip(src, start, end, dst, out_w, out_h,
                                    watermark_enabled=watermark_enabled, max_duration=max_duration)
        src_w, src_h = dims

        positions = detect_face_positions(src, start, end, sample_fps=SMART_REFRAME_SAMPLE_FPS)
        if len(positions) < SMART_REFRAME_MIN_SAMPLES:
            logger.info(f"[smart_crop] Rostos insuficientes ({len(positions)}), usando crop fixo: {dst.name}")
            return self.extract_clip(src, start, end, dst, out_w, out_h,
                                    watermark_enabled=watermark_enabled, max_duration=max_duration)

        positions = smooth_positions(positions, window=SMART_REFRAME_SMOOTH_WINDOW)
        crop_segments = build_crop_segments(
            positions, src_w, src_h, out_w, out_h, duration,
            segment_duration=SMART_REFRAME_SEGMENT_SECS
        )

        if not crop_segments:
            return self.extract_clip(src, start, end, dst, vertical=True)

        tmp_dir = dst.parent / f"_tmp_{dst.stem}"
        tmp_dir.mkdir(exist_ok=True)
        part_paths = []

        try:
            for i, seg in enumerate(crop_segments):
                seg_dur = seg["end"] - seg["start"]
                if seg_dur <= 0.05:
                    continue

                part_path = tmp_dir / f"part_{i:03d}.mp4"
                seg_start_abs = start + seg["start"]

                # escala pela altura de saída e corta a largura na posição calculada
                vf = f"scale=-2:{out_h},crop={out_w}:{out_h}:{seg['crop_x']}:0"
                logger.info(f"[extract_clip] out_w={out_w} out_h={out_h} vf={vf}")
                if WATERMARK_ENABLED:
                    vf = f"{vf},{_build_watermark_filter()}"
                    
                cmd = [
                    FFMPEG_BINARY, "-y",
                    "-ss", str(seg_start_abs), "-i", str(src), "-t", str(seg_dur),
                    "-vf", vf,
                    "-c:v", "libx264", "-preset", Config.FFMPEG_PRESET,
                    "-crf", "22", "-c:a", "aac", "-b:a", "192k",
                    "-threads", str(Config.FFMPEG_THREADS),
                    str(part_path)
                ]
                res = run_ffmpeg_command(cmd, timeout=Config.PROCESS_TIMEOUT)
                if res["success"] and part_path.exists():
                    part_paths.append(part_path)
                else:
                    logger.warning(f"[smart_crop] Falha no segmento {i} de {dst.name}")

            if not part_paths:
                logger.warning(f"[smart_crop] Nenhum segmento gerado, usando crop fixo: {dst.name}")
                return self.extract_clip(src, start, end, dst, vertical=True)

            concat_list = tmp_dir / "concat.txt"
            with open(concat_list, "w", encoding="utf-8") as f:
                for p in part_paths:
                    f.write(f"file '{p.resolve().as_posix()}'\n")

            raw_path = dst.parent / f"_raw_{dst.stem}.mp4"
            cmd_concat = [
                FFMPEG_BINARY, "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_list),
                "-c:v", "libx264", "-preset", Config.FFMPEG_PRESET,
                "-crf", "22", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                "-threads", str(Config.FFMPEG_THREADS),
                str(raw_path)
            ]
            res = run_ffmpeg_command(cmd_concat, timeout=Config.PROCESS_TIMEOUT)

            if res["success"] and raw_path.exists():
                ok = apply_watermark(raw_path, dst, enabled=watermark_enabled)
                raw_path.unlink(missing_ok=True)
                if ok:
                    logger.info(
                        f"[smart_crop] OK: {dst.name} ({len(part_paths)} segmentos, "
                        f"{len(positions)} amostras de rosto)"
                    )
                    return True

            logger.warning(f"[smart_crop] Falha no concat, usando crop fixo: {dst.name}")
            return self.extract_clip(src, start, end, dst, vertical=True)

        except Exception as exc:
            logger.error(f"[smart_crop] Erro inesperado: {str(exc)[:200]}")
            return self.extract_clip(src, start, end, dst, vertical=True)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

video_processor = VideoProcessor()