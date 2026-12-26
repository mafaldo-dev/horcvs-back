# video/transcription.py
from pathlib import Path
from typing import List, Dict, Any
import logging

logger = logging.getLogger(__name__)

def transcribe_audio(video_path: Path, out_dir: Path) -> list:
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel("base", device="cpu", compute_type="int8")
        segs, _ = model.transcribe(str(video_path), beam_size=5)
        result = []
        for s in segs:
            result.append({
                "start": s.start, "end": s.end,
                "text": s.text.strip(),
                "confidence": (
                    sum(w.probability for w in s.words) / max(len(s.words), 1)
                    if s.words else 0.8
                )
            })
        logger.info(f"[whisper] {len(result)} segmentos transcritos")
        return result
    except ImportError:
        logger.error("[whisper] faster-whisper não instalado!")
        raise RuntimeError(
            "Transcrição não disponível. "
            "Instale: pip install faster-whisper"
        )

def _mock_segments(duration: float) -> list:
    phrases = [
        "E hoje eu quero te mostrar algo incrível que vai mudar sua perspectiva.",
        "Isso aqui é o ponto mais importante que você precisa entender.",
        "Nunca imaginei que funcionaria tão bem, mas os resultados falam por si.",
        "A maioria das pessoas comete esse erro e nem percebe o que está perdendo.",
        "Vou te revelar o segredo que os especialistas não contam para ninguém.",
        "Esse método simples pode transformar completamente o seu resultado.",
        "Presta atenção nessa parte porque é aqui que a mágica acontece.",
        "Se você aplicar isso hoje, vai ver a diferença nos próximos dias.",
        "Muita gente me pergunta como eu consigo resultados tão expressivos.",
        "A resposta é mais simples do que você imagina e vou te explicar agora.",
    ]
    segs, t = [], 0.0
    for i in range(min(int(duration / 8), len(phrases) * 4)):
        p   = phrases[i % len(phrases)]
        dur = min(7.0 + (i % 4) * 2, duration - t)
        if dur < 3:
            break
        segs.append({"start": t, "end": t + dur, "text": p, "confidence": 0.75})
        t += dur + 1.5
    return segs
