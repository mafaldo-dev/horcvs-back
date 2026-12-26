# video/downloader.py

import re
import time
import hashlib
from pathlib import Path
from typing import Optional

from config import Config, QUALITY_BY_PLAN
from system.cache import SimpleCache
from video.platforms import detect_platform, platform_options

import logging

logger = logging.getLogger(__name__)


class YouTubeDownloader:

    # ==========================================================
    # QUALIDADE POR PLANO
    # ==========================================================

    DEFAULT_QUALITY = 720

    def __init__(self):
        self.cache = SimpleCache()

        self.cookies_path = Config.COOKIES_FILE
        self.cookies_available = self.cookies_path.exists()

        if self.cookies_available:
            logger.info(f"[cookies] Usando cookies: {self.cookies_path}")
        else:
            logger.warning(
                "[cookies] cookies.txt não encontrado — downloads podem falhar. "
                "Exporte os cookies do Firefox e copie para: "
                f"{self.cookies_path}"
            )

    # ==========================================================
    # CONFIGURAÇÕES BASE
    # ==========================================================

    def _base_ydl_opts(self) -> dict:
        """Opções base compartilhadas por download e get_info."""

        opts = {
            "quiet": True,
            "no_warnings": True,

            "retries": 5,
            "fragment_retries": 5,
            "extractor_retries": 3,

            "skip_unavailable_fragments": True,

            "sleep_interval": 2,
            "max_sleep_interval": 5,

            "js_runtimes": {
                "deno": {}
            },

            "remote_components": {
                "ejs:github"
            },

            "http_headers": {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                "Accept": (
                    "text/html,application/xhtml+xml,"
                    "application/xml;q=0.9,*/*;q=0.8"
                ),
                "Accept-Language": (
                    "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7"
                ),
                "Accept-Encoding": "gzip, deflate",
            },
        }

        if self.cookies_available:
            opts["cookiefile"] = str(self.cookies_path)

        return opts

    # ==========================================================
    # UTILITÁRIOS
    # ==========================================================

    def _apply_platform(self, opts: dict, url: str) -> str:
        platform = detect_platform(url)
        if not platform:
            raise ValueError("Link não suportado. Use YouTube, Twitch, Kick ou Zoom.")

        if platform != "youtube":
            opts.pop("http_headers", None)  # não atrapalha a imitação de navegador
            opts.update(platform_options(platform))

        return platform

    @staticmethod
    def clean_url(url: str) -> str:
        """Remove parâmetros de playlist / rádio da URL."""

        url = re.sub(r"[&?]list=[^&]*", "", url)
        url = re.sub(r"[&?]start_radio=[^&]*", "", url)
        url = re.sub(r"[&?]index=[^&]*", "", url)

        return url.rstrip("?&")

    @staticmethod
    def extract_video_id(url: str) -> str:

        patterns = [
            r"(?:youtube\.com/watch\?v=|youtu\.be/)([a-zA-Z0-9_-]{11})",
            r"youtube\.com/embed/([a-zA-Z0-9_-]{11})",
            r"youtube\.com/shorts/([a-zA-Z0-9_-]{11})",
        ]

        for pattern in patterns:
            match = re.search(pattern, url)

            if match:
                return match.group(1)

        return hashlib.md5(url.encode()).hexdigest()[:11]

    @staticmethod
    def quality_for_plan(plan: Optional[str]) -> int:
        """
        Retorna a qualidade máxima permitida pelo plano.

        Free                    -> 720p
        Starter / Enterprise    -> 1440p (bucket "signed_plan")
        """

        plan = (plan or "free").lower().strip()

        if plan == "free":
            return QUALITY_BY_PLAN.get("free", YouTubeDownloader.DEFAULT_QUALITY)

        signed_qualities = QUALITY_BY_PLAN.get(
            "signed_plan", [YouTubeDownloader.DEFAULT_QUALITY]
        )

        return max(signed_qualities)

    def _resolve_path(self, out_dir: Path) -> Optional[Path]:

        for ext in ("mp4", "mkv", "webm", "mov"):

            path = out_dir / f"source.{ext}"

            if path.exists() and path.stat().st_size > 1024:
                return path

        return None

    # ==========================================================
    # DOWNLOAD
    # ==========================================================

    def download(
        self,
        url: str,
        out_dir: Path,
        plan: str = "free",
    ):
        """
        Baixa o vídeo completo de acordo com o plano do usuário.

        Free    -> até 720p
        Starter -> até 1440p
        """

        quality = self.quality_for_plan(plan)

        video_id = self.extract_video_id(url)

        # IMPORTANTE:
        # qualidade faz parte do cache.
        cache_key = f"video_{video_id}_{quality}p"

        out_dir.mkdir(parents=True, exist_ok=True)

        # ======================================================
        # CACHE
        # ======================================================

        cached = self.cache.get(cache_key)

        if cached:

            cached_path = self._resolve_path(out_dir)

            if cached_path:
                logger.info(
                    f"[cache] {video_id} encontrado em {quality}p"
                )

                return cached_path, cached

        # ======================================================
        # URL
        # ======================================================

        clean = self.clean_url(url)

        out_template = str(
            out_dir / "source.%(ext)s"
        )

        ydl_opts = self._base_ydl_opts()

        # ======================================================
        # FORMATO
        # ======================================================
        #
        # Baixa vídeo + áudio separados quando necessário
        # e junta tudo em MP4.
        #
        # A qualidade é determinada pelo plano.
        #
        # ======================================================

        ydl_opts.update({

            "format": (
                f"bestvideo[height<={quality}]"
                f"[vcodec^=avc1]+bestaudio[ext=m4a]"
                f"/bestvideo[height<={quality}]+bestaudio"
                f"/best[height<={quality}]"
            ),

            "merge_output_format": "mp4",

            "outtmpl": out_template,

            "ignoreerrors": False,

            "no_playlist": True,
        })

        try:

            import yt_dlp

            platform = self._apply_platform(ydl_opts, url)

            if platform != "youtube":
                clean = url.strip()
                # "<=?" aceita formatos sem altura informada e mantém o limite do plano
                ydl_opts["format"] = (
                    f"bestvideo[height<=?{quality}]+bestaudio"
                    f"/best[height<=?{quality}]"
                )

            cookies_msg = (
                "com cookies"
                if self.cookies_available
                else "sem cookies"
            )

            logger.info(
                f"[download] Iniciando download: "
                f"{video_id} | plano={plan} | qualidade={quality}p | "
                f"{cookies_msg}"
            )

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:

                info = ydl.extract_info(
                    clean,
                    download=True
                )

                if not info:
                    return None, {
                        "error": "Falha ao obter informações do vídeo."
                    }

                # ==================================================
                # LOCALIZA ARQUIVO
                # ==================================================

                video_path = self._resolve_path(out_dir)

                if not video_path:

                    filename = Path(
                        ydl.prepare_filename(info)
                    )

                    if not filename.exists():
                        filename = filename.with_suffix(".mp4")

                    if filename.exists():
                        video_path = filename

                if not video_path or not video_path.exists():

                    return None, {
                        "error": (
                            "Arquivo não encontrado após o download."
                        )
                    }

                # ==================================================
                # TAMANHO
                # ==================================================

                size_mb = (
                    video_path.stat().st_size
                    / (1024 * 1024)
                )

                if size_mb > Config.MAX_DOWNLOAD_SIZE_MB:

                    video_path.unlink(
                        missing_ok=True
                    )

                    logger.warning(
                        f"[download] Vídeo muito grande: "
                        f"{size_mb:.1f}MB"
                    )

                    return None, {
                        "error": (
                            f"Vídeo muito grande: "
                            f"{size_mb:.1f}MB"
                        )
                    }

                # ==================================================
                # INFORMAÇÕES
                # ==================================================

                video_info = {

                    "id": info.get(
                        "id",
                        video_id
                    ),

                    "title": (info.get(
                        "title"
                    ) or
                        "Sem título")
                    [:120],

                    "description": info.get(
                        "description",
                        ""
                    ),

                    "duration": info.get(
                        "duration",
                        0
                    ),

                    "thumbnail": info.get(
                        "thumbnail",
                        ""
                    ),

                    "quality": quality,

                    "plan": plan,

                    "filesize_mb": round(
                        size_mb,
                        1
                    ),

                    "timestamp": time.time(),
                }

                # ==================================================
                # CACHE
                # ==================================================

                self.cache.set(
                    cache_key,
                    video_info
                )

                logger.info(
                    f"[download] OK: "
                    f"{video_id} | {quality}p | "
                    f"{size_mb:.1f}MB"
                )

                return video_path, video_info

        except Exception as exc:

            msg = str(exc)

            if detect_platform(url) == "youtube" and (
                "Sign in" in msg or "bot" in msg.lower() or "403" in msg
            ):

                hint = (
                    "YouTube exigiu autenticação. "
                    "Exporte cookies do Firefox com a extensão "
                    "'Get cookies.txt LOCALLY' "
                    f"e salve em: {self.cookies_path}"
                )

                logger.error(
                    f"[download] {hint}"
                )

                return None, {
                    "error": hint
                }

            logger.error(
                f"[download] Erro: {msg[:300]}"
            )

            return None, {
                "error": (
                    f"Falha no download: "
                    f"{msg[:200]}"
                )
            }

    # ==========================================================
    # METADADOS
    # ==========================================================

    def get_info(self, url: str) -> dict:
        """
        Busca metadados sem baixar o vídeo.
        """

        try:

            import yt_dlp

            clean = self.clean_url(url)

            ydl_opts = self._base_ydl_opts()

            ydl_opts.update({
                "no_playlist": True,
                "skip_download": True,
            })
            
            if self._apply_platform(ydl_opts, url) != "youtube":
                clean = url.strip()

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:

                info = ydl.extract_info(
                    clean,
                    download=False
                )

                if info:

                    return {

                        "id": info.get(
                            "id",
                            ""
                        ),

                        "title": (info.get(
                            "title") or
                              "Vídeo")
                        [:120],

                        "description": info.get(
                            "description",
                            ""
                        ),

                        "duration": info.get(
                            "duration",
                            0
                        ),

                        "thumbnail": info.get(
                            "thumbnail",
                            ""
                        ),

                    }

        except Exception as exc:

            logger.warning(
                f"[get_info] falhou: "
                f"{str(exc)[:150]}"
            )

        return {}


youtube_downloader = YouTubeDownloader()