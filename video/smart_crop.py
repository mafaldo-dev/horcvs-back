# video/smart_crop.py
import cv2
import mediapipe as mp
import numpy as np
from pathlib import Path

from config import Config, SMART_REFRAME_SAMPLE_FPS, SMART_REFRAME_SEGMENT_SECS ,SMART_REFRAME_SMOOTH_WINDOW, SMART_REFRAME

import logging

logger = logging.getLogger(__name__)

try:
    import cv2
    import mediapipe as mp
    FACE_DETECTION_AVAILABLE = True
except ImportError:
    FACE_DETECTION_AVAILABLE = False


def detect_face_positions(video_path: Path, start: float, end: float,
                           sample_fps: float = SMART_REFRAME_SAMPLE_FPS) -> list:
    """
    Varre a janela [start, end] do vídeo e retorna uma lista de
    (timestamp_relativo_ao_inicio_da_janela, x_center_normalizado_0a1)
    com a posição horizontal do maior rosto detectado em cada amostra.

    Retorna [] se opencv/mediapipe não estiverem instalados ou se
    nada for detectado.
    """
    if not FACE_DETECTION_AVAILABLE:
        return []

    positions = []
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []

    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_interval = max(int(round(fps / max(sample_fps, 0.1))), 1)

        start_frame = int(start * fps)
        end_frame   = int(end * fps)
        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)

        mp_face   = mp.solutions.face_detection
        frame_idx = start_frame

        with mp_face.FaceDetection(model_selection=1, min_detection_confidence=0.5) as detector:
            while frame_idx < end_frame:
                ret, frame = cap.read()
                if not ret:
                    break
                if (frame_idx - start_frame) % frame_interval == 0:
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    results = detector.process(rgb)
                    rel_t = (frame_idx - start_frame) / fps
                    if results.detections:
                        # assume que o rosto maior na tela é quem está falando
                        biggest = max(
                            results.detections,
                            key=lambda d: d.location_data.relative_bounding_box.width
                        )
                        box = biggest.location_data.relative_bounding_box
                        x_center = box.xmin + box.width / 2
                        x_center = min(max(x_center, 0.0), 1.0)
                        positions.append((rel_t, x_center))
                frame_idx += 1
    except Exception as exc:
        logger.warning(f"[smart_crop] Erro na detecção de rosto: {str(exc)[:150]}")
    finally:
        cap.release()

    return positions


def smooth_positions(positions: list, window: int = SMART_REFRAME_SMOOTH_WINDOW) -> list:
    """Aplica média móvel na posição X para evitar cortes 'tremendo'."""
    if len(positions) < 2:
        return positions
    if not NUMPY_AVAILABLE:
        return positions

    times = [p[0] for p in positions]
    xs    = [p[1] for p in positions]
    k     = min(window, len(xs))
    if k < 2:
        return positions

    xs_arr     = np.array(xs, dtype=float)
    kernel     = np.ones(k) / k
    xs_smooth  = np.convolve(xs_arr, kernel, mode="same")
    return list(zip(times, xs_smooth.tolist()))


def build_crop_segments(positions: list, src_w: int, src_h: int,
                         out_w: int, out_h: int, clip_duration: float,
                         segment_duration: float = SMART_REFRAME_SEGMENT_SECS,
                         default_x: float = 0.5) -> list:
    """
    Divide o clipe em blocos de `segment_duration` segundos. Para cada bloco,
    calcula a posição X do crop (em pixels, já no espaço escalado para out_h)
    baseada na média das posições de rosto detectadas naquele intervalo.

    Se nenhum rosto foi detectado num bloco, reaproveita a última posição
    conhecida (ou o centro, se for o primeiro bloco).
    """
    segments = []
    current = 0.0
    last_x_norm = None

    scale    = out_h / src_h
    scaled_w = src_w * scale

    while current < clip_duration - 0.01:
        seg_end = min(current + segment_duration, clip_duration)
        window  = [x for t, x in positions if current <= t < seg_end]

        if window:
            avg_x_norm = sum(window) / len(window)
        elif last_x_norm is not None:
            avg_x_norm = last_x_norm
        else:
            avg_x_norm = default_x

        crop_x = (avg_x_norm * scaled_w) - (out_w / 2)
        crop_x = max(0, min(crop_x, max(scaled_w - out_w, 0)))

        segments.append({
            "start":  current,
            "end":    seg_end,
            "crop_x": int(round(crop_x)),
        })
        last_x_norm = avg_x_norm
        current = seg_end

    return segments

