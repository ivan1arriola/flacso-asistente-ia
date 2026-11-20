"""Identificadores presentes en enlaces a publicaciones de Instagram."""

import re
from urllib.parse import urlsplit


def codigo_de_publicacion(texto: str, *, solo_enlace: bool = False) -> str:
    if not solo_enlace and re.fullmatch(r"[A-Za-z0-9_-]{5,}", texto):
        return texto
    try:
        url = urlsplit(texto if "://" in texto else f"https://{texto}")
        if url.scheme not in ("http", "https") or url.hostname not in (
            "instagram.com", "www.instagram.com", "m.instagram.com",
        ):
            return ""
    except ValueError:
        return ""
    enlace = re.fullmatch(r"/(?:p|reel|reels|tv)/([A-Za-z0-9_-]{1,64})/?", url.path)
    return enlace.group(1) if enlace else ""
