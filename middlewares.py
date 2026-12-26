import time
import random
import threading
from collections import deque

from fastapi import Request
from starlette.responses import JSONResponse

from config import Config
from system.process_manager import process_manager
import logging

logger = logging.getLogger(__name__)

class RateLimiter:
    def __init__(self):
        self._reqs: dict = {}
        self._lock = threading.Lock()

    def _cleanup_if_needed(self):
        now = time.time()
        if now - self._last_cleanup < 300:  # A cada 5 minutos
            return
        self._last_cleanup = now
        with self._lock:
            for ip in list(self._reqs.keys()):
                if not self._reqs[ip] or now - self._reqs[ip][-1] > 7200:  # 2h
                    del self._reqs[ip]
        
    def check(self, ip: str) -> tuple:
        with self._lock:
            now = time.time()

            if ip not in self._reqs:
                self._reqs[ip] = deque()

            while self._reqs[ip] and now - self._reqs[ip][0] > 3600:
                self._reqs[ip].popleft()

            min_c = sum(
                1 for t in self._reqs[ip]
                if now - t < 60
            )

            hour_c = len(self._reqs[ip])

            allowed = (
                min_c < Config.RATE_LIMIT_MINUTE
                and hour_c < Config.RATE_LIMIT_HOUR
            )

            if allowed:
                self._reqs[ip].append(now)

            return allowed, {
                "minute_remaining": max(
                    0,
                    Config.RATE_LIMIT_MINUTE - min_c
                ),
                "hour_remaining": max(
                    0,
                    Config.RATE_LIMIT_HOUR - hour_c
                ),
            }

rate_limiter = RateLimiter()

async def global_middleware(request: Request, call_next):
    start = time.time()
    rid = f"req_{int(start)}_{random.randint(1000, 9999)}"

    if request.url.path.startswith("/api/"):
        ip = (
            request.client.host
            if request.client
            else None
        ) or "unknown"

        allowed, limits = rate_limiter.check(ip)

        if not allowed:
            return JSONResponse(
                {
                    "success": False,
                    "error": "Muitas requisições",
                    "limits": limits,
                },
                status_code=429,
            )

    sys_status = process_manager.status()

    if not sys_status["healthy"]:
        return JSONResponse(
            {
                "success": False,
                "error": "Sistema sobrecarregado",
                "status": sys_status,
            },
            status_code=503,
        )

    response = await call_next(request)

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Request-ID"] = rid

    duration = time.time() - start

    logger.info(
        f"{rid} {request.method} {request.url.path} "
        f"{response.status_code} {duration:.2f}s"
    )

    return response

###def check_terms_accepted(user_id: str) -> bool:
    """Verifica se o usuário aceitou os termos"""
    with get_db() as conn:
        result = conn.execute(
            "SELECT terms_accepted FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()
        
        if not result:
            return False
        
        return bool(result[0])  # 0 -> False, 1 -> True

###@router.middleware("http")
###async def verify_terms(request: Request, call_next):
    # Pula verificação para rotas públicas
    if request.url.path in ["/api/auth/register", "/api/auth/login", "/api/auth/verify"]:
        return await call_next(request)
    
    # Pega user_id do token (assumindo que você tem autenticação)
    user_id = request.state.user_id  # Ajuste conforme sua autenticação
    
    if user_id and not check_terms_accepted(user_id):
        raise HTTPException(
            403,
            "Você precisa aceitar os Termos e Condições para acessar este recurso."
        )
    
    return await call_next(request)