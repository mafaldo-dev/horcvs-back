# config.py
import os
import sys
from pathlib import Path
from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parent / ".env")
# ──────────────────────────────────────────────────────────────────────────────
# DETECÇÃO DO FFMPEG (tem que vir ANTES da classe Config)
# ──────────────────────────────────────────────────────────────────────────────

def find_ffmpeg() -> str:
    import subprocess
    for path in ["ffmpeg", "/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"]:
        try:
            r = subprocess.run([path, "-version"], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=2)
            if r.returncode == 0:
                return path
        except Exception:
            continue
    try:
        cmd = ["where", "ffmpeg"] if sys.platform == "win32" else ["which", "ffmpeg"]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=2)
        if r.returncode == 0:
            return r.stdout.decode(errors="ignore").strip().split("\n")[0]
    except Exception:
        pass
    raise RuntimeError("FFmpeg não encontrado. Instale com: sudo apt install ffmpeg")

try:
    FFMPEG_BINARY = find_ffmpeg()
except Exception as exc:
    print(f"ERRO FATAL: {exc}")
    sys.exit(1)

# ──────────────────────────────────────────────────────────────────────────────
# CLASSE CONFIG (depois do FFMPEG)
# ──────────────────────────────────────────────────────────────────────────────

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", os.urandom(24).hex())

    JWT_SECRET = os.getenv("JWT_SECRET", SECRET_KEY)
    JWT_ALGORITHM = "HS256"
    JWT_EXPIRE_H = 24 * 7

    MAX_DOWNLOAD_SIZE_MB = 2000
    MAX_SHORTS_PER_VIDEO = 20
    MAX_CONCURRENT_PROCS = 3
    DOWNLOAD_TIMEOUT = 300
    PROCESS_TIMEOUT = 200
    SUBTITLE_TIMEOUT = 120

    BASE_DIR = Path(__file__).resolve().parent

    OUTPUT_DIR = BASE_DIR / "outputs"
    DOWNLOAD_DIR = BASE_DIR / "downloads"
    LOGS_DIR = BASE_DIR / "logs"
    FONTS_DIR = BASE_DIR / "fonts"
    COOKIES_FILE = BASE_DIR / "cookies.txt"
    UPLOAD_DIR = BASE_DIR / "uploads"

    RATE_LIMIT_MINUTE = 60
    RATE_LIMIT_HOUR = 600
    CLEANUP_HOURS = 6

    FFMPEG_THREADS = 2
    FFMPEG_PRESET = "fast"
    FFMPEG_BINARY = FFMPEG_BINARY

# ──────────────────────────────────────────────────────────────────────────────
# CRIAÇÃO DOS DIRETÓRIOS (depois da classe Config)
# ──────────────────────────────────────────────────────────────────────────────

for _d in [Config.OUTPUT_DIR, Config.DOWNLOAD_DIR, Config.LOGS_DIR, Config.FONTS_DIR, Config.UPLOAD_DIR]:
    _d.mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURAÇÕES SMTP
# ──────────────────────────────────────────────────────────────────────────────

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER)

## LIMIT FOR THE CODE SENDED
VERIFICATION_CODE_TTL_MIN = 15
## LIMIT FOR PURCHASE RESET CODE
MAX_RESET_CODE_ATTEMPTS = 5
## REACTIVATION ACCOUNT AT MAX 30 DAYS BEFORE DELETE!
REACTIVATION_WINDOW_SECONDS = 30 * 24 * 60 * 60  # 30 dias


# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURAÇÕES DE CRÉDITOS
# ──────────────────────────────────────────────────────────────────────────────

CREDIT_RATE_PER_MINUTE = 1.4
LOW_BALANCE_THRESHOLD = 10
MONTHLY_CREDITS = {"free": 100, "starter": 1200, "enterprise": None}
CREDIT_PACK_PRICE_PER_10 = 5.99
CREDIT_PACK_MIN = 100


# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURAÇÕES DE WATERMARK (AGORA Config JÁ ESTÁ DEFINIDA)
# ──────────────────────────────────────────────────────────────────────────────

WATERMARK_ENABLED = True
WATERMARK_TEXT = "HORCVS CLIPES"
WATERMARK_FONT = str(Config.BASE_DIR / "fonts" / "ChangaOne-Regular.ttf")
WATERMARK_FONTSIZE = 18
WATERMARK_OPACITY = 0.90
WATERMARK_LOGO_PATH = str(Config.BASE_DIR / "assets" / "images" / "logo.png") 
WATERMARK_LOGO_SIZE = 28
WATERMARK_TEXT_WIDTH_ESTIMATE = 125
WATERMARK_GAP = 2
WATERMARK_TOP_Y = 15
WATERMARK_BOTTOM_OFFSET = 40


# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURAÇÕES DE CROP
# ──────────────────────────────────────────────────────────────────────────────

FIT_MODE = "zoom_crop"
CLIP_HEIGHT = 1740
ZOOM_MARGIN = 1.15
FORMAT_ASPECT_RATIO = {
    "9:16": (9, 16),
    "16:9": (16, 9),
    "1:1": (1, 1),
}

MAX_SOURCE_DURATION_BY_PLAN = {
    "free": 1800,
    "signed_plan": 2700,  
}

MAX_UPLOAD_SIZE_MB_BY_PLAN = {
    "free": 0,          # não deveria nem chegar aqui, mas por segurança
    "starter": 500,
    "pro": 2048,
}

## CROP INTELIGENT
SMART_REFRAME = True
SMART_REFRAME_SEGMENT_SECS = 2.0
SMART_REFRAME_SAMPLE_FPS = 3.0
SMART_REFRAME_MIN_SAMPLES = 2
SMART_REFRAME_SMOOTH_WINDOW = 5
SMART_CROP_FORMATS = {"9:16", "1:1"}
JOB_RETENTION_HOURS = 48

# config.py

ALLOWED_VIDEO_MIMETYPES = {
    "video/mp4",
    "video/quicktime",   # .mov
    "video/webm",
    "video/x-matroska",  # .mkv
    "video/x-msvideo",   # .avi
}

# ──────────────────────────────────────────────────────────────────────────────
# DEPENDÊNCIAS DISPONÍVEIS
# ──────────────────────────────────────────────────────────────────────────────

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False

try:
    import cv2
    import mediapipe as mp
    FACE_DETECTION_AVAILABLE = True
except ImportError:
    FACE_DETECTION_AVAILABLE = False

# ──────────────────────────────────────────────────────────────────────────────
# DB PATH
# ──────────────────────────────────────────────────────────────────────────────



UPLOAD_DIR = Config.BASE_DIR / "uploads" / "users" / "photos"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Config.BASE_DIR / "horcvs.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# ──────────────────────────────────────────────────────────────────────────────
# PLANOS
# ──────────────────────────────────────────────────────────────────────────────


PLANS = [
    {
        "id": "free",
        "name": "Free",
        "icon": "free",
        "badge": "GRÁTIS",
        "popular": False,
        "tagline": "Comece a criar seus primeiros Shorts gratuitamente",
        "pitch": "O plano Free é perfeito pra você experimentar a IA do HORCVS CLIPES sem gastar nada.",
        "price": 0,
        "price_formatted": "R$ 0/mês",
        "credits": 100,
        "features": [
            "Geração automática de Shorts com IA",
            "Criação de Shorts através de URL",
            "Formatos 9:16, 1:1 e 16:9",
            "Exportação de até 720p",
            "Marca d'água HORCVS CLIPES",
            "Personalização de legendas",
            "Fontes personalizadas",
            "Cores e estilos customizáveis",
        ],
        "locked_features": [
            "Upload direto de vídeos",
            "IA para vídeos enviados",
        ],
        "cta": "Começar grátis",
    },
    {
        "id": "starter",
        "name": "Starter",
        "icon": "starter",
        "badge": "RECOMENDADO",
        "popular": True,
        "tagline": "Mais liberdade para criar e transformar seus vídeos",
        "pitch": "Se você já vive de criar conteúdo ou posta shorts toda semana, o Starter tira as travas.",
        "price": 169.80,
        "price_formatted": "R$ 169,80/mês",
        "credits": 1200,
        "features": [
            "Geração automática de Shorts com IA",
            "Criação de Shorts através de URL",
            "Upload direto de vídeos",
            "IA para processamento de vídeos enviados",
            "Formatos 9:16, 1:1 e 16:9",
            "Qualidade de exportação superior",
            "Sem marca d'água",
            "Personalização de legendas",
            "Fontes personalizadas",
            "Cores e estilos customizáveis",
            "Edição e personalização dos Shorts",
        ],
        "locked_features": [],
        "cta": "Assinar Starter",
    },
    {
        "id": "enterprise",
        "name": "Enterprise",
        "icon": "enterprise",
        "badge": "PERSONALIZADO",
        "popular": False,
        "tagline": "Soluções personalizadas para empresas e operações maiores",
        "pitch": "Times de conteúdo, agências e criadores com volume alto de produção.",
        "price": None,
        "price_formatted": "Sob consulta",
        "credits": None,
        "features": [
            "Recursos personalizados",
            "Condições comerciais personalizadas",
            "Volume de créditos conforme a operação",
            "Solução adaptada à empresa",
            "Integrações personalizadas",
            "Atendimento comercial dedicado",
            "Configurações específicas para sua operação",
        ],
        "locked_features": [],
        "cta": "Falar com vendas",
    },
]
## UMA LISTA SO DE FORMATOS O QUE VAI DIFERIR E O PLANO
ALLOWED_FORMATS = ["9:16", "1:1", "16:9"]

## DURAÇÃO DOS CLIPES
CLIP_DURATION_BY_FORMAT = {
    "9:16": [
        {"min": 20, "max": 40},
        {"min": 40, "max": 60},
        {"min": 60, "max": 80},
    ],
    "1:1": [
        {"min": 40, "max": 60},
        {"min": 60, "max": 80},
        {"min": 80, "max": 100},
    ],
    "16:9": [
        {"min": 30, "max": 50},
        {"min": 50, "max": 110},
        {"min": 110, "max": 180},
    ],
}

## SEPARADA QUALIDADES PRA PLANO FREE DOS PLANOS!
QUALITY_BY_PLAN = {
    "free": 720,
    "signed_plan": [1440, 1080, 720]
}

# ──────────────────────────────────────────────────────────────────────────────
# FONTES BUILT-IN
# ──────────────────────────────────────────────────────────────────────────────
BUILTIN_FONTS = [
    "Arial-Bold", "Impact", "Helvetica-Bold", "Georgia-Bold", "Verdana-Bold",
    "Montserrat-Bold", "Montserrat-ExtraBold", "Poppins-Bold", "Poppins-ExtraBold",
    "Oswald-Bold", "Roboto-Bold", "Open Sans Bold", "Bebas Neue", "Anton",
    "Inter-Bold", "Nunito-ExtraBold", "Raleway-ExtraBold",
    "DejaVu Sans Bold", "Liberation Sans Bold", "Lilita One", "Caacupe One", "Changa One"
]

HOOK_KEYWORDS = [
    "incrível","surpreendente","segredo","nunca","sempre","agora",
        "importante","mudar","transformar","resultado","melhor","erro",
        "método","revelação","simples","rápido","incredible","secret",
        "never","always","important","change","transform","result","new",
        "novo", "melhor", "diferente", "único", "chocante", "impressionante",
        "fácil", "rápido", "como", "por que", "o que", "segredo", "descoberta",
        "surpresa", "garantido",
        # ── expandido: gatilhos emocionais e de curiosidade em PT ──
        "verdade","mentira","cuidado","atenção","urgente","exclusivo",
        "gratuito","grátis","comprovado","teste","testado","real","realidade",
        "polêmica","revelado","exposto","escondido","proibido","perigoso",
        "impossível","possível","poderoso","viral","tendência","famoso",
        "celebridade","dinheiro","milhão","milionário","rico","pobre",
        "sucesso","fracasso","vencer","perder","ganhar","conquistar",
        "desafio","dificuldade","solução","problema","dica","dicas",
        "truque","truques","hack","hacks","passo a passo","tutorial",
        "aprenda","descubra","conheça","saiba","insano","absurdo",
        "inacreditável","emocionante","engraçado","hilário","triste",
        "chocado","revoltado","furioso","emocionado","surpreso","alerta",
        "aviso","cuidado","perigo","risco","oportunidade","gratuita",
        "definitivo","completo","total","máximo","extremo","radical",
        "exclusiva","limitado","última chance","não perca","imperdível",
        # ── expandido: inglês (útil para conteúdo bilíngue/legendas mistas) ──
        "why","how","what","secret","hack","proven","free","warning",
        "shocking","unbelievable","amazing","insane","crazy","truth","lie",
        "danger","risk","success","fail","win","lose","money","rich",
        "famous","viral","trending","exclusive","limited","ultimate",
]
