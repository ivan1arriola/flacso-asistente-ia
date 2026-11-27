"""La tabla meta_publicaciones: inserción idempotente, reclamo atómico y las transiciones de estado."""

import asyncio
from datetime import UTC, datetime

import pytest

from asistente.infrastructure.meta.publicaciones import PublicacionStore

SUGERIDO = {"programas": [1], "seminarios": [3], "eventos": [50]}
VACIO = {"programas": [], "seminarios": [], "eventos": []}


@pytest.fixture
async def store(tmp_path):
    s = PublicacionStore(f"sqlite+aiosqlite:///{tmp_path / 'p.db'}")
    yield s
    await s.close()


def test_crear_el_almacen_sin_base_sql_falla():
    with pytest.raises(ValueError):
        PublicacionStore("")


async def test_insertar_una_publicacion_nueva_la_deja_pendiente_y_sin_vinculos(store):
    fecha = datetime(2026, 11, 1, tzinfo=UTC)
    assert await store.insertar("111", "https://i/p/A/", "Epígrafe", fecha) is True
    fila = await store.obtener("111")
    assert fila["estado"] == "pendiente" and fila["epigrafe"] == "Epígrafe" and fila["enlace"] == "https://i/p/A/"
    assert fila["programas"] == fila["seminarios"] == fila["eventos"] == [] and fila["mensaje_id"] is None


async def test_insertar_una_publicacion_ya_conocida_devuelve_false_y_no_cambia_nada(store):
    await store.insertar("111", epigrafe="Uno")
    assert await store.insertar("111", epigrafe="Otro", estado="sin_vinculo") is False
    fila = await store.obtener("111")
    assert fila["epigrafe"] == "Uno" and fila["estado"] == "pendiente"


async def test_insertar_recorta_el_epigrafe_a_300_caracteres(store):
    await store.insertar("111", epigrafe="x" * 500)
    assert len((await store.obtener("111"))["epigrafe"]) == 300


async def test_obtener_una_publicacion_desconocida_devuelve_none(store):
    assert await store.obtener("999") is None


async def test_listar_filtra_por_estado(store):
    await store.insertar("1")
    await store.insertar("2", estado="sin_vinculo")
    assert [f["publicacion_id"] for f in await store.listar("sin_vinculo")] == ["2"]
    assert {f["publicacion_id"] for f in await store.listar()} == {"1", "2"}


async def test_reclamar_la_gana_uno_solo_aunque_lleguen_cinco_a_la_vez(store):
    await store.insertar("111")
    resultados = await asyncio.gather(*(store.reclamar("111") for _ in range(5)))
    assert resultados.count(True) == 1
    assert (await store.obtener("111"))["estado"] == "avisando"


async def test_reclamar_una_publicacion_que_no_esta_pendiente_se_pierde(store):
    await store.insertar("111", estado="sin_vinculo")
    assert await store.reclamar("111") is False


async def test_avisada_guarda_el_mensaje_y_pasa_a_preguntada(store):
    await store.insertar("111")
    await store.reclamar("111")
    await store.avisada("111", 1001)
    fila = await store.obtener("111")
    assert fila["estado"] == "preguntada" and fila["mensaje_id"] == 1001


async def test_avisada_cuando_alguien_ya_decidio_guarda_el_mensaje_sin_reabrirla(store):
    await store.insertar("111")
    await store.reclamar("111")
    await store.sugerir("111", SUGERIDO, "https://i/p/A/", "Epígrafe")
    await store.confirmar("111", "ana", 1)
    await store.avisada("111", 1001)
    fila = await store.obtener("111")
    assert fila["estado"] == "etiquetada" and fila["mensaje_id"] == 1001


async def test_devolver_un_aviso_fallido_vuelve_a_pendiente(store):
    await store.insertar("111")
    await store.reclamar("111")
    await store.devolver("111")
    assert (await store.obtener("111"))["estado"] == "pendiente"


async def test_devolver_una_publicacion_que_no_esta_avisando_no_la_toca(store):
    await store.insertar("111", estado="sin_vinculo")
    await store.devolver("111")
    assert (await store.obtener("111"))["estado"] == "sin_vinculo"


async def test_confirmar_desde_preguntada_aplica_exactamente_lo_sugerido(store):
    await store.insertar("111")
    await store.reclamar("111")
    await store.sugerir("111", SUGERIDO, "https://i/p/A/", "Epígrafe")
    await store.avisada("111", 1001)
    assert await store.confirmar("111", "ana", 1) is True
    fila = await store.obtener("111")
    assert (fila["programas"], fila["seminarios"], fila["eventos"]) == ([1], [3], [50])
    assert fila["estado"] == "etiquetada" and fila["actualizado_por"] == "ana"


async def test_confirmar_desde_avisando_tambien_vale_si_el_toque_llega_antes_que_el_mensaje(store):
    await store.insertar("111")
    await store.reclamar("111")
    await store.sugerir("111", SUGERIDO, "", "x")
    assert await store.confirmar("111", "ana", 1) is True


@pytest.mark.parametrize("estado", ["pendiente", "etiquetada", "sin_vinculo"])
async def test_confirmar_desde_un_estado_que_no_espera_decision_no_cambia_nada(store, estado):
    await store.insertar("111", estado=estado)
    assert await store.confirmar("111", "ana", 1) is False
    assert (await store.obtener("111"))["estado"] == estado


async def test_dos_confirmaciones_simultaneas_aplican_una_sola(store):
    await store.insertar("111")
    await store.reclamar("111")
    await store.sugerir("111", SUGERIDO, "", "x")
    assert (await asyncio.gather(store.confirmar("111", "ana", 1), store.confirmar("111", "beto", 1))).count(True) == 1


async def test_descartar_desde_preguntada_la_deja_sin_vinculo(store):
    await store.insertar("111")
    await store.reclamar("111")
    assert await store.descartar("111", "ana", 1) is True
    assert (await store.obtener("111"))["estado"] == "sin_vinculo"


async def test_descartar_desde_un_estado_final_no_cambia_nada(store):
    await store.insertar("111", estado="etiquetada")
    assert await store.descartar("111", "ana", 1) is False


async def test_guardar_con_varios_vinculos_la_deja_etiquetada(store):
    await store.insertar("111", estado="sin_vinculo")
    assert await store.guardar("111", {"programas": [1], "seminarios": [], "eventos": [50, 51, 52]}, "ana") is True
    fila = await store.obtener("111")
    assert fila["estado"] == "etiquetada" and fila["eventos"] == [50, 51, 52] and fila["programas"] == [1]


async def test_guardar_sin_ningun_vinculo_la_deja_sin_vinculo(store):
    await store.insertar("111", estado="etiquetada")
    await store.guardar("111", VACIO, "ana")
    assert (await store.obtener("111"))["estado"] == "sin_vinculo"


async def test_guardar_una_publicacion_desconocida_devuelve_false(store):
    assert await store.guardar("999", VACIO, "ana") is False


async def test_editar_una_etiquetada_reemplaza_los_vinculos(store):
    await store.insertar("111")
    await store.guardar("111", SUGERIDO, "ana")
    await store.guardar("111", {"programas": [], "seminarios": [], "eventos": [7]}, "beto")
    fila = await store.obtener("111")
    assert fila["programas"] == [] and fila["eventos"] == [7] and fila["actualizado_por"] == "beto"


async def test_recuperar_interrumpidos_devuelve_a_pendiente_lo_que_quedo_avisando(store):
    await store.insertar("1")
    await store.insertar("2")
    await store.reclamar("1")
    assert await store.recuperar_interrumpidos() == 1
    assert (await store.obtener("1"))["estado"] == "pendiente"


def test_codigo_de_publicacion_con_una_url_malformada_devuelve_vacio():
    from asistente.infrastructure.meta.publicaciones import codigo_de_publicacion

    assert codigo_de_publicacion("https://[::1/p/ABCDE/") == ""


async def test_reclamar_cada_vez_suma_un_intento_y_el_boton_del_anterior_no_confirma(store):
    await store.insertar("111")
    await store.reclamar("111")
    await store.sugerir("111", SUGERIDO, "", "x")
    await store.devolver("111")
    await store.reclamar("111")
    assert (await store.obtener("111"))["intento"] == 2
    assert await store.confirmar("111", "ana", 1) is False
    assert await store.descartar("111", "ana", 1) is False
    assert await store.confirmar("111", "ana", None) is False
    assert await store.descartar("111", "ana", None) is False
    assert (await store.obtener("111"))["estado"] == "avisando"
    assert await store.confirmar("111", "ana", 2) is True


async def test_inicializar_con_la_tabla_creada_sin_la_columna_intento_la_migra_y_funciona(tmp_path):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    url = f"sqlite+aiosqlite:///{tmp_path / 'vieja.db'}"
    viejo = create_async_engine(url)
    async with viejo.begin() as conn:
        await conn.execute(text(
            "CREATE TABLE meta_publicaciones (publicacion_id VARCHAR(64) PRIMARY KEY, enlace TEXT NOT NULL, "
            "epigrafe VARCHAR(300) NOT NULL, fecha DATETIME, programas JSON NOT NULL, seminarios JSON NOT NULL, "
            "eventos JSON NOT NULL, sugerido_programas JSON NOT NULL, sugerido_seminarios JSON NOT NULL, "
            "sugerido_eventos JSON NOT NULL, estado VARCHAR(20) NOT NULL, mensaje_id BIGINT, creado_en DATETIME NOT NULL, "
            "actualizado_en DATETIME NOT NULL, actualizado_por VARCHAR(80) NOT NULL)"))
        await conn.execute(text(
            "INSERT INTO meta_publicaciones VALUES ('111', '', '', NULL, '[]', '[]', '[]', '[]', '[]', '[]', "
            "'pendiente', NULL, '2026-11-01', '2026-11-01', '')"))
    await viejo.dispose()
    s = PublicacionStore(url)
    try:
        assert (await s.obtener("111"))["intento"] == 0
        assert await s.reclamar("111") is True and (await s.obtener("111"))["intento"] == 1
    finally:
        await s.close()
