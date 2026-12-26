import asyncio
import json
import re
import shutil
import time
import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    HTTPException,
    Depends,
    BackgroundTasks,
    Request,
    UploadFile,
    File
)

from fastapi.responses import FileResponse

from video.downloader import youtube_downloader
from video.uploader import save_uploaded_file

from config import Config, JOB_RETENTION_HOURS, ALLOWED_FORMATS, QUALITY_BY_PLAN, ALLOWED_VIDEO_MIMETYPES, MAX_UPLOAD_SIZE_MB_BY_PLAN, MAX_SOURCE_DURATION_BY_PLAN

from jobs.store import (
    JOBS,
    get_job,
    load_job_from_db,
    save_job_to_db,
    update_job_status_atomic,
)

from auth.dependencies import (
    get_current_user_required,
    get_current_user_optional,
)

from db.database import get_db

from utils.text import slugify_filename

from video.pipeline import process_video_pipeline

from video.subtitles import burn_subtitles

from video.models import ProcessRequest, ExportRequest, PreferencesRequest

from billing.credits import (
    check_and_debit_credits,
    calculate_credit_cost,
)
from system.get_info import resolve_quality_from_resolution, extract_local_video_info
from billing.exceptions import InsufficientCreditsError

import logging


router = APIRouter(
    prefix="/api/jobs",
    tags=["jobs"]
)

logger = logging.getLogger(__name__)


# ================================================================
# CRIAR JOB / PROCESSAR VÍDEO
# ================================================================

@router.post("/analyze")
async def api_analyze_video(req: ProcessRequest, request: Request):
    """
    ANALISA O VÍDEO - SÓ METADADOS, NÃO BAIXA!
    """
    user = get_current_user_optional(request)
    user_id = user["id"] if user else None
    user_plan = user["plan"] if user else "free"

    # ============================================================
    # BUSCA METADADOS (SEM BAIXAR)
    # ============================================================

    prefetched_info = await asyncio.get_event_loop().run_in_executor(
        None,
        youtube_downloader.get_info,
        req.youtube_url
    )

    if not prefetched_info:
        raise HTTPException(400, "Não foi possível obter as informações do vídeo.")

    duration = prefetched_info.get("duration", 0)

    if not duration:
        raise HTTPException(400, "Não foi possível obter a duração do vídeo.")

    max_duration = 1800 if user_plan == "free" else 3600

    if duration > max_duration:
        raise HTTPException(
            status_code=400,
            detail=f"Vídeo muito longo. O limite para o plano {user_plan} é de {max_duration // 60} minutos."
        )

    # ============================================================
    # DEBITA CRÉDITOS (SE AUTENTICADO)
    # ============================================================

    credit_cost = None
    debit_result = None

    if user_id:
        credit_cost = calculate_credit_cost(duration)

        try:
            debit_result = check_and_debit_credits(user_id, credit_cost)
        except InsufficientCreditsError as exc:
            raise HTTPException(402, str(exc))

    # ============================================================
    # CRIA JOB (SEM BAIXAR)
    # ============================================================

    job_id = str(uuid.uuid4())
    now = time.time()

    job_data = {
        "id": job_id,
        "status": "analyzing",
        "progress": 10,
        "message": "Vídeo analisado. Escolha as opções para continuar.",

        "url": req.youtube_url,

        "video_title": prefetched_info.get("title"),
        "video_description": prefetched_info.get("description", ""),
        "video_duration": prefetched_info.get("duration", 0),
        "thumbnail": prefetched_info.get("thumbnail", ""),

        "video_path": None,
        "video_quality": 720 if user_plan == "free" else 1440,
        "video_format": "16:9",
        "video_downloaded": False,

        "processing_mode": None,
        "output_format": None,

        "shorts": [],

        "created_at": now,
        "expires_at": now + JOB_RETENTION_HOURS * 3600,

        "user_id": user_id,
        "credit_cost": credit_cost,
    }

    JOBS[job_id] = job_data
    save_job_to_db(job_data)

    # ============================================================
    # RESPOSTA (NÃO INICIA DOWNLOAD)
    # ============================================================

    response = {
        "job_id": job_id,
        "status": "analyzing",
        "authenticated": bool(user_id),
        "video_title": prefetched_info.get("title"),
        "video_description": prefetched_info.get("description", ""),
        "video_duration": prefetched_info.get("duration", 0),
        "thumbnail": prefetched_info.get("thumbnail", ""),
        "video_quality": 720 if user_plan == "free" else 1440,
        "message": "Vídeo analisado. Configure as opções e clique em 'Criar com IA' ou 'Editar Manual'.",
    }

    if user_id:
        response["credits_charged"] = credit_cost
        response["credits_balance"] = debit_result["balance"] if debit_result else None

    return response

@router.post("/analyze-upload")
async def api_analyze_upload(
    request: Request,
    file: UploadFile = File(...),
):
    user = get_current_user_optional(request)
    user_id = user["id"] if user else None
    user_plan = user["plan"] if user else "free"

    # ============================================================
    # GATE DE PLANO
    # ============================================================

    if user_plan == "free":
        raise HTTPException(403, "Upload de vídeos é exclusivo para planos com assinatura ativa.")

    # ============================================================
    # VALIDAÇÃO DE MIMETYPE
    # ============================================================

    if file.content_type not in ALLOWED_VIDEO_MIMETYPES:
        raise HTTPException(400, "Formato de arquivo não suportado.")

    # ============================================================
    # SALVA O ARQUIVO (streaming, com limite por plano)
    # ============================================================

    job_id = str(uuid.uuid4())

    max_size_mb = MAX_UPLOAD_SIZE_MB_BY_PLAN.get(user_plan, 0)
    max_size_bytes = max_size_mb * 1024 * 1024

    try:
        video_path = await save_uploaded_file(file, job_id, max_size_bytes)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    # ============================================================
    # EXTRAI METADADOS COM FFPROBE
    # ============================================================

    info = await asyncio.get_event_loop().run_in_executor(
        None, extract_local_video_info, video_path
    )

    if not info:
        video_path.unlink(missing_ok=True)
        raise HTTPException(400, "Não foi possível ler as informações do vídeo enviado.")

    duration = info.get("duration") or 0

    if not duration:
        video_path.unlink(missing_ok=True)
        raise HTTPException(400, "Não foi possível obter a duração do vídeo.")

    max_duration = MAX_SOURCE_DURATION_BY_PLAN.get(user_plan, MAX_SOURCE_DURATION_BY_PLAN["free"])

    if duration > max_duration:
        video_path.unlink(missing_ok=True)
        raise HTTPException(
            400,
            f"Vídeo muito longo. O limite para o plano {user_plan} é de {max_duration // 60} minutos."
        )

    detected_quality = resolve_quality_from_resolution(info.get("width"), info.get("height"))

    # ============================================================
    # DEBITA CRÉDITOS
    # ============================================================

    credit_cost = calculate_credit_cost(duration)

    try:
        debit_result = check_and_debit_credits(user_id, credit_cost)
    except InsufficientCreditsError as exc:
        video_path.unlink(missing_ok=True)
        raise HTTPException(402, str(exc))

    # ============================================================
    # CRIA JOB
    # ============================================================

    now = time.time()

    job_data = {
        "id": job_id,
        "status": "analyzing",
        "progress": 10,
        "message": "Vídeo enviado e analisado. Escolha as opções para continuar.",

        "source": "upload",
        "url": None,

        "video_title": info.get("title") or Path(file.filename or "Vídeo").stem,
        "video_description": "",
        "video_duration": duration,
        "thumbnail": info.get("thumbnail", ""),

        "video_path": str(video_path),
        "video_quality": detected_quality,
        "video_format": "16:9",
        "video_downloaded": True,

        "processing_mode": None,
        "output_format": None,

        "shorts": [],

        "created_at": now,
        "expires_at": now + JOB_RETENTION_HOURS * 3600,

        "user_id": user_id,
        "credit_cost": credit_cost,
    }

    JOBS[job_id] = job_data
    save_job_to_db(job_data)

    # ============================================================
    # RESPOSTA
    # ============================================================

    return {
        "job_id": job_id,
        "status": "analyzing",
        "authenticated": True,
        "video_title": job_data["video_title"],
        "video_description": "",
        "video_duration": duration,
        "thumbnail": job_data["thumbnail"],
        "video_quality": detected_quality,
        "quality_locked": True,
        "credits_charged": credit_cost,
        "credits_balance": debit_result["balance"] if debit_result else None,
        "message": "Vídeo enviado e analisado. Configure as opções e clique em 'Criar com IA' ou 'Editar Manual'.",
    }

@router.post("/{job_id}/preferences")
async def api_set_preferences(
    job_id: str,
    req: PreferencesRequest,
    request: Request
):
    user = get_current_user_optional(request)

    user_id = user["id"] if user else None
    user_plan = user["plan"] if user else "free"

    job = get_job(job_id, user_id)

    if not job:
        raise HTTPException(
            404,
            "Job não encontrado."
        )

    if job.get("status") != "analyzing":
        raise HTTPException(
            409,
            "Job não está mais aceitando alteração de preferências."
        )

    allowed_formats = ALLOWED_FORMATS

    if req.output_format not in allowed_formats:
        raise HTTPException(
            400,
            f"Formato {req.output_format} não é suportado."
        )

    # ==========================================
    # QUALIDADE POR PLANO
    # ==========================================

    if job.get("source") == "upload":
        # quality já foi fixada no /analyze-upload, não deixa o usuário mudar
        pass

    if user_plan == "free":
        # Free só pode usar 720p
        allowed_qualities = [QUALITY_BY_PLAN["free"]]
    else:
        # Qualquer plano ativo pode escolher
        # 720p, 1080p ou 1440p
        allowed_qualities = QUALITY_BY_PLAN["signed_plan"]

    if req.video_quality not in allowed_qualities:
        raise HTTPException(
            403,
            f"Qualidade {req.video_quality}p não disponível no seu plano."
        )

    # ==========================================
    # SALVA AS PREFERÊNCIAS
    # ==========================================

    job["processing_mode"] = req.processing_mode
    job["output_format"] = req.output_format
    job["video_quality"] = req.video_quality
    job["duration_min"] = req.duration_min
    job["duration_max"] = req.duration_max

    # ==========================================
    # JOB PRONTO PARA PROCESSAMENTO
    # ==========================================

    job["status"] = "ready"
    job["progress"] = 100
    job["message"] = (
        "Preferências confirmadas. "
        "Pronto para iniciar o processamento."
    )

    # ==========================================
    # PERSISTE NO BANCO
    # ==========================================

    save_job_to_db(job)

    return {
        "success": True,
        "job_id": job_id,
        "status": "ready",
        "message": (
            "Preferências confirmadas. "
            "Pronto para iniciar o processamento."
        )
    }

@router.post("/process")
async def api_process(
    req: ProcessRequest,
    bg: BackgroundTasks,
    request: Request
):
    print("\n========== PROCESS DEBUG ==========")
    print("[PROCESS] Endpoint chamado")
    print(f"[PROCESS] job_id recebido: {req.job_id}")
    print(f"[PROCESS] youtube_url: {req.youtube_url}")

    user = get_current_user_optional(request)

    print(f"[PROCESS] user: {user}")

    user_id = user["id"] if user else None
    user_plan = user["plan"] if user else "free"

    print(f"[PROCESS] user_id: {user_id}")
    print(f"[PROCESS] user_plan: {user_plan}")

    # ==========================================
    # BUSCA JOB
    # ==========================================

    job = get_job(req.job_id, user_id)

    print(f"[PROCESS] job encontrado: {job is not None}")

    if not job:
        print("[PROCESS] ❌ JOB NÃO ENCONTRADO")
        raise HTTPException(
            404,
            "Job não encontrado."
        )

    print(f"[PROCESS] status atual: {job.get('status')}")
    print(f"[PROCESS] processing_mode: {job.get('processing_mode')}")
    print(f"[PROCESS] output_format: {job.get('output_format')}")
    print(f"[PROCESS] video_quality: {job.get('video_quality')}")
    print(f"[PROCESS] duration: {job.get('duration_min')}-{job.get('duration_max')}")
    print(f"[PROCESS] user_id do job: {job.get('user_id')}")

    # ==========================================
    # VALIDA PREFERÊNCIAS
    # ==========================================

    if (
        not job.get("processing_mode")
        or not job.get("output_format")
        or job.get("duration_min") is None
        or job.get("duration_max") is None
    ):
        print("[PROCESS] ❌ Preferências não configuradas")

        raise HTTPException(
            400,
            "Confirme suas preferências antes de iniciar o processamento."
        )

    # ==========================================
    # UPDATE ATÔMICO
    # ready → queued
    # ==========================================

    print("[PROCESS] Tentando transição: ready → queued")

    updated = update_job_status_atomic(
        req.job_id,
        user_id,
        expected_statuses=("ready",),
        new_status="queued",
        progress=0,
        message="Iniciando processamento...",
    )

    print(f"[PROCESS] Resultado update atômico: {updated}")

    if not updated:
        print("[PROCESS] ❌ UPDATE ATÔMICO FALHOU")

        raise HTTPException(
            409,
            "O job não está disponível para processamento. "
            "Ele precisa estar no estado 'ready'."
        )

    # ==========================================
    # SINCRONIZA MEMÓRIA
    # ==========================================

    job["status"] = "queued"
    job["progress"] = 0
    job["message"] = "Iniciando processamento..."

    print("[PROCESS] ✅ Job atualizado em memória")
    print(f"[PROCESS] Novo status: {job.get('status')}")
    print(f"[PROCESS] Novo progress: {job.get('progress')}")
    print(f"[PROCESS] Nova mensagem: {job.get('message')}")

    # ==========================================
    # INFORMAÇÕES PRÉ-BUSCADAS
    # ==========================================

    prefetched_info = {
        "title": job.get("video_title"),
        "description": job.get("video_description"),
        "duration": job.get("video_duration"),
        "thumbnail": job.get("thumbnail"),
    }

    print("[PROCESS] Informações pré-buscadas:")
    print(f"[PROCESS] title: {prefetched_info['title']}")
    print(f"[PROCESS] duration: {prefetched_info['duration']}")
    print(f"[PROCESS] thumbnail: {prefetched_info['thumbnail']}")

    # ==========================================
    # BACKGROUND TASK
    # ==========================================

    print("[PROCESS] Adicionando process_video_pipeline ao BackgroundTasks")

    bg.add_task(
        process_video_pipeline,
        job_id=req.job_id,
        url=job["url"],
        video_path=job.get("video_path"),
        output_format=job.get("output_format"),
        quality=job.get("video_quality"),
        processing_mode=job.get("processing_mode"),
        prefetched_info=prefetched_info,
        user_plan=user_plan,
        duration_min=job.get("duration_min"),
        duration_max=job.get("duration_max"),
    )

    print("[PROCESS] ✅ Background task adicionada")
    print("[PROCESS] Retornando resposta 200")
    print("===================================\n")

    return {
        "success": True,
        "job_id": req.job_id,
        "status": "queued",
        "message": "Processamento iniciado."
    }


@router.get("/status/{job_id}")
async def api_status(
    job_id: str,
    request: Request
):
    user = get_current_user_optional(request)
    user_id = user["id"] if user else None

    job = get_job(
        job_id,
        user_id
    )
    # ==========================================
    # 4. JOB NÃO ENCONTRADO
    # ==========================================

    if not job:
        print("[STATUS] ❌ JOB NÃO ENCONTRADO")
        print("========================================")
        print("=========== STATUS DEBUG END ===========")
        print("========================================")
        print("\n")

        raise HTTPException(
            404,
            "Job não encontrado"
        )

    return job

# ================================================================
# VÍDEO COMPLETO PARA A DASHBOARD
# ================================================================

@router.get("/{job_id}/video")
async def api_video(
    job_id: str,
    user=Depends(get_current_user_required)
):

    job = load_job_from_db(
        job_id,
        user["id"]
    )

    # Caso ainda esteja apenas na memória
    if not job:
        job = get_job(
            job_id,
            user["id"]
        )

    if not job:
        raise HTTPException(
            404,
            "Vídeo não encontrado"
        )

    if not job.get("video_downloaded"):
        raise HTTPException(
            404,
            "O vídeo ainda não está disponível."
        )

    video_path = job.get("video_path")

    if not video_path:
        raise HTTPException(
            404,
            "Caminho do vídeo não encontrado."
        )

    source_path = Config.OUTPUT_DIR / job_id

    # Segurança: procura o arquivo dentro da pasta do job.
    path = None

    candidate = source_path / "source.mp4"

    if candidate.exists():
        path = candidate

    else:
        for ext in (
            "mp4",
            "mkv",
            "webm",
            "mov"
        ):
            candidate = source_path / f"source.{ext}"

            if candidate.exists():
                path = candidate
                break

    if not path:
        raise HTTPException(
            404,
            "Arquivo original não encontrado."
        )

    media_type = "video/mp4"

    if path.suffix.lower() == ".webm":
        media_type = "video/webm"

    elif path.suffix.lower() == ".mkv":
        media_type = "video/x-matroska"

    elif path.suffix.lower() == ".mov":
        media_type = "video/quicktime"

    return FileResponse(
        str(path),
        media_type=media_type,
        headers={
            "Accept-Ranges": "bytes"
        }
    )

# ================================================================
# PREVIEW
# ================================================================

@router.get("/preview/{job_id}/{index}")
async def api_preview(
    job_id: str,
    index: int
):

    path = (
        Config.OUTPUT_DIR /
        job_id /
        f"preview_{index:02d}.mp4"
    )

    if not path.exists():
        raise HTTPException(
            404,
            "Preview não encontrado"
        )

    return FileResponse(
        str(path),
        media_type="video/mp4",
        headers={
            "Accept-Ranges": "bytes"
        }
    )

# ================================================================
# EXPORT
# ================================================================

@router.post("/{job_id}/export")
async def api_export(
    req: ExportRequest,
    request: Request
):

    user = get_current_user_optional(request)

    job = get_job(
        req.job_id,
        user["id"] if user else None
    )

    if not job:
        raise HTTPException(
            404,
            "Job não encontrado"
        )

    if req.short_index >= len(
        job.get("shorts", [])
    ):
        raise HTTPException(
            400,
            "Índice inválido"
        )

    export_id = str(uuid.uuid4())[:8]

    short = job["shorts"][req.short_index]

    preview_path = (
        Config.OUTPUT_DIR /
        req.job_id /
        f"preview_{req.short_index:02d}.mp4"
    )

    out_path = (
        Config.OUTPUT_DIR /
        req.job_id /
        f"short_{req.short_index:02d}_{export_id}.mp4"
    )

    if req.with_subtitles and req.subtitle_config:

        segs = short.get(
            "segments",
            [{
                "start": short["start"],
                "end": short["end"],
                "text": short["text"]
            }]
        )

        ok = await asyncio.get_event_loop().run_in_executor(
            None,
            burn_subtitles,
            preview_path,
            out_path,
            segs,
            req.subtitle_config,
        )

        if not ok:
            shutil.copy(
                preview_path,
                out_path
            )

    else:
        shutil.copy(
            preview_path,
            out_path
        )

    slug = slugify_filename(
        short.get("text", "")
    )

    download_filename = (
        f"{slug}_{req.short_index + 1}.mp4"
    )

    return FileResponse(
        str(out_path),
        media_type="video/mp4",
        filename=download_filename,
        headers={
            "Content-Disposition":
                f'attachment; filename="{download_filename}"'
        }
    )


# ================================================================
# LISTAR JOBS
# ================================================================

@router.get("")
async def api_list_jobs(
    user=Depends(get_current_user_required)
):

    now = time.time()

    with get_db() as conn:

        rows = conn.execute(
            """
            SELECT
                id,
                youtube_url,
                status,

                video_title,
                video_description,
                video_duration,
                thumbnail,

                video_path,
                video_quality,
                video_format,
                video_downloaded,

                created_at,
                expires_at,

                shorts_json

            FROM jobs

            WHERE user_id = ?
              AND expires_at > ?

            ORDER BY created_at DESC
            """,
            (
                user["id"],
                now
            )
        ).fetchall()

    jobs = []

    for r in rows:

        shorts = json.loads(
            r["shorts_json"] or "[]"
        )

        jobs.append({

            "id": r["id"],

            "youtube_url": r["youtube_url"],

            "status": r["status"],

            "video_title": r["video_title"],
            "video_description": r["video_description"],
            "video_duration": r["video_duration"],
            "thumbnail": r["thumbnail"],

            "video_quality": r["video_quality"],
            "video_format": r["video_format"],
            "video_downloaded": bool(
                r["video_downloaded"]
            ),

            "video_url": (
                f"/api/jobs/{r['id']}/video"
                if r["video_downloaded"]
                else None
            ),

            "created_at": r["created_at"],
            "expires_at": r["expires_at"],

            "shorts_count": len(shorts),

            "expires_in_hours": round(
                max(
                    0,
                    r["expires_at"] - now
                ) / 3600,
                1
            ),
        })

    return {
        "jobs": jobs
    }


# ================================================================
# OBTER JOB
# ================================================================

@router.get("/{job_id}")
async def api_get_job(
    job_id: str,
    user=Depends(get_current_user_required)
):

    job = load_job_from_db(
        job_id,
        user["id"]
    )

    if not job:

        job = get_job(
            job_id,
            user["id"]
        )

    if not job:
        raise HTTPException(
            404,
            "Job não encontrado ou não pertence a você"
        )

    return job


# ================================================================
# DOWNLOAD DO VÍDEO ORIGINAL
# ================================================================

@router.get("/{job_id}/download")
async def api_download_source(
    job_id: str,
    user=Depends(get_current_user_required)
):

    if user["plan"] == "free":

        raise HTTPException(
            403,
            "Baixar o vídeo completo é um recurso exclusivo "
            "para assinantes Starter ou superior."
        )

    job = load_job_from_db(
        job_id,
        user["id"]
    )

    if not job:
        raise HTTPException(
            404,
            "Vídeo não encontrado"
        )

    job_dir = (
        Config.OUTPUT_DIR /
        job_id
    )

    source_path = None

    for ext in (
        "mp4",
        "mkv",
        "webm",
        "mov"
    ):

        p = job_dir / f"source.{ext}"

        if p.exists():
            source_path = p
            break

    if not source_path:

        raise HTTPException(
            404,
            "Arquivo original não encontrado "
            "(pode já ter sido limpo pela rotina de retenção)"
        )

    title = (
        job.get("video_title")
        or "video"
    ).strip()

    safe_title = re.sub(
        r"[^a-zA-Z0-9_\- ]",
        "",
        title
    )[:60].strip().replace(
        " ",
        "_"
    ) or "video"

    filename = (
        f"{safe_title}{source_path.suffix}"
    )

    return FileResponse(
        str(source_path),
        media_type="video/mp4",
        filename=filename,
        headers={
            "Content-Disposition":
                f'attachment; filename="{filename}"'
        }
    )


# ================================================================
# CONFIGURAR QUALIDADE DO VÍDEO
# ================================================================

@router.post("/{job_id}/quality")
async def api_set_quality(
    job_id: str,
    quality: int,
    user=Depends(get_current_user_required)
):

    # ------------------------------------------------------------
    # Busca o job pertencente ao usuário
    # ------------------------------------------------------------

    job = load_job_from_db(
        job_id,
        user["id"]
    )

    if not job:
        job = get_job(
            job_id,
            user["id"]
        )

    if not job:
        raise HTTPException(
            404,
            "Vídeo não encontrado."
        )

    # ------------------------------------------------------------
    # Vídeo precisa estar pronto
    # ------------------------------------------------------------

    if job.get("status") != "ready":
        raise HTTPException(
            400,
            "O vídeo ainda não está pronto para alteração."
        )

    # ------------------------------------------------------------
    # Qualidades permitidas
    # ------------------------------------------------------------

    allowed_qualities = {
        720,
        1440,
    }

    if quality not in allowed_qualities:
        raise HTTPException(
            400,
            "Qualidade inválida. Escolha 720p ou 1440p."
        )

    # ------------------------------------------------------------
    # Verifica permissão do plano
    # ------------------------------------------------------------

    if quality == 1440 and user["plan"] == "free":
        raise HTTPException(
            403,
            "A qualidade 1440p está disponível apenas "
            "para assinantes Starter ou superior."
        )

    current_quality = job.get("video_quality") or 720

    # ------------------------------------------------------------
    # Já está nessa qualidade
    # ------------------------------------------------------------

    if current_quality == quality:

        return {
            "success": True,
            "requires_download": False,
            "quality": quality,
            "message": (
                f"O vídeo já está disponível em {quality}p."
            ),
        }

    # ------------------------------------------------------------
    # Solicita confirmação
    # ------------------------------------------------------------

    return {
        "success": True,
        "requires_download": True,
        "quality": quality,
        "current_quality": current_quality,
        "message": (
            f"Deseja baixar novamente o vídeo em {quality}p?"
        ),
    }


# ================================================================
# CONFIRMAR DOWNLOAD EM NOVA QUALIDADE
# ================================================================

@router.post("/{job_id}/quality/confirm")
async def api_confirm_quality(
    job_id: str,
    quality: int,
    bg: BackgroundTasks,
    user=Depends(get_current_user_required)
):

    # ------------------------------------------------------------
    # Busca job
    # ------------------------------------------------------------

    job = load_job_from_db(
        job_id,
        user["id"]
    )

    if not job:
        job = get_job(
            job_id,
            user["id"]
        )

    if not job:
        raise HTTPException(
            404,
            "Vídeo não encontrado."
        )

    # ------------------------------------------------------------
    # Validação
    # ------------------------------------------------------------

    if quality not in (720, 1440):
        raise HTTPException(
            400,
            "Qualidade inválida."
        )

    # ------------------------------------------------------------
    # Permissão
    # ------------------------------------------------------------

    if quality == 1440 and user["plan"] == "free":
        raise HTTPException(
            403,
            "A qualidade 1440p está disponível apenas "
            "para assinantes Starter ou superior."
        )

    # ------------------------------------------------------------
    # Não permite dois downloads simultâneos
    # ------------------------------------------------------------

    if job.get("status") == "downloading":
        raise HTTPException(
            409,
            "O vídeo já está sendo baixado."
        )

    # ------------------------------------------------------------
    # Atualiza job
    # ------------------------------------------------------------

    job["status"] = "downloading"
    job["progress"] = 0
    job["message"] = (
        f"Baixando vídeo em {quality}p..."
    )

    job["video_quality"] = quality
    job["video_downloaded"] = False

    save_job_to_db(job)

    # ------------------------------------------------------------
    # Inicia download em background
    # ------------------------------------------------------------

    bg.add_task(
        youtube_downloader.download_quality,
        job["url"],
        Config.OUTPUT_DIR / job_id,
        quality
    )

    return {
        "success": True,
        "job_id": job_id,
        "quality": quality,
        "status": "downloading",
        "message": (
            f"Download do vídeo em {quality}p iniciado."
        ),
    }


# ================================================================
# CONFIGURAR FORMATO DE SAÍDA
# ================================================================

@router.post("/{job_id}/format")
async def api_set_format(
    job_id: str,
    output_format: str,
    user=Depends(get_current_user_required)
):

    # ------------------------------------------------------------
    # Busca job
    # ------------------------------------------------------------

    job = load_job_from_db(
        job_id,
        user["id"]
    )

    if not job:
        job = get_job(
            job_id,
            user["id"]
        )

    if not job:
        raise HTTPException(
            404,
            "Vídeo não encontrado."
        )

    # ------------------------------------------------------------
    # Vídeo precisa estar pronto
    # ------------------------------------------------------------

    if job.get("status") != "ready":
        raise HTTPException(
            400,
            "O vídeo ainda não está pronto."
        )

    # ------------------------------------------------------------
    # Salva configuração
    # ------------------------------------------------------------

    job["output_format"] = output_format

    save_job_to_db(job)

    return {
        "success": True,
        "job_id": job_id,
        "output_format": output_format,
        "message": (
            f"Formato de saída definido como {output_format}."
        ),
    }


# ================================================================
# CRIAÇÃO MANUAL
# ================================================================

@router.post("/{job_id}/create/manual")
async def api_create_manual(
    job_id: str,
    output_format: str,
    user=Depends(get_current_user_required)
):

    job = load_job_from_db(
        job_id,
        user["id"]
    )

    if not job:
        job = get_job(
            job_id,
            user["id"]
        )

    if not job:
        raise HTTPException(
            404,
            "Vídeo não encontrado."
        )

    if job.get("status") != "ready":
        raise HTTPException(
            400,
            "O vídeo ainda não está pronto."
        )

    allowed_formats = {
        "9:16",
        "1:1",
        "16:9",
    }

    if output_format not in allowed_formats:
        raise HTTPException(
            400,
            "Formato inválido."
        )

    job["processing_mode"] = "manual"
    job["output_format"] = output_format

    save_job_to_db(job)

    return {
        "success": True,
        "job_id": job_id,
        "mode": "manual",
        "output_format": output_format,
        "status": "ready",
        "message": (
            "Modo de edição manual selecionado."
        ),
    }


# ================================================================
# CRIAÇÃO COM IA
# ================================================================

@router.post("/{job_id}/create/ai")
async def api_create_ai(
    job_id: str,
    output_format: str,
    bg: BackgroundTasks,
    user=Depends(get_current_user_required)
):

    job = load_job_from_db(
        job_id,
        user["id"]
    )

    if not job:
        job = get_job(
            job_id,
            user["id"]
        )

    if not job:
        raise HTTPException(
            404,
            "Vídeo não encontrado."
        )

    # ------------------------------------------------------------
    # Vídeo precisa estar pronto
    # ------------------------------------------------------------

    if job.get("status") != "ready":
        raise HTTPException(
            400,
            "O vídeo ainda não está pronto."
        )

    # ------------------------------------------------------------
    # Formato
    # ------------------------------------------------------------

    allowed_formats = {
        "9:16",
        "1:1",
        "16:9",
    }

    if output_format not in allowed_formats:
        raise HTTPException(
            400,
            "Formato inválido."
        )

    # ------------------------------------------------------------
    # Atualiza job
    # ------------------------------------------------------------

    job["processing_mode"] = "ai"
    job["output_format"] = output_format
    job["status"] = "processing"
    job["progress"] = 0
    job["message"] = (
        "Preparando criação automática com IA..."
    )

    save_job_to_db(job)

    # ------------------------------------------------------------
    # IMPORTANTE:
    # Aqui posteriormente vamos chamar o pipeline de IA.
    #
    # Exemplo futuro:
    #
    # bg.add_task(
    #     process_ai_shorts,
    #     job_id,
    #     output_format = job.get("output_format", "9:16")
    # )
    # ------------------------------------------------------------

    return {
        "success": True,
        "job_id": job_id,
        "mode": "ai",
        "output_format": output_format,
        "status": "processing",
        "message": (
            "Criação automática com IA iniciada."
        ),
    }


# ================================================================
# DELETE JOB
# ================================================================

@router.delete("/{job_id}")
async def api_delete_job(
    job_id: str,
    user=Depends(get_current_user_required)
):

    with get_db() as conn:

        row = conn.execute(
            """
            SELECT id
            FROM jobs
            WHERE id = ?
              AND user_id = ?
            """,
            (
                job_id,
                user["id"]
            )
        ).fetchone()

        if not row:
            raise HTTPException(
                404,
                "Vídeo não encontrado"
            )

        conn.execute(
            "DELETE FROM jobs WHERE id = ?",
            (job_id,)
        )

    JOBS.pop(
        job_id,
        None
    )

    shutil.rmtree(
        Config.OUTPUT_DIR / job_id,
        ignore_errors=True
    )

    logger.info(
        f"[jobs] Vídeo excluído pelo usuário "
        f"{user['email']}: {job_id}"
    )

    return {
        "deleted": True
    }