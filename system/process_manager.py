# system/process_manager.py
import time
import threading
import psutil
import subprocess
import random
import logging

from config import Config, CLIP_HEIGHT, ZOOM_MARGIN

logger = logging.getLogger(__name__)

class ProcessManager:
    def __init__(self):
        self._count = 0
        self._max   = Config.MAX_CONCURRENT_PROCS
        self._lock  = threading.Lock()
        self._procs: dict = {}

    def can_start(self) -> bool:
        with self._lock:
            if self._count < self._max:
                self._count += 1
                return True
            return False

    def end_process(self, pid: str = None):
        with self._lock:
            if pid and pid in self._procs:
                try:
                    self._procs[pid].terminate()
                    del self._procs[pid]
                except Exception:
                    pass
            self._count = max(0, self._count - 1)

    def status(self) -> dict:
        cpu = psutil.cpu_percent(interval=0.5)
        mem = psutil.virtual_memory()
        return {
            "cpu_percent":      cpu,
            "memory_percent":   mem.percent,
            "active_processes": self._count,
            "max_processes":    self._max,
            "healthy":          cpu < 85 and mem.percent < 85,
        }
process_manager = ProcessManager()

def _build_scale_filter(target_w: int, target_h: int, fit_mode: str = "fit_width") -> str:
    """
    Gera o filtro FFmpeg de redimensionamento para o canvas alvo.

    fit_mode="fit_width"  → (padrão) força largura = target_w, altura proporcional,
                            centraliza no canvas com barras pretas em cima/baixo.

    fit_mode="zoom_crop"  → escala até CLIP_HEIGHT de altura (ex: 860px), corta
                            laterais se necessário, centraliza no canvas 9:16.
                            Equivalente a object-fit: cover com altura controlada.

    fit_mode="fit"        → reduz para caber no canvas inteiro (vídeo pequeno).

    fit_mode="fill"       → preenche cortando bordas (comportamento original).
    """
    if fit_mode == "fill":
        return (
            f"scale={target_w}*max({target_w}/iw\\,{target_h}/ih):"
            f"{target_h}*max({target_w}/iw\\,{target_h}/ih),"
            f"crop={target_w}:{target_h}"
        )
    elif fit_mode == "fit":
        return (
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black"
        )
    elif fit_mode == "zoom_crop":
        crop_w_ref = round(CLIP_HEIGHT * target_w / target_h)
        crop_w_wide = round(crop_w_ref * ZOOM_MARGIN)  # corta uma faixa mais larga

        return (
            f"scale=-2:{CLIP_HEIGHT},"
            f"crop={crop_w_wide}:{CLIP_HEIGHT}:(iw-{crop_w_wide})/2:0,"
            f"scale={target_w}:-2,"
            f"pad={target_w}:{target_h}:0:(oh-ih)/2:color=black"
    )

    else:  # fit_width
        return (
            f"scale={target_w}:-2,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black"
        )

def run_ffmpeg_command(cmd: list, timeout: int = None) -> dict:
    if timeout is None:
        timeout = Config.PROCESS_TIMEOUT
    pid = f"ffmpeg_{int(time.time())}_{random.randint(1000,9999)}"
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="ignore"
        )
        with process_manager._lock:
            process_manager._procs[pid] = proc
        try:
            out, err = proc.communicate(timeout=timeout)
            ok = proc.returncode == 0
            if not ok:
                bad = [l for l in err.split("\n") if "error" in l.lower() or "failed" in l.lower()]
                if bad:
                    logger.error(f"FFmpeg: {bad[:3]}")
            return {"success": ok, "returncode": proc.returncode,
                    "stdout": out[:500], "stderr": err[:500], "pid": pid}
        except subprocess.TimeoutExpired:
            proc.kill(); proc.communicate()
            logger.warning(f"FFmpeg timeout {timeout}s")
            return {"success": False, "returncode": -1, "stdout": "", "stderr": f"Timeout {timeout}s", "pid": pid}
    except Exception as exc:
        logger.error(f"Erro FFmpeg: {exc}")
        return {"success": False, "returncode": -1, "stdout": "", "stderr": str(exc)[:200], "pid": pid}
    finally:
        process_manager.end_process(pid)

