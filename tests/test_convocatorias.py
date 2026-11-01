"""Consulta de cohortes y ediciones por fecha, sin red."""

from datetime import date

from asistente.application.tools.programas import BuscarConvocatoriasTool
from asistente.application.use_cases.programas import BuscarConvocatorias
from asistente.domain.programas import Categoria, Convocatoria, ResumenPrograma
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository

HOY = date(2026, 11, 1)
CATALOGO = [
    ResumenPrograma(1, "Seminario A", "seminario", Categoria.SEMINARIO, "https://x/a"),
    ResumenPrograma(2, "Seminario B", "seminario", Categoria.SEMINARIO, "https://x/b"),
    ResumenPrograma(7, "Maestría C", "maestria", Categoria.OFERTA, "https://x/c"),
]


def _conv(cat, pid, inicio, estado="planificada", publicada=True, abierta=True):
    return Convocatoria(
        cat, pid, "Edición", inicio, None, estado, "Virtual", publicada, abierta, "https://p/x"
    )


class _Repo:
    def __init__(self, convocatorias):
        self._c = convocatorias

    async def listar(self):
        return CATALOGO

    async def convocatorias(self):
        return self._c


def _caso(convocatorias):
    return BuscarConvocatorias(_Repo(convocatorias), lambda: HOY)


async def test_filtra_por_mes_y_ordena_por_fecha():
    caso = _caso(
        [
            _conv(Categoria.SEMINARIO, 2, date(2026, 11, 20)),
            _conv(Categoria.SEMINARIO, 1, date(2026, 11, 4)),
            _conv(Categoria.OFERTA, 7, date(2026, 12, 2)),
            _conv(Categoria.SEMINARIO, 1, date(2026, 10, 1)),  # ya empezó
        ]
    )
    r = await caso.ejecutar(date(2026, 11, 1), date(2026, 11, 30))
    assert [(p.nombre, c.fecha_inicio.day) for p, c in r] == [("Seminario A", 4), ("Seminario B", 20)]


async def test_excluye_canceladas_no_publicadas_sin_fecha_y_fuera_del_catalogo():
    caso = _caso(
        [
            _conv(Categoria.SEMINARIO, 1, date(2026, 11, 4), estado="cancelada"),
            _conv(Categoria.SEMINARIO, 1, date(2026, 11, 5), publicada=False),
            _conv(Categoria.SEMINARIO, 1, None),
            _conv(Categoria.SEMINARIO, 999, date(2026, 11, 6)),  # no está en el catálogo
        ]
    )
    assert await caso.ejecutar() == []


async def test_sin_fechas_lista_desde_hoy_y_filtra_por_categoria():
    caso = _caso(
        [
            _conv(Categoria.SEMINARIO, 1, date(2026, 10, 30)),
            _conv(Categoria.SEMINARIO, 1, date(2026, 11, 3)),
            _conv(Categoria.OFERTA, 7, date(2027, 4, 7)),
        ]
    )
    assert len(await caso.ejecutar()) == 2
    solo_ofertas = await caso.ejecutar(categoria=Categoria.OFERTA)
    assert [p.nombre for p, _ in solo_ofertas] == ["Maestría C"]


async def test_la_lista_de_convocatorias_no_lleva_enlaces():
    tool = BuscarConvocatoriasTool(_caso([_conv(Categoria.SEMINARIO, 1, date(2026, 11, 4))]))
    r = await tool.run(tool.Input(desde="2026-11-01", hasta="2026-11-30"))
    assert "enlace" not in r.datos["resultados"][0]
    assert "enlace_preinscripcion" not in r.datos["resultados"][0]


async def test_si_hay_varios_tipos_pregunta_cual_en_lugar_de_listar():
    tool = BuscarConvocatoriasTool(
        _caso(
            [
                _conv(Categoria.SEMINARIO, 1, date(2026, 11, 4)),
                _conv(Categoria.SEMINARIO, 2, date(2026, 11, 5)),
                _conv(Categoria.OFERTA, 7, date(2026, 11, 6)),
            ]
        )
    )
    r = await tool.run(tool.Input(desde="2026-11-01", hasta="2026-11-30"))
    assert r.datos["necesita_elegir_tipo"] is True
    assert "resultados" not in r.datos
    assert r.datos["cantidad_por_tipo"] == {"maestria": 1, "seminario": 2}
    assert [o.titulo for o in r.opciones] == ["Maestrías (1)", "Seminarios (2)"]
    assert [o.corto for o in r.opciones] == ["Maestrías", "Seminarios"]


async def test_con_el_tipo_elegido_lista_solo_ese_tipo():
    tool = BuscarConvocatoriasTool(
        _caso(
            [
                _conv(Categoria.SEMINARIO, 1, date(2026, 11, 4)),
                _conv(Categoria.OFERTA, 7, date(2026, 11, 6)),
            ]
        )
    )
    r = await tool.run(tool.Input(desde="2026-11-01", tipo="seminario"))
    assert [x["titulo"] for x in r.datos["resultados"]] == ["Seminario A"]
    r = await tool.run(tool.Input(desde="2026-11-01", tipo="maestria"))
    assert [x["titulo"] for x in r.datos["resultados"]] == ["Maestría C"]


async def test_la_lista_se_acota_a_diez_e_indica_que_hay_mas():
    catalogo = [ResumenPrograma(i, f"Seminario {i}", "seminario", Categoria.SEMINARIO, "") for i in range(1, 16)]

    class Repo(_Repo):
        async def listar(self):
            return catalogo

    convocatorias = [_conv(Categoria.SEMINARIO, i, date(2026, 11, 1 + i % 20)) for i in range(1, 16)]
    tool = BuscarConvocatoriasTool(BuscarConvocatorias(Repo(convocatorias), lambda: HOY))
    r = await tool.run(tool.Input(desde="2026-11-01"))
    assert r.datos["total"] == 15 and r.datos["hay_mas_que_las_mostradas"] is True
    assert len(r.datos["resultados"]) == len(r.opciones) == 10


async def test_la_herramienta_rechaza_fechas_mal_formadas():
    tool = BuscarConvocatoriasTool(_caso([]))
    r = await tool.run(tool.Input(desde="noviembre"))
    assert "error" in r.datos


async def test_el_repositorio_une_ediciones_y_cohortes():
    class Api:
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
        (Categoria.OFERTA, 7, "Cohorte 3"),
    ]
    assert r[0].preinscripcion_abierta and not r[1].preinscripcion_abierta
