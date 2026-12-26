# utils/text.py
import re
import unicodedata

def _sanitize_subtitle_text(text: str) -> str:
    """
    Normaliza caracteres 'especiais' que costumam faltar em fontes ou
    corromper a renderização no libass (aspas curvas, travessões, reticências
    tipográficas, nbsp). Acentos comuns do português (á é í ó ú ã õ ç, etc.)
    NÃO são tocados — esses fazem parte de qualquer fonte com suporte a
    Latin-1/Latin Extended e são preservados normalmente.
    """
    if not text:
        return text
    replacements = {
        "\u2018": "'", "\u2019": "'",   # aspas simples curvas ' '
        "\u201C": '"', "\u201D": '"',   # aspas duplas curvas " "
        "\u2013": "-", "\u2014": "-",   # travessão curto/longo – —
        "\u2026": "...",                # reticências tipográficas …
        "\u00A0": " ",                  # espaço não separável (nbsp)
        "\uFEFF": "",                   # BOM perdido no meio do texto
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text

def slugify_filename(text: str, max_words: int = 5, max_len: int = 60) -> str:
    """
    Gera um nome de arquivo a partir das primeiras `max_words` palavras do
    texto da legenda (sem acentos, espaços viram '_', só [A-Za-z0-9]).
    Ex: "Nunca imaginei que funcionaria..." -> "nunca_imaginei_que"
    """
    text = _sanitize_subtitle_text(text or "")
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[A-Za-z0-9]+", ascii_text)[:max_words]
    slug = "_".join(w.lower() for w in words) if words else "short"
    return slug[:max_len] or "short"

