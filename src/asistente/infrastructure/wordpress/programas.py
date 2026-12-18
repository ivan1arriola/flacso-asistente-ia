import logging
from typing import Any

from asistente.domain.ports import FuenteNoDisponible
from asistente.domain.programas import (
    Categoria,
    Cohorte,
    Convocatoria,
    Edicion,
    Oferta,
    ResumenPrograma,
    Seminario,
)
from asistente.infrastructure.wordpress import texto
from asistente.infrastructure.wordpress.api import WordPressApi

log = logging.getLogger(__name__)

_CATEGORIAS = {"offer": Categoria.OFERTA, "seminar": Categoria.SEMINARIO}
_MODALIDADES = {
    "virtual": "Virtual",
    "virtual-sincronica": "Virtual con encuentros sincrónicos",
    "presencial": "Presencial",
    "semipresencial": "Semipresencial",
    "hibrida": "Híbrida",
}
_POR_PAGINA = 200  # tope del plugin flacso/v1 (hoy ignora `page`)


def _con_id(filas: Any) -> list[dict[str, Any]]:
    """Las filas utilizables; la malformada (sin id numérico) se descarta y se registra."""
    validas = []
    for fila in filas or []:
        if isinstance(fila, dict) and texto.entero(fila.get("id")) is not None:
            validas.append(fila)
        else:
            log.warning("Ítem de programas malformado descartado")
    return validas


def _publicada(d: dict[str, Any]) -> bool:
    """Sin `estado_publicacion` se toma como publicada, igual que en ofertas y seminarios."""
    return d.get("estado_publicacion", "publish") == "publish"


def _preinscripcion(datos: dict[str, Any]) -> tuple[bool, str]:
    bloque = datos.get("preinscripcion") or {}
    return texto.booleano(bloque.get("abierta")), str(bloque.get("url") or "")


def _modalidad(d: dict[str, Any]) -> str:
    """Etiqueta legible: WordPress guarda claves como `virtual-sincronica`."""
    valor = str(d.get("modalidad") or "")
    return _MODALIDADES.get(valor, valor)


def _cohorte(d: dict[str, Any]) -> Cohorte:
    abierta, url = _preinscripcion(d)
    return Cohorte(
        id=int(d["id"]),
        numero=texto.entero(d.get("numero")) or 0,
        fecha_inicio=texto.fecha(d.get("fecha_inicio")),
        fecha_fin=texto.fecha(d.get("fecha_fin")),
        estado=str(d.get("estado") or ""),
        modalidad=_modalidad(d),
        publicada=_publicada(d),
        preinscripcion_abierta=abierta,
        preinscripcion_url=url or str(d.get("link_preinscripcion") or ""),
    )


def _edicion(d: dict[str, Any]) -> Edicion:
    abierta, url = _preinscripcion(d)
    return Edicion(
        id=int(d["id"]),
        nombre=str(d.get("nombre") or ""),
        anio=texto.entero(d.get("anio")),
        semestre=str(d.get("semestre") or ""),
        fecha_inicio=texto.fecha(d.get("fecha_inicio")),
        fecha_fin=texto.fecha(d.get("fecha_fin")),
        estado=str(d.get("estado") or ""),
        modalidad=_modalidad(d),
        publicada=_publicada(d),
        preinscripcion_abierta=abierta,
        preinscripcion_url=url or str(d.get("link_preinscripcion") or ""),
    )


class WordPressProgramasRepository:
    """Implementa ProgramasRepository con la API REST del plugin flacso/v1."""

    def __init__(self, api: WordPressApi) -> None:
        self._api = api

    async def _abreviaciones_ofertas(self) -> dict[int, str]:
        """Obtiene las abreviaciones oficiales de las ofertas publicadas."""
        try:
            ofertas = await self._api.get_json_paginado(
                "/wp-json/flacso/v1/ofertas", {"per_page": _POR_PAGINA}
            )
        except FuenteNoDisponible:
            return {}
        if not isinstance(ofertas, list):
            return {}
        return {
            int(o["id"]): texto.texto_plano(o.get("abreviacion")).strip()
            for o in _con_id(ofertas)
            if _publicada(o)
            and texto.texto_plano(o.get("abreviacion")).strip()
        }

    async def listar(self) -> list[ResumenPrograma]:
        datos = await self._api.get_json("/wp-json/flacso/v1/chatbot/catalogo") or {}
        items = _con_id([i for i in datos.get("items", []) if isinstance(i, dict) and i.get("kind") in _CATEGORIAS])
        abreviaciones: dict[int, str] = {}
        # La presencia de la clave (aunque vacía) indica que el catálogo ya trae las siglas.
        if any(
            i["kind"] == "offer" and "abreviacion" not in i and "abbreviation" not in i
            for i in items
        ):
            abreviaciones = await self._abreviaciones_ofertas()

        resultado: list[ResumenPrograma] = []
        for i in items:
            id_prog = int(i["id"])
            categoria = _CATEGORIAS[i["kind"]]
            abrev = texto.texto_plano(i.get("abreviacion") or i.get("abbreviation")).strip()
            if not abrev and categoria is Categoria.OFERTA:
                abrev = abreviaciones.get(id_prog, "")
            raw_alias = i.get("alias") or i.get("aliases") or ()
            alias = (
                tuple(texto.texto_plano(a).strip() for a in raw_alias if texto.texto_plano(a).strip())
                if isinstance(raw_alias, (list, tuple))
                else ()
            )
            resultado.append(
                ResumenPrograma(
                    id=id_prog,
                    nombre=texto.texto_plano(i.get("title")),
                    tipo=str(i.get("type") or ""),
                    categoria=categoria,
                    url=str(i.get("url") or ""),
                    abreviacion=abrev,
                    alias=alias,
                )
            )
        return resultado

    async def convocatorias(self) -> list[Convocatoria]:
        """Todas las cohortes y ediciones del sitio, para consultar por fecha."""
        parametros = {"per_page": _POR_PAGINA}
        ediciones = await self._api.get_json_paginado("/wp-json/flacso/v1/ediciones", parametros)
        cohortes = await self._api.get_json_paginado("/wp-json/flacso/v1/cohortes", parametros)
        resultado = []
        for d in _con_id(ediciones):
            e = _edicion(d)
            resultado.append(
                Convocatoria(
                    Categoria.SEMINARIO, texto.entero(d.get("seminario_id")) or 0, e.nombre,
                    e.fecha_inicio, e.fecha_fin, e.estado, e.modalidad, e.publicada,
                    e.preinscripcion_abierta, e.preinscripcion_url,
                )
            )
        for d in _con_id(cohortes):
            c = _cohorte(d)
            resultado.append(
                Convocatoria(
                    Categoria.OFERTA, texto.entero(d.get("oferta_academica_id")) or 0,
                    c.nombre, c.fecha_inicio, c.fecha_fin, c.estado, c.modalidad,
                    c.publicada, c.preinscripcion_abierta, c.preinscripcion_url,
                )
            )
        return resultado

    async def _url(self, categoria: Categoria, id: int) -> str:
        for p in await self.listar():
            if p.categoria is categoria and p.id == id:
                return p.url
        return ""

    async def obtener_oferta(self, id: int) -> Oferta | None:
        d = await self._api.get_json(f"/wp-json/flacso/v1/ofertas/{id}")
        if not d or d.get("estado_publicacion", "publish") != "publish":
            return None
        cohortes = await self._api.get_json_paginado(
            "/wp-json/flacso/v1/cohortes", {"parent_id": id, "per_page": _POR_PAGINA}
        )
        return Oferta(
            id=id,
            nombre=texto.texto_plano(d.get("nombre")),
            tipo=str(d.get("tipo") or ""),
            url=await self._url(Categoria.OFERTA, id),
            correo=texto.correo(d.get("correo_oferta") or d.get("correo")),
            abreviacion=str(d.get("abreviacion") or ""),
            presentacion=texto.texto_plano(d.get("presentacion")),
            duracion_meses=texto.entero(d.get("duracion_meses")),
            carga_horaria=texto.entero(d.get("carga_horaria")),
            creditos=texto.entero(d.get("creditos")),
            requisitos_ingreso=texto.texto_plano(d.get("requisitos_ingreso_html")),
            perfil_ingreso=texto.texto_plano(d.get("perfil_ingreso_html")),
            reconocido_mec=texto.booleano(d.get("reconocido_mec")),
            cohortes=tuple(_cohorte(c) for c in _con_id(cohortes)),
        )

    async def obtener_seminario(self, id: int) -> Seminario | None:
        d = await self._api.get_json(f"/wp-json/flacso/v1/seminarios/{id}")
        if not d or d.get("estado_publicacion", "publish") != "publish":
            return None
        ediciones = await self._api.get_json_paginado(
            "/wp-json/flacso/v1/ediciones", {"parent_id": id, "per_page": _POR_PAGINA}
        )
        return Seminario(
            id=id,
            nombre=texto.texto_plano(d.get("nombre")),
            url=await self._url(Categoria.SEMINARIO, id),
            correo=texto.correo(d.get("correo_seminario") or d.get("correo")),
            presentacion=texto.texto_plano(d.get("presentacion")),
            objetivo_general=texto.texto_plano(d.get("objetivo_general")),
            forma_aprobacion=texto.texto_plano(d.get("forma_aprobacion")),
            carga_horaria=texto.entero(d.get("carga_horaria")),
            creditos=texto.entero(d.get("creditos")),
            acredita_maestria=texto.booleano(d.get("acredita_maestria")),
            acredita_doctorado=texto.booleano(d.get("acredita_doctorado")),
            ediciones=tuple(_edicion(e) for e in _con_id(ediciones)),
        )
