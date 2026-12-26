# video/pipeline.py

import asyncio
import logging
from pathlib import Path
from typing import Optional

from config import (
    Config,
    MAX_SOURCE_DURATION_BY_PLAN,
    FORMAT_ASPECT_RATIO,
    SMART_CROP_FORMATS,
)
from video.downloader import youtube_downloader
from video.transcription import transcribe_audio
from video.processor import video_processor
from video.scoring import score_segment
from jobs.store import JOBS, save_job_to_db

logger = logging.getLogger(__name__)


def _build_candidate_clips(
    segments: list,
    max_duration: int,
    min_duration: int,
    video_duration: float
) -> list:

    candidates = []
    n = len(segments)

    for i in range(n):
        start = segments[i]["start"]
        window = []

        for j in range(i, n):
            seg = segments[j]

            if seg["end"] - start > max_duration:
                break

            window.append(seg)

        if not window:
            continue

        end = window[-1]["end"]
        duration = end - start

        if duration < min_duration:
            continue

        candidate = {
            "start": start,
            "end": end,
            "duration": round(duration, 2),
            "text": " ".join(
                s["text"] for s in window
            ).strip(),
            "segments": window,
        }

        # Calcula o score do candidato
        candidate["score"] = score_segment(
            candidate,
            video_duration
        )
        logger.info(
            f"[SCORE] {candidate['score']}"
        )

        candidates.append(candidate)

    return candidates

def _select_top_clips(candidates: list, top_n: int) -> list:
    """Seleciona os top_n melhores clipes sem sobreposição de tempo."""
    ranked = sorted(candidates, key=lambda c: c["score"], reverse=True)
    selected = []

    for c in ranked:
        overlaps = any(
            not (c["end"] <= s["start"] or c["start"] >= s["end"])
            for s in selected
        )
        if not overlaps:
            selected.append(c)
        if len(selected) >= top_n:
            break

    selected.sort(key=lambda c: c["start"])
    return selected

async def process_video_metadata(
    job_id: str,
    url: str,
    prefetched_info: Optional[dict] = None,
    user_plan: str = "free",
):
    """Etapa 1: só metadados. NÃO baixa o vídeo."""

    job = JOBS.get(job_id)
    if not job:
        logger.error(f"[pipeline] Job não encontrado na memória: {job_id}")
        return

    try:
        job.update(status="analyzing", progress=10, message="Analisando vídeo...")
        save_job_to_db(job)

        info = prefetched_info or await asyncio.get_event_loop().run_in_executor(
            None, youtube_downloader.get_info, url
        )

        if not info:
            raise RuntimeError("Não foi possível obter as informações do vídeo.")

        duration = info.get("duration") or 0
        max_duration = MAX_SOURCE_DURATION_BY_PLAN.get(user_plan, MAX_SOURCE_DURATION_BY_PLAN["free"])

        if duration > max_duration:
            max_minutes = max_duration // 60
            raise ValueError(f"Vídeo muito longo. Máximo permitido: {max_minutes} minutos.")

        job.update(
            video_title=info.get("title") or "Vídeo",
            video_description=info.get("description") or "",
            video_duration=duration,
            thumbnail=info.get("thumbnail") or "",
            video_downloaded=False,
            video_path=None,
            status="ready",
            progress=100,
            message="Informações do vídeo carregadas. Escolha as opções para continuar.",
        )
        save_job_to_db(job)

    except Exception as exc:
        logger.exception(f"[pipeline] Job {job_id} falhou na etapa de metadados")
        job.update(status="error", progress=0, message=str(exc))
        save_job_to_db(job)

def get_output_dimensions(output_format: str, quality: int) -> tuple[int, int]:
    ratio_w, ratio_h = FORMAT_ASPECT_RATIO[output_format]
    height = quality
    width = int(height * ratio_w / ratio_h)
    width -= width % 2
    height -= height % 2
    return width, height

async def process_ai_shorts_pipeline(
    job_id: str,
    url: str | None,
    video_path: str | None,
    output_format: str,
    duration_min: int,
    duration_max: int,
    quality: int = 1440,
    top_n: int = 5,
    user_plan: str = "free",
    watermark_enabled: bool = True,
):

    job = JOBS.get(job_id)

    if not job:
        logger.error(f"[pipeline] Job não encontrado na memória: {job_id}")
        return

    job_dir = Config.OUTPUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    # Free sempre utiliza watermark.
    if user_plan == "free":
        watermark_enabled = True
        quality = 720

    # Starter não utiliza watermark.
    elif user_plan == "starter":
        watermark_enabled = False

    out_w, out_h = get_output_dimensions(output_format, quality)

    max_short_duration = duration_max

    use_smart_crop = output_format in SMART_CROP_FORMATS

    video_duration = job.get("video_duration", 0)

    logger.info(
        f"[pipeline] Duração do vídeo original: "
        f"{video_duration}s"
    )

    logger.info(
        f"[pipeline] Iniciando processamento: "
        f"job={job_id} "
        f"plan={user_plan} "
        f"format={output_format} "
        f"quality={quality}p "
        f"watermark={watermark_enabled} "
        f"top_n={top_n}"
    )

    try:

        # ========================================================
        # 1. DOWNLOAD (pulado quando o vídeo já veio de upload)
        # ========================================================

        if video_path:

            video_path = Path(video_path)

            job.update(
                status="transcribing",
                progress=30,
                message="Vídeo pronto. Transcrevendo áudio...",
                video_downloaded=True,
            )

            save_job_to_db(job)

            logger.info(
                f"[pipeline] Upload reutilizado, download pulado: "
                f"job={job_id} path={video_path}"
            )

        else:

            job.update(
                status="downloading",
                progress=10,
                message=f"Baixando vídeo em {quality}p...",
                video_quality=quality,
                video_format=output_format,
            )

            save_job_to_db(job)

            logger.info(
                f"[pipeline] Download iniciado: job={job_id}"
            )

            video_path, dl_info = await asyncio.get_event_loop().run_in_executor(
                None,
                youtube_downloader.download,
                url,
                job_dir,
                user_plan
            )

            if not video_path:
                error_message = (
                    dl_info.get("error")
                    if isinstance(dl_info, dict)
                    else None
                )

                raise RuntimeError(
                    error_message or "Falha ao baixar o vídeo."
                )

            video_path = Path(video_path)

            logger.info(
                f"[pipeline] Download concluído: "
                f"job={job_id} path={video_path}"
            )

            job.update(
                video_path=str(video_path),
                video_downloaded=True,
                progress=30,
                message="Vídeo baixado. Transcrevendo áudio...",
            )

            save_job_to_db(job)

        # ========================================================
        # 2. TRANSCRIÇÃO
        # ========================================================

        logger.info(
            f"[pipeline] Iniciando transcrição: job={job_id}"
        )

        segments = await asyncio.get_event_loop().run_in_executor(
            None,
            transcribe_audio,
            video_path,
            job_dir
        )

        if not segments:
            raise RuntimeError(
                "Não foi possível transcrever o áudio do vídeo."
            )

        logger.info(
            f"[pipeline] Transcrição concluída: "
            f"job={job_id} segments={len(segments)}"
        )

        job.update(
            progress=45,
            message="Selecionando os melhores trechos..."
        )

        save_job_to_db(job)

        # ========================================================
        # 3. CONSTRUÇÃO DOS CANDIDATOS
        # ========================================================

        candidates = _build_candidate_clips(
            segments,
            max_short_duration,
            duration_min,
            video_duration
        )

        if not candidates:
            raise RuntimeError(
                "Nenhum trecho elegível foi encontrado no vídeo."
            )

        # ========================================================
        # 4. SCORE DOS CANDIDATOS
        # ========================================================

        for candidate in candidates:
            candidate["score"] = score_segment(
                candidate,
                video_duration
            )

        # ========================================================
        # 5. SELEÇÃO DOS MELHORES
        # ========================================================

        top_clips = _select_top_clips(
            candidates,
            top_n or 5
        )

        logger.info(
            f"[pipeline] Hooks selecionados: "
            f"job={job_id} "
            f"candidates={len(candidates)} "
            f"selected={len(top_clips)}"
        )

        # ========================================================
        # 6. CORTE + SMART CROP + PREVIEWS
        # ========================================================

        shorts = []

        extractor = (
            video_processor.extract_clip_smart
            if use_smart_crop
            else video_processor.extract_clip
        )

        for idx, clip in enumerate(top_clips):

            job.update(
                progress=50 + int(
                    40 * (idx / max(len(top_clips), 1))
                ),
                message=(
                    f"Gerando short "
                    f"{idx + 1}/{len(top_clips)}..."
                ),
            )

            save_job_to_db(job)

            preview_path = job_dir / f"preview_{idx:02d}.mp4"

            logger.info(
                f"[pipeline] Gerando short "
                f"{idx + 1}/{len(top_clips)}: "
                f"job={job_id}"
            )

            ok = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda c=clip, p=preview_path: extractor(
                    video_path,
                    c["start"],
                    c["end"],
                    p,
                    out_w,
                    out_h,
                    True,
                    max_short_duration
                ),
            )

            if ok:

                shorts.append(
                    {
                        "index": idx,
                        "start": clip["start"],
                        "end": clip["end"],
                        "text": clip["text"],
                        "segments": clip["segments"],
                        "score": clip["score"],
                    }
                )

            else:

                logger.warning(
                    f"[pipeline] Falha ao gerar short "
                    f"{idx} do job {job_id}"
                )

        if not shorts:
            raise RuntimeError(
                "Nenhum short pôde ser gerado."
            )

        # ========================================================
        # 7. FINALIZAÇÃO
        # ========================================================

        job.update(
            status="ready",
            progress=100,
            message="Shorts gerados com sucesso.",
            shorts=shorts,
            processing_mode="ai",
            output_format=output_format,
            video_quality=quality,
        )

        save_job_to_db(job)

        logger.info(
            f"[pipeline] Processamento concluído: "
            f"{len(shorts)} shorts gerados "
            f"job={job_id} "
            f"format={output_format} "
            f"quality={quality}p "
            f"plan={user_plan} "
            f"watermark={watermark_enabled}"
        )

    except Exception as exc:

        logger.exception(
            f"[pipeline] Job {job_id} falhou "
            f"na geração com IA"
        )

        job.update(
            status="error",
            progress=0,
            message=str(exc)
        )

        save_job_to_db(job)

async def process_video_pipeline(
    job_id: str,
    url: str | None,
    video_path: str | None,   # NOVO
    output_format: str,
    quality: int,
    processing_mode: str,
    prefetched_info: dict,
    user_plan: str,
    duration_min: int,
    duration_max: int,
    top_n: int = 5,
):
    logger.info(f"[pipeline] Pipeline iniciada: job={job_id} plan={user_plan} mode={processing_mode}")

    try:
        if url:
            # Só refaz a busca de metadados quando a origem é link.
            # Upload já veio com tudo pronto no job.
            await process_video_metadata(job_id, url, prefetched_info, user_plan=user_plan)

        if processing_mode == "ai":
            await process_ai_shorts_pipeline(
                job_id=job_id,
                url=url,
                video_path=video_path,   # NOVO
                output_format=output_format,
                duration_min=duration_min,
                duration_max=duration_max,
                quality=quality,
                top_n=top_n,
                user_plan=user_plan,
            )
        else:
            raise RuntimeError(f"Modo de processamento não suportado: {processing_mode}")

        logger.info(f"[pipeline] Pipeline finalizada: job={job_id}")

    except Exception as exc:
        logger.exception(f"[pipeline] Pipeline falhou: job={job_id}")
        job = JOBS.get(job_id)
        if job:
            job.update(status="error", progress=0, message=str(exc))
            save_job_to_db(job)


    job = JOBS.get(job_id)
    if not job:
        logger.error(f"[pipeline] Job não encontrado na memória: {job_id}")
        return

    job_dir = Config.OUTPUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    if user_plan == "free":
        watermark_enabled = True
        quality = 720
    elif user_plan == "starter":
        watermark_enabled = False

    out_w, out_h = get_output_dimensions(output_format, quality)
    max_short_duration = duration_max
    use_smart_crop = output_format in SMART_CROP_FORMATS
    video_duration = job.get("video_duration", 0)

    try:
        # ========================================================
        # 1. DOWNLOAD (pulado quando o vídeo já veio de upload)
        # ========================================================
        if video_path:
            video_path = Path(video_path)

            job.update(
                status="transcribing",
                progress=30,
                message="Vídeo pronto. Transcrevendo áudio...",
                video_downloaded=True,
            )
            save_job_to_db(job)

            logger.info(f"[pipeline] Upload reutilizado, download pulado: job={job_id} path={video_path}")

        else:
            job.update(
                status="downloading",
                progress=10,
                message=f"Baixando vídeo em {quality}p...",
                video_quality=quality,
                video_format=output_format,
            )
            save_job_to_db(job)

            video_path, dl_info = await asyncio.get_event_loop().run_in_executor(
                None, youtube_downloader.download, url, job_dir, user_plan
            )

            if not video_path:
                error_message = dl_info.get("error") if isinstance(dl_info, dict) else None
                raise RuntimeError(error_message or "Falha ao baixar o vídeo.")

            video_path = Path(video_path)

            job.update(
                video_path=str(video_path),
                video_downloaded=True,
                progress=30,
                message="Vídeo baixado. Transcrevendo áudio...",
            )
            save_job_to_db(job)

        # ========================================================
        # 2. TRANSCRIÇÃO  (segue exatamente como já está no seu arquivo)
        # ========================================================
        logger.info(f"[pipeline] Iniciando transcrição: job={job_id}")
        segments = await asyncio.get_event_loop().run_in_executor(
            None, transcribe_audio, video_path, job_dir
        )
        if not segments:
            raise RuntimeError("Não foi possível transcrever o áudio do vídeo.")

        logger.info(
            f"[pipeline] Transcrição concluída: "
            f"job={job_id} segments={len(segments)}"
        )

        job.update(
            progress=45,
            message="Selecionando os melhores trechos..."
        )

        save_job_to_db(job)

        # ========================================================
        # 3. CONSTRUÇÃO DOS CANDIDATOS
        # ========================================================

        candidates = _build_candidate_clips(
            segments,
            max_short_duration,
            duration_min,
            video_duration
        )

        if not candidates:
            raise RuntimeError(
                "Nenhum trecho elegível foi encontrado no vídeo."
            )

        # ========================================================
        # 4. SCORE DOS CANDIDATOS
        # ========================================================
        #
        # Aqui usamos a duração TOTAL do vídeo.
        #
        # _build_candidate_clips() monta os candidatos.
        # score_segment() calcula a pontuação.
        # _select_top_clips() escolhe os melhores.
        #

        for candidate in candidates:
            candidate["score"] = score_segment(
                candidate,
                video_duration
            )

        # ========================================================
        # 5. SELEÇÃO DOS MELHORES
        # ========================================================

        top_clips = _select_top_clips(
            candidates,
            top_n or 5
        )

        logger.info(
            f"[pipeline] Hooks selecionados: "
            f"job={job_id} "
            f"candidates={len(candidates)} "
            f"selected={len(top_clips)}"
        )

        # ========================================================
        # 6. CORTE + SMART CROP + PREVIEWS
        # ========================================================

        shorts = []

        extractor = (
            video_processor.extract_clip_smart
            if use_smart_crop
            else video_processor.extract_clip
        )

        for idx, clip in enumerate(top_clips):

            job.update(
                progress=50 + int(
                    40 * (idx / max(len(top_clips), 1))
                ),
                message=(
                    f"Gerando short "
                    f"{idx + 1}/{len(top_clips)}..."
                ),
            )

            save_job_to_db(job)

            preview_path = job_dir / f"preview_{idx:02d}.mp4"

            logger.info(
                f"[pipeline] Gerando short "
                f"{idx + 1}/{len(top_clips)}: "
                f"job={job_id}"
            )

            ok = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda c=clip, p=preview_path: extractor(
                    video_path,
                    c["start"],
                    c["end"],
                    p,
                    out_w,
                    out_h,
                    True,
                    max_short_duration
                ),
            )

            if ok:

                shorts.append(
                    {
                        "index": idx,
                        "start": clip["start"],
                        "end": clip["end"],
                        "text": clip["text"],
                        "segments": clip["segments"],
                        "score": clip["score"],
                    }
                )

            else:

                logger.warning(
                    f"[pipeline] Falha ao gerar short "
                    f"{idx} do job {job_id}"
                )

        if not shorts:
            raise RuntimeError(
                "Nenhum short pôde ser gerado."
            )

        # ========================================================
        # 7. FINALIZAÇÃO
        # ========================================================

        job.update(
            status="ready",
            progress=100,
            message="Shorts gerados com sucesso.",
            shorts=shorts,
            processing_mode="ai",
            output_format=output_format,
            video_quality=quality,
        )

        save_job_to_db(job)

        logger.info(
            f"[pipeline] Processamento concluído: "
            f"{len(shorts)} shorts gerados "
            f"job={job_id} "
            f"format={output_format} "
            f"quality={quality}p "
            f"plan={user_plan} "
            f"watermark={watermark_enabled}"
        )

    except Exception as exc:

        logger.exception(
            f"[pipeline] Job {job_id} falhou "
            f"na geração com IA"
        )

        job.update(
            status="error",
            progress=0,
            message=str(exc)
        )

        save_job_to_db(job)


    logger.info(f"[pipeline] Pipeline iniciada: job={job_id} plan={user_plan} mode={processing_mode}")

    try:
        if url:
            # Só refaz a busca de metadados quando a origem é link.
            # Upload já veio com tudo pronto no job.
            await process_video_metadata(job_id, url, prefetched_info, user_plan=user_plan)

        if processing_mode == "ai":
            await process_ai_shorts_pipeline(
                job_id=job_id,
                url=url,
                video_path=video_path,   # NOVO
                output_format=output_format,
                duration_min=duration_min,
                duration_max=duration_max,
                quality=quality,
                top_n=top_n,
                user_plan=user_plan,
            )
        else:
            raise RuntimeError(f"Modo de processamento não suportado: {processing_mode}")

        logger.info(f"[pipeline] Pipeline finalizada: job={job_id}")

    except Exception as exc:
        logger.exception(f"[pipeline] Pipeline falhou: job={job_id}")
        job = JOBS.get(job_id)
        if job:
            job.update(status="error", progress=0, message=str(exc))
            save_job_to_db(job)