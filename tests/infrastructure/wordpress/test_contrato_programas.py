"""Lectura tolerante de catálogo, ofertas, seminarios, cohortes y ediciones del plugin flacso/v1."""

import logging
from datetime import date

from asistente.domain.ports import FuenteNoDisponible
from asistente.domain.programas import Categoria
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository

CATALOGO = "/wp-json/flacso/v1/chatbot/catalogo"
OFERTAS = "/wp-json/flacso/v1/ofertas"
COHORTES = "/wp-json/flacso/v1/cohortes"
EDICIONES = "/wp-json/flacso/v1/ediciones"


class Api:
    def __init__(self, respuestas: dict[str, object], caidos: tuple[str, ...] = ()) -> None:
        self._respuestas = respuestas
        self._caidos = caidos
        self.pedidos: list[str] = []

    async def get_json(self, path: str, params: dict | None = None) -> object:
        self.pedidos.append(path)
        if path in self._caidos:
            raise FuenteNoDisponible(path)
        return self._respuestas.get(path)

    get_json_paginado = get_json


def _repo(respuestas, caidos=()) -> tuple[WordPressProgramasRepository, Api]:
    api = Api(respuestas, caidos)
    return WordPressProgramasRepository(api), api  # type: ignore[arg-type]


def _oferta(id_=1, **extra):
    return {"id": id_, "title": f"Maestría {id_}", "kind": "offer", "type": "maestria",
            "url": f"https://flacso.edu.uy/m{id_}/", **extra}


# --- catálogo y abreviaciones -----------------------------------------------------------------


async def test_listar_cuando_el_catalogo_trae_la_clave_abreviacion_vacia_no_llama_a_ofertas():
    repo, api = _repo({CATALOGO: {"items": [_oferta(1, abreviacion=""), _oferta(2, abbreviation="MX")]}})
    programas = await repo.listar()
    assert [p.abreviacion for p in programas] == ["", "MX"]
    assert OFERTAS not in api.pedidos


async def test_listar_cuando_falta_la_clave_abreviacion_la_completa_desde_ofertas_publicadas():
    repo, api = _repo({
        CATALOGO: {"items": [_oferta(1), _oferta(2), _oferta(3), _oferta(4), {"kind": "otro", "id": 9}]},
        OFERTAS: [
            {"id": 1, "abreviacion": "MEDUTIC"},
            {"id": 2, "abreviacion": "BORRADOR", "estado_publicacion": "draft"},
            {"id": 3, "abreviacion": "  "},
            {"id": "x", "abreviacion": "ROTA"},
        ],
    })
    assert {p.id: p.abreviacion for p in await repo.listar()} == {1: "MEDUTIC", 2: "", 3: "", 4: ""}


async def test_listar_cuando_ofertas_falla_o_no_es_una_lista_sigue_sin_abreviaciones():
    for ofertas in ({"error": 1}, None):
        repo, _ = _repo({CATALOGO: {"items": [_oferta(1)]}, OFERTAS: ofertas})
        assert [p.abreviacion for p in await repo.listar()] == [""]
    repo, _ = _repo({CATALOGO: {"items": [_oferta(1)]}}, caidos=(OFERTAS,))
    assert [p.abreviacion for p in await repo.listar()] == [""]


async def test_listar_cuando_un_seminario_no_trae_abreviacion_no_consulta_ofertas():
    repo, api = _repo({CATALOGO: {"items": [{"id": 5, "kind": "seminar", "title": "Seminario"}]}})
    [p] = await repo.listar()
    assert p.categoria is Categoria.SEMINARIO and OFERTAS not in api.pedidos


async def test_listar_cuando_hay_alias_los_limpia_y_si_no_es_lista_los_ignora():
    repo, _ = _repo({CATALOGO: {"items": [
        _oferta(1, abreviacion="A", alias=["  uno ", "", "<b>dos</b>"]),
        _oferta(2, abreviacion="B", aliases="texto"),
    ]}})
    uno, dos = await repo.listar()
    assert uno.alias == ("uno", "dos") and dos.alias == ()


async def test_listar_cuando_un_item_es_malformado_lo_descarta_y_lo_registra_sin_datos(caplog):
    repo, _ = _repo({CATALOGO: {"items": [
        _oferta(1, abreviacion=""), {"kind": "offer", "title": "Sin id"}, "texto", {"id": "x", "kind": "seminar"},
    ]}})
    with caplog.at_level(logging.WARNING):
        assert [p.id for p in await repo.listar()] == [1]
    assert caplog.text.count("Ítem de programas malformado descartado") == 2


async def test_listar_cuando_el_catalogo_da_404_devuelve_lista_vacia():
    repo, _ = _repo({})
    assert await repo.listar() == []


async def test_listar_conserva_diploma_y_diplomado_como_tipos_distintos_en_el_catalogo():
    repo, _ = _repo({
        CATALOGO: {
            "items": [
                _oferta(1, title="Diploma en Políticas Sociales", type="diploma", abreviacion=""),
                _oferta(2, title="Diplomado en Políticas Sociales", type="diplomado", abreviacion=""),
            ]
        }
    })
    diploma, diplomado = await repo.listar()
    assert (diploma.tipo, diplomado.tipo) == ("diploma", "diplomado")
    assert diploma.categoria is Categoria.OFERTA and diplomado.categoria is Categoria.OFERTA


# --- oferta y seminario ------------------------------------------------------------------------


async def test_oferta_cuando_hay_correo_en_lista_y_banderas_como_texto_los_normaliza():
    repo, _ = _repo({
        CATALOGO: {"items": [_oferta(10, abreviacion="")]},
        f"{OFERTAS}/10": {
            "id": 10, "nombre": "Maestría en Educación", "tipo": "maestria", "estado_publicacion": "publish",
            "correo_oferta": ["davia@flacso.edu.uy"], "reconocido_mec": "", "abreviacion": "ME",
        },
        COHORTES: [
            {"id": 100, "numero": "1", "estado": "planificada", "estado_publicacion": "publish",
             "preinscripcion": {"abierta": "0", "url": "https://flacso.edu.uy/pre"}},
            {"id": 101, "numero": "2", "estado": "planificada", "estado_publicacion": "publish",
             "preinscripcion": {"abierta": "true", "url": "https://flacso.edu.uy/pre2"}},
        ],
    })
    oferta = await repo.obtener_oferta(10)
    assert oferta is not None and oferta.url == "https://flacso.edu.uy/m10/" and oferta.abreviacion == "ME"
    assert oferta.correo == "davia@flacso.edu.uy" and oferta.reconocido_mec is False
    assert [c.preinscripcion_abierta for c in oferta.cohortes] == [False, True]


async def test_oferta_cuando_no_esta_en_el_catalogo_no_tiene_url():
    repo, _ = _repo({CATALOGO: {"items": []}, f"{OFERTAS}/10": {"id": 10, "nombre": "X"}})
    oferta = await repo.obtener_oferta(10)
    assert oferta is not None and oferta.url == "" and oferta.cohortes == ()


async def test_oferta_cuando_no_existe_o_no_esta_publicada_devuelve_none():
    repo, _ = _repo({f"{OFERTAS}/11": {"id": 11, "estado_publicacion": "draft"}})
    assert await repo.obtener_oferta(10) is None
    assert await repo.obtener_oferta(11) is None


async def test_seminario_cuando_hay_varios_correos_o_ninguno_y_banderas_como_texto_los_normaliza():
    repo, _ = _repo({
        CATALOGO: {"items": []},
        "/wp-json/flacso/v1/seminarios/20": {
            "id": 20, "nombre": "Seminario de Género", "estado_publicacion": "publish",
            "correo_seminario": ["uno@flacso.edu.uy", "dos@flacso.edu.uy"],
            "acredita_maestria": "1", "acredita_doctorado": "false",
        },
        "/wp-json/flacso/v1/seminarios/21": {
            "id": 21, "nombre": "Sin correo", "correo_seminario": [], "acredita_doctorado": True,
        },
        EDICIONES: [{"id": 200, "nombre": "Edición 1", "estado": "planificada",
                     "preinscripcion": {"abierta": "false", "url": ""}}, {"nombre": "sin id"}],
    })
    con = await repo.obtener_seminario(20)
    assert con is not None and con.correo == "uno@flacso.edu.uy, dos@flacso.edu.uy"
    assert (con.acredita_maestria, con.acredita_doctorado) == (True, False)
    assert [e.id for e in con.ediciones] == [200] and con.ediciones[0].preinscripcion_abierta is False
    sin = await repo.obtener_seminario(21)
    assert sin is not None and sin.correo == "" and sin.acredita_doctorado is True


async def test_seminario_cuando_no_existe_o_no_esta_publicado_devuelve_none():
    repo, _ = _repo({"/wp-json/flacso/v1/seminarios/2": {"id": 2, "estado_publicacion": "private"}})
    assert await repo.obtener_seminario(1) is None
    assert await repo.obtener_seminario(2) is None


# --- cohortes y ediciones (convocatorias) ------------------------------------------------------


async def test_convocatorias_cuando_hay_ediciones_y_cohortes_las_une_con_su_programa():
    repo, _ = _repo({
        EDICIONES: [{"id": 1, "nombre": "Edición 2026", "seminario_id": "5", "fecha_inicio": "2026-11-04",
                     "estado": "planificada", "preinscripcion": {"abierta": True, "url": "https://p/s"}}],
        COHORTES: [{"id": 2, "numero": 3, "oferta_academica_id": 7, "fecha_inicio": "2027-04-07",
                    "estado": "planificada", "preinscripcion": {"abierta": False, "url": ""}}],
    })
    sem, ofe = await repo.convocatorias()
    assert (sem.categoria, sem.programa_id, sem.nombre, sem.fecha_inicio) == (
        Categoria.SEMINARIO, 5, "Edición 2026", date(2026, 11, 4))
    assert sem.preinscripcion_abierta is True and sem.preinscripcion_url == "https://p/s"
    assert (ofe.categoria, ofe.programa_id, ofe.nombre) == (Categoria.OFERTA, 7, "Cohorte III")


async def test_convocatorias_cuando_el_sitio_da_404_o_hay_filas_malformadas_las_omite():
    repo, _ = _repo({EDICIONES: [{"nombre": "sin id"}], COHORTES: None})
    assert await repo.convocatorias() == []


async def test_cohorte_cuando_no_trae_preinscripcion_usa_link_preinscripcion_como_las_ediciones():
    repo, _ = _repo({
        COHORTES: [
            {"id": 1, "numero": 1, "link_preinscripcion": "https://p/c"},
            {"id": 2, "numero": 2, "preinscripcion": {"url": "https://p/a"}, "link_preinscripcion": "https://p/c"},
        ],
        EDICIONES: [{"id": 3, "link_preinscripcion": "https://p/e"}],
    })
    edicion, c1, c2 = await repo.convocatorias()
    assert (edicion.preinscripcion_url, c1.preinscripcion_url, c2.preinscripcion_url) == (
        "https://p/e", "https://p/c", "https://p/a")


async def test_estado_publicacion_cuando_falta_se_toma_como_publicada_en_cohortes_y_ediciones():
    repo, _ = _repo({
        COHORTES: [{"id": 1, "numero": 1}, {"id": 2, "numero": 2, "estado_publicacion": "draft"}],
        EDICIONES: [{"id": 3}, {"id": 4, "estado_publicacion": "draft"}],
    })
    edi_ok, edi_draft, c_ok, c_draft = await repo.convocatorias()
    assert (edi_ok.publicada, edi_draft.publicada, c_ok.publicada, c_draft.publicada) == (True, False, True, False)


async def test_modalidad_cuando_llega_como_clave_se_muestra_legible_y_el_texto_anterior_se_conserva():
    repo, _ = _repo({
        EDICIONES: [{"id": 1, "modalidad": "virtual-sincronica"}, {"id": 2, "modalidad": "En línea"}],
        COHORTES: [{"id": 3, "modalidad": "hibrida"}],
    })
    assert [c.modalidad for c in await repo.convocatorias()] == [
        "Virtual con encuentros sincrónicos", "En línea", "Híbrida"]
