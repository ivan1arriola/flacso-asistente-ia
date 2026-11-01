from typing import Any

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

_CATEGORIAS = {"offer": Categoria.OFERTA, "seminar": Categoria.SEMINARIO}


def _preinscripcion(datos: dict[str, Any]) -> tuple[bool, str]:
    bloque = datos.get("preinscripcion") or {}
    return texto.booleano(bloque.get("abierta")), str(bloque.get("url") or "")


def _cohorte(d: dict[str, Any]) -> Cohorte:
    abierta, url = _preinscripcion(d)
    return Cohorte(
        id=int(d["id"]),
        numero=texto.entero(d.get("numero")) or 0,
        fecha_inicio=texto.fecha(d.get("fecha_inicio")),
        fecha_fin=texto.fecha(d.get("fecha_fin")),
        estado=str(d.get("estado") or ""),
        modalidad=str(d.get("modalidad") or ""),
        publicada=d.get("estado_publicacion") == "publish",
        preinscripcion_abierta=abierta,
        preinscripcion_url=url,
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
        modalidad=str(d.get("modalidad") or ""),
        publicada=d.get("estado_publicacion") == "publish",
        preinscripcion_abierta=abierta,
        preinscripcion_url=url or str(d.get("link_preinscripcion") or ""),
    )


class WordPressProgramasRepository:
    """Implementa ProgramasRepository con la API REST del plugin flacso/v1."""

    def __init__(self, api: WordPressApi) -> None:
        self._api = api

    async def listar(self) -> list[ResumenPrograma]:
        datos = await self._api.get_json("/wp-json/flacso/v1/chatbot/catalogo") or {}
        return [
            ResumenPrograma(
                id=int(i["id"]),
                nombre=texto.texto_plano(i.get("title")),
                tipo=str(i.get("type") or ""),
                categoria=_CATEGORIAS[i["kind"]],
                url=str(i.get("url") or ""),
            )
            for i in datos.get("items", [])
            if i.get("kind") in _CATEGORIAS
        ]

    async def convocatorias(self) -> list[Convocatoria]:
        """Todas las cohortes y ediciones del sitio, para consultar por fecha."""
        parametros = {"per_page": 200}
        ediciones = await self._api.get_json("/wp-json/flacso/v1/ediciones", parametros) or []
        cohortes = await self._api.get_json("/wp-json/flacso/v1/cohortes", parametros) or []
        resultado = []
        for d in ediciones:
            e = _edicion(d)
            resultado.append(
                Convocatoria(
                    Categoria.SEMINARIO, texto.entero(d.get("seminario_id")) or 0, e.nombre,
                    e.fecha_inicio, e.fecha_fin, e.estado, e.modalidad, e.publicada,
                    e.preinscripcion_abierta, e.preinscripcion_url,
                )
            )
        for d in cohortes:
            c = _cohorte(d)
            resultado.append(
                Convocatoria(
                    Categoria.OFERTA, texto.entero(d.get("oferta_academica_id")) or 0,
                    f"Cohorte {c.numero}", c.fecha_inicio, c.fecha_fin, c.estado, c.modalidad,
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
        cohortes = await self._api.get_json(
            "/wp-json/flacso/v1/cohortes", {"parent_id": id, "per_page": 200}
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
            cohortes=tuple(_cohorte(c) for c in cohortes or []),
        )

    async def obtener_seminario(self, id: int) -> Seminario | None:
        d = await self._api.get_json(f"/wp-json/flacso/v1/seminarios/{id}")
        if not d or d.get("estado_publicacion", "publish") != "publish":
            return None
        ediciones = await self._api.get_json(
            "/wp-json/flacso/v1/ediciones", {"parent_id": id, "per_page": 200}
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
            ediciones=tuple(_edicion(e) for e in ediciones or []),
        )
