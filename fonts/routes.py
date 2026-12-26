# fonts/routes.py
import re
from pathlib import Path
from fastapi import APIRouter, HTTPException, UploadFile, File, Depends

from config import Config, BUILTIN_FONTS
from auth.dependencies import get_current_user_required
import logging

router = APIRouter(prefix="/api/fonts", tags=["fonts"])
logger = logging.getLogger(__name__)

BUILTIN_FONTS = [
    "Arial-Bold", "Impact", "Helvetica-Bold", "Georgia-Bold", "Verdana-Bold",
    "Montserrat-Bold", "Montserrat-ExtraBold", "Poppins-Bold", "Poppins-ExtraBold",
    "Oswald-Bold", "Roboto-Bold", "Open Sans Bold", "Bebas Neue", "Anton",
    "Inter-Bold", "Nunito-ExtraBold", "Raleway-ExtraBold",
    "DejaVu Sans Bold", "Liberation Sans Bold", "Lilita One", "Caacupe One", "Changa One"
]

@router.get("")
async def api_fonts():
    """Lista fontes built-in sugeridas + fontes customizadas já enviadas."""
    custom = []
    if Config.FONTS_DIR.exists():
        for f in sorted(Config.FONTS_DIR.iterdir()):
            if f.suffix.lower() in (".ttf", ".otf"):
                custom.append(f.stem)
    return {"builtin": BUILTIN_FONTS, "custom": custom}

@router.post("/upload")
async def api_fonts_upload(font: UploadFile = File(...)):
    """
    Recebe um arquivo .ttf/.otf e salva em Config.FONTS_DIR. O nome do
    arquivo (sem extensão) vira o valor a ser usado em 'font_family'.
    Requer o pacote 'python-multipart' instalado (dependência do FastAPI
    para lidar com upload de arquivos via multipart/form-data).
    """
    ext = Path(font.filename or "").suffix.lower()
    if ext not in (".ttf", ".otf"):
        raise HTTPException(400, "Apenas arquivos .ttf ou .otf são aceitos")

    safe_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", Path(font.filename).stem) or "custom_font"
    dst = Config.FONTS_DIR / f"{safe_name}{ext}"

    content = await font.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(400, "Arquivo de fonte muito grande (máx 10MB)")

    dst.write_bytes(content)
    logger.info(f"[fonts] Nova fonte enviada: {dst.name}")
    return {"success": True, "font_name": safe_name}
