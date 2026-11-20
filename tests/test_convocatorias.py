"""El caso de uso de cohortes y ediciones por fecha, y su lectura desde el sitio. Sin red."""

from datetime import date

from helpers import HOY, RepoProgramas, convocatoria, resumen

from asistente.application.use_cases.programas import BuscarConvocatorias
from asistente.domain.programas import Categoria
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository

CATALOGO = [
    resumen(1, "Seminario A", "seminario"),
    resumen(2, "Seminario B", "seminario"),
    resumen(7, "Maestría C", "maestria"),
]


def _caso(convocatorias):
    return BuscarConvocatorias(RepoProgramas(CATALOGO, convocatorias=convocatorias), lambda: HOY)


async def test_filtra_por_mes_y_ordena_por_fecha():
    caso = _caso(
        [
            convocatoria(Categoria.SEMINARIO, 2, date(2026, 11, 20)),
            convocatoria(Categoria.SEMINARIO, 1, date(2026, 11, 4)),
            convocatoria(Categoria.OFERTA, 7, date(2026, 12, 2)),
            convocatoria(Categoria.SEMINARIO, 1, date(2026, 10, 1)),  # ya empezó
        ]
    )
    r = await caso.ejecutar(date(2026, 11, 1), date(2026, 11, 30))
    assert [(p.nombre, c.fecha_inicio.day) for p, c in r] == [("Seminario A", 4), ("Seminario B", 20)]


async def test_excluye_canceladas_no_publicadas_sin_fecha_y_fuera_del_catalogo():
    from dataclasses import replace

    base = convocatoria(Categoria.SEMINARIO, 1, date(2026, 11, 5))
    caso = _caso(
        [
            convocatoria(Categoria.SEMINARIO, 1, date(2026, 11, 4), estado="cancelada"),
            replace(base, publicada=False),
            convocatoria(Categoria.SEMINARIO, 1, None),
            convocatoria(Categoria.SEMINARIO, 999, date(2026, 11, 6)),  # no está en el catálogo
        ]
    )
    assert await caso.ejecutar() == []


async def test_sin_fechas_lista_desde_hoy_y_filtra_por_tipo():
    caso = _caso(
        [
            convocatoria(Categoria.SEMINARIO, 1, date(2026, 10, 30)),
            convocatoria(Categoria.SEMINARIO, 1, date(2026, 11, 3)),
            convocatoria(Categoria.OFERTA, 7, date(2027, 4, 7)),
        ]
    )
    assert len(await caso.ejecutar()) == 2
    solo = await caso.ejecutar(tipo="maestria")
    assert [p.nombre for p, _ in solo] == ["Maestría C"]


async def test_el_repositorio_une_ediciones_y_cohortes():
    class Api:
        async def get_json_paginado(self, path, params=None, max_paginas=10):
            return await self.get_json(path, params)

        async def get_json(self, path, params=None):
            if path.endswith("/ediciones"):
                return [
                    {"id": 1, "nombre": "Edición 2026", "seminario_id": "1", "fecha_inicio": "2026-11-04",
                     "estado": "planificada", "estado_publicacion": "publish",
                     "preinscripcion": {"abierta": True, "url": "https://p/s"}}
                ]
            return [
                {"id": 2, "numero": 3, "oferta_academica_id": 7, "fecha_inicio": "2027-04-07",
                 "estado": "planificada", "estado_publicacion": "publish",
                 "preinscripcion": {"abierta": False, "url": ""}}
            ]

    r = await WordPressProgramasRepository(Api()).convocatorias()  # type: ignore[arg-type]
    assert [(c.categoria, c.programa_id, c.nombre) for c in r] == [
        (Categoria.SEMINARIO, 1, "Edición 2026"),
        (Categoria.OFERTA, 7, "Cohorte III"),
    ]
    assert r[0].preinscripcion_abierta and not r[1].preinscripcion_abierta
