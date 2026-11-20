"""Lectura tolerante de eventos, preguntas frecuentes y convenios del plugin y de la REST estándar."""

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from asistente.infrastructure.wordpress.eventos import WordPressEventosRepository
from asistente.infrastructure.wordpress.institucional import WordPressInstitucionalRepository

ZONA = ZoneInfo("America/Montevideo")


class Api:
    def __init__(self, respuesta: object) -> None:
        self.respuesta = respuesta
        self.pedidos: list[tuple[str, dict | None]] = []

    async def get_json(self, path: str, params: dict | None = None) -> object:
        self.pedidos.append((path, params))
        return self.respuesta


def _eventos(*items, **extra):
    return Api({"data": {"items": list(items)}, **extra})


async def test_listar_eventos_cuando_hay_desde_pide_el_dia_completo_y_el_texto():
    api = _eventos()
    repo = WordPressEventosRepository(api, ZONA)  # type: ignore[arg-type]
    await repo.listar(texto="género", desde=datetime(2026, 11, 20, 18, 45), limite=3)
    ruta, params = api.pedidos[0]
    assert ruta == "/wp-json/flacso-charlas/v1/eventos"
    assert params == {"per_page": 12, "order": "asc", "search": "género", "desde": "2026-11-20T00:00"}


async def test_listar_eventos_sin_texto_ni_desde_no_envia_esos_parametros():
    api = _eventos()
    await WordPressEventosRepository(api, ZONA).listar(texto=None, desde=None, limite=50)  # type: ignore[arg-type]
    assert api.pedidos[0][1] == {"per_page": 100, "order": "asc"}


async def test_listar_eventos_cuando_la_respuesta_es_404_devuelve_lista_vacia():
    repo = WordPressEventosRepository(Api(None), ZONA)  # type: ignore[arg-type]
    assert await repo.listar(texto=None, desde=None, limite=5) == []


async def test_evento_con_inscripcion_estado_y_gratuito_los_lee():
    repo = WordPressEventosRepository(_eventos({
        "id": "7", "titulo": "<b>Charla</b>", "inicio": "2026-11-25T18:00", "modalidad": "virtual",
        "duracion_minutos": "90", "lugar_nombre": "Sala", "direccion": "Calle 1", "descripcion": "<p>Hola</p>",
        "evento_permalink": "https://flacso.edu.uy/e/",
        "inscripcion": {"abierta": "1", "url": "https://formularios.flacso.edu.uy/f/charla/"},
        "estado": "publicado", "gratuito": "1",
    }), ZONA)  # type: ignore[arg-type]
    [e] = await repo.listar(texto=None, desde=None, limite=5)
    assert (e.id, e.titulo, e.descripcion, e.duracion_minutos) == (7, "Charla", "Hola", 90)
    assert e.inicio == datetime(2026, 11, 25, 18, 0, tzinfo=ZONA)
    assert e.inscripcion_url == "https://formularios.flacso.edu.uy/f/charla/"
    assert e.inscripcion_abierta is True and e.gratuito is True and e.estado == "publicado"


async def test_evento_sin_los_campos_nuevos_conserva_los_valores_de_siempre():
    repo = WordPressEventosRepository(_eventos({"id": 1, "titulo": "Charla", "post_permalink": "https://p/"}), ZONA)  # type: ignore[arg-type]
    [e] = await repo.listar(texto=None, desde=None, limite=5)
    assert (e.url, e.inscripcion_url, e.inscripcion_abierta, e.estado, e.gratuito) == ("https://p/", "", False, "", False)


async def test_evento_con_inscripcion_que_no_es_un_objeto_se_ignora():
    repo = WordPressEventosRepository(_eventos({"id": 1, "titulo": "Charla", "inscripcion": "abierta"}), ZONA)  # type: ignore[arg-type]
    [e] = await repo.listar(texto=None, desde=None, limite=5)
    assert (e.inscripcion_url, e.inscripcion_abierta) == ("", False)


async def test_evento_cancelado_cuando_se_lista_se_filtra():
    repo = WordPressEventosRepository(_eventos(
        {"id": 1, "titulo": "Vigente", "estado": "publicado"},
        {"id": 2, "titulo": "Suspendida", "estado": " Cancelado "},
    ), ZONA)  # type: ignore[arg-type]
    assert [e.titulo for e in await repo.listar(texto=None, desde=None, limite=5)] == ["Vigente"]


async def test_evento_malformado_cuando_falta_el_id_se_descarta_y_se_registra_sin_datos(caplog):
    repo = WordPressEventosRepository(_eventos(
        {"titulo": "Sin id con datos@personales.org"}, "no es un objeto", {"id": 3, "titulo": "Bueno"},
    ), ZONA)  # type: ignore[arg-type]
    with caplog.at_level(logging.WARNING):
        eventos = await repo.listar(texto=None, desde=None, limite=5)
    assert [e.id for e in eventos] == [3]
    assert caplog.text.count("Evento malformado descartado") == 2
    assert "personales" not in caplog.text


def _fila(id_, titulo, contenido="<p>Cuerpo</p>", **extra):
    return {"id": id_, "title": {"rendered": titulo}, "content": {"rendered": contenido}, **extra}


async def test_preguntas_frecuentes_cuando_hay_filas_validas_las_arma_limpias():
    repo = WordPressInstitucionalRepository(Api([_fila(1, "¿Cómo?", "<p>Así.</p>")]))  # type: ignore[arg-type]
    [p] = await repo.preguntas_frecuentes()
    assert (p.id, p.pregunta, p.respuesta) == (1, "¿Cómo?", "Así.")


async def test_preguntas_frecuentes_cuando_la_fila_es_malformada_se_descarta_y_se_registra(caplog):
    repo = WordPressInstitucionalRepository(Api([
        {"id": 1}, {"title": {"rendered": "Sin id"}}, "texto", _fila(4, "Buena"), {"id": "x", "title": None},
    ]))  # type: ignore[arg-type]
    with caplog.at_level(logging.WARNING):
        assert [p.id for p in await repo.preguntas_frecuentes()] == [4]
    assert caplog.text.count("Ítem institucional malformado descartado") == 4


async def test_preguntas_frecuentes_cuando_el_sitio_da_404_devuelve_lista_vacia():
    assert await WordPressInstitucionalRepository(Api(None)).preguntas_frecuentes() == []  # type: ignore[arg-type]


async def test_convenios_cuando_hay_extracto_y_enlace_los_lee_y_sin_ellos_quedan_vacios():
    repo = WordPressInstitucionalRepository(Api([
        _fila(1, "Convenio A", excerpt={"rendered": "<p>Resumen</p>"}, link="https://flacso.edu.uy/a/"),
        _fila(2, "Convenio B"),
        {"id": 3},
    ]))  # type: ignore[arg-type]
    a, b = await repo.convenios()
    assert (a.nombre, a.descripcion, a.url) == ("Convenio A", "Resumen", "https://flacso.edu.uy/a/")
    assert (b.descripcion, b.url) == ("", "")


async def test_listar_eventos_cuando_ya_es_otro_dia_en_utc_pide_el_dia_local():
    from datetime import UTC

    api = _eventos()
    # 22:30 en Montevideo (UTC-3) ya es 01:30 del día siguiente en UTC.
    await WordPressEventosRepository(api, ZONA).listar(  # type: ignore[arg-type]
        texto=None, desde=datetime(2026, 11, 21, 1, 30, tzinfo=UTC), limite=5)
    assert api.pedidos[0][1]["desde"] == "2026-11-20T00:00"
