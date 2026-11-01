"""Conversión defensiva de los valores que entrega WordPress."""

import html
import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

_ETIQUETAS = re.compile(r"<[^>]+>")
_ESPACIOS = re.compile(r"[ \t\r\f\v]+")
_SALTOS = re.compile(r"\n{3,}")


def texto_plano(valor: Any) -> str:
    if not isinstance(valor, str):
        return ""
    con_saltos = re.sub(r"</(p|li|h\d)>|<br\s*/?>", "\n", valor, flags=re.I)
    limpio = html.unescape(_ETIQUETAS.sub("", con_saltos))
    limpio = _ESPACIOS.sub(" ", limpio)
    return _SALTOS.sub("\n\n", "\n".join(l.strip() for l in limpio.split("\n"))).strip()


def entero(valor: Any) -> int | None:
    try:
        return int(valor) if str(valor).strip() != "" else None
    except (TypeError, ValueError):
        return None


def fecha(valor: Any) -> date | None:
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def fecha_hora(valor: Any, zona: ZoneInfo) -> datetime | None:
    try:
        momento = datetime.fromisoformat(str(valor))
    except ValueError:
        return None
    return momento if momento.tzinfo else momento.replace(tzinfo=zona)
