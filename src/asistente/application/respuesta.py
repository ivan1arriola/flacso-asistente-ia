"""Respuesta del asistente: texto más opciones elegibles, neutral al canal.

No conoce límites ni formatos de ningún medio. Cómo se muestran las opciones (respuestas
rápidas, botones, carrusel, texto) lo decide la estrategia de cada canal, en
`presentacion.py`. Elegir una opción equivale a que la persona escriba su `valor`: no hay
un camino aparte para los botones.
"""

from dataclasses import dataclass, field


def recortar(texto: str, limite: int) -> str:
    """Acorta a `limite` caracteres sin cortar la última palabra."""
    texto = " ".join(texto.split())
    if len(texto) <= limite:
        return texto
    corte = texto[: limite - 1]
    if " " in corte and texto[limite - 1] != " ":
        corte = corte.rsplit(" ", 1)[0]
    return corte.rstrip(" ,.;:") + "…"


@dataclass(frozen=True)
class Opcion:
    titulo: str  # nombre completo de la opción
    valor: str = ""  # lo que «dice» la persona al elegirla; vacío = el título
    url: str = ""  # si hay URL es un botón de enlace: no envía nada al asistente
    detalle: str = ""  # subtítulo; si alguna opción lo tiene, se prefiere una lista
    corto: str = ""  # nombre para botones chicos; vacío = el título recortado
    plantilla: str = ""
    parametros: dict[str, str | bool] = field(default_factory=dict, hash=False)

    @property
    def es_enlace(self) -> bool:
        return bool(self.url)

    @property
    def texto_al_elegir(self) -> str:
        return self.valor or self.titulo


@dataclass(frozen=True)
class Respuesta:
    texto: str
    opciones: tuple[Opcion, ...] = ()
