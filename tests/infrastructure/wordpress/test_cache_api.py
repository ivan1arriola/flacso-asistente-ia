"""Caché de WordPressApi: memoria, copia persistida, enfriamiento y qué se guarda."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import create_async_engine

from asistente.domain.ports import FuenteNoDisponible
from asistente.infrastructure.wordpress.api import wordpress_cache

RUTA = "/wp-json/flacso/v1/chatbot/catalogo"


async def _filas(url_db: str) -> list:
    engine = create_async_engine(url_db)
    try:
        async with engine.connect() as conn:
            return list((await conn.execute(select(wordpress_cache))).all())
    finally:
        await engine.dispose()


async def test_copia_fresca_cuando_no_vencio_el_ttl_se_sirve_sin_pedir_al_sitio(crear_api, sitio, relojes):
    api = crear_api()
    assert await api.get_json(RUTA) == {"version": 1}
    relojes.avanzar(299)
    assert await api.get_json(RUTA) == {"version": 1}
    assert len(sitio.pedidos) == 1


async def test_copia_vencida_cuando_el_sitio_responde_se_refresca(crear_api, sitio, relojes):
    api = crear_api()
    await api.get_json(RUTA)
    sitio.cuerpo = {"version": 2}
    relojes.avanzar(301)
    assert await api.get_json(RUTA) == {"version": 2}
    assert len(sitio.pedidos) == 2


async def test_copia_vencida_cuando_el_sitio_falla_se_sirve_la_de_memoria(crear_api, sitio, relojes):
    api = crear_api()
    await api.get_json(RUTA)
    sitio.caido = True
    relojes.avanzar(3600 * 23)
    assert await api.get_json(RUTA) == {"version": 1}


async def test_copia_de_memoria_de_mas_de_24_horas_cuando_el_sitio_falla_no_esta_disponible(
    crear_api, sitio, relojes
):
    api = crear_api()
    await api.get_json(RUTA)
    sitio.caido = True
    relojes.avanzar(86401)
    with pytest.raises(FuenteNoDisponible):
        await api.get_json(RUTA)


async def test_sin_copia_cuando_el_sitio_falla_no_esta_disponible(crear_api, sitio):
    sitio.caido = True
    with pytest.raises(FuenteNoDisponible):
        await crear_api().get_json(RUTA)


async def test_respuesta_que_no_es_json_cuando_se_pide_cuenta_como_fallo(crear_api, sitio):
    sitio.manejador = lambda request: httpx.Response(200, text="<html>")
    with pytest.raises(FuenteNoDisponible):
        await crear_api().get_json(RUTA)


async def test_404_devuelve_none_y_no_se_cachea(crear_api, sitio):
    sitio.estado = 404
    api = crear_api()
    assert await api.get_json(RUTA) is None
    assert await api.get_json(RUTA) is None
    assert len(sitio.pedidos) == 2


async def test_reinicio_con_el_sitio_caido_sirve_la_copia_de_la_base(crear_api, sitio, relojes, url_db):
    await crear_api(url_db).get_json(RUTA)
    sitio.caido = True
    relojes.avanzar(3600)
    assert await crear_api(url_db).get_json(RUTA) == {"version": 1}


async def test_copia_vieja_en_la_base_cuando_el_sitio_esta_sano_se_usa_el_sitio(
    crear_api, sitio, relojes, url_db
):
    await crear_api(url_db).get_json(RUTA)
    sitio.cuerpo = {"version": 2}
    relojes.avanzar(6 * 3600)
    assert await crear_api(url_db).get_json(RUTA) == {"version": 2}


async def test_copia_de_la_base_de_mas_de_24_horas_cuando_el_sitio_falla_no_esta_disponible(
    crear_api, sitio, relojes, url_db
):
    await crear_api(url_db).get_json(RUTA)
    sitio.caido = True
    relojes.avanzar(86401)
    with pytest.raises(FuenteNoDisponible):
        await crear_api(url_db).get_json(RUTA)


async def test_base_sin_la_clave_cuando_el_sitio_falla_no_esta_disponible(crear_api, sitio, url_db):
    sitio.caido = True
    with pytest.raises(FuenteNoDisponible):
        await crear_api(url_db).get_json(RUTA)


async def test_enfriamiento_cuando_el_sitio_falla_no_se_reintenta_durante_60_segundos(
    crear_api, sitio, relojes
):
    api = crear_api()
    await api.get_json(RUTA)
    relojes.avanzar(301)
    sitio.caido = True
    assert await api.get_json(RUTA) == {"version": 1}
    relojes.avanzar(59)
    assert await api.get_json(RUTA) == {"version": 1}
    assert len(sitio.pedidos) == 2  # el original y un solo intento fallido
    relojes.avanzar(2)
    sitio.caido = False
    sitio.cuerpo = {"version": 2}
    assert await api.get_json(RUTA) == {"version": 2}


async def test_enfriamiento_sin_copia_no_vuelve_a_pedir_al_sitio(crear_api, sitio):
    sitio.caido = True
    api = crear_api()
    for _ in range(3):
        with pytest.raises(FuenteNoDisponible):
            await api.get_json(RUTA)
    assert len(sitio.pedidos) == 1


async def test_clave_con_search_cuando_se_guarda_no_se_persiste(crear_api, sitio, url_db):
    api = crear_api(url_db)
    await api.get_json(RUTA, {"search": "texto de la persona"})
    await api.get_json(RUTA, {"per_page": 5})
    claves = [f.clave for f in await _filas(url_db)]
    assert len(claves) == 1 and "search" not in claves[0]
    sitio.caido = True
    with pytest.raises(FuenteNoDisponible):
        await crear_api(url_db).get_json(RUTA, {"search": "texto de la persona"})


async def test_escritura_cuando_hay_filas_de_mas_de_24_horas_se_podan(crear_api, relojes, url_db):
    api = crear_api(url_db)
    await api.get_json(RUTA)  # crea la tabla
    engine = create_async_engine(url_db)
    async with engine.begin() as conn:
        await conn.execute(insert(wordpress_cache).values(
            clave="vieja", cuerpo={"x": 1}, obtenido_en=relojes.pared - timedelta(hours=25)))
        await conn.execute(insert(wordpress_cache).values(
            clave="reciente", cuerpo={"x": 2}, obtenido_en=relojes.pared - timedelta(hours=23)))
    await engine.dispose()
    await api.get_json("/otra")
    claves = {f.clave for f in await _filas(url_db)}
    assert "vieja" not in claves and "reciente" in claves


async def test_escritura_cuando_la_clave_ya_existe_se_reemplaza(crear_api, sitio, relojes, url_db):
    api = crear_api(url_db)
    await api.get_json(RUTA)
    relojes.avanzar(301)
    sitio.cuerpo = {"version": 2}
    await api.get_json(RUTA)
    assert [f.cuerpo for f in await _filas(url_db)] == [{"version": 2}]


async def test_base_inaccesible_cuando_se_guarda_o_se_lee_la_api_sigue_con_memoria(
    crear_api, sitio, tmp_path
):
    inaccesible = f"sqlite+aiosqlite:///{tmp_path / 'no' / 'existe' / 'wp.db'}"
    api = crear_api(inaccesible)
    assert await api.get_json(RUTA) == {"version": 1}  # guardar falla y se ignora
    sitio.caido = True
    with pytest.raises(FuenteNoDisponible):  # leer falla y se ignora: sin copia
        await crear_api(inaccesible).get_json("/x")


async def test_instancia_compartida_cuando_se_inyecta_la_aplicacion_expone_la_misma(crear_api):
    from asistente.config import Settings
    from asistente.container import build_application
    from helpers import ScriptLLM

    api = crear_api()
    app = build_application(
        Settings(_env_file=None, gemini_api_key="x"), llm=ScriptLLM(lambda *a, **k: None), api=api
    )
    assert app.api is api


async def test_404_por_ruta_inexistente_cuando_hay_copia_se_sirve_la_copia(crear_api, sitio, relojes):
    api = crear_api()
    assert await api.get_json(RUTA) == {"version": 1}
    sitio.estado, sitio.cuerpo = 404, {"code": "rest_no_route"}
    relojes.avanzar(301)
    assert await api.get_json(RUTA) == {"version": 1}


async def test_404_por_ruta_inexistente_sin_copia_no_esta_disponible(crear_api, sitio):
    sitio.estado, sitio.cuerpo = 404, {"code": "rest_no_route"}
    with pytest.raises(FuenteNoDisponible):
        await crear_api().get_json(RUTA)


async def test_404_con_cuerpo_que_no_es_objeto_devuelve_none(crear_api, sitio):
    sitio.estado, sitio.cuerpo = 404, ["no", "es", "objeto"]
    assert await crear_api().get_json(RUTA) is None


async def test_cliente_cerrado_cuando_se_pide_no_esta_disponible(crear_api):
    api = crear_api()
    await api._http.aclose()
    with pytest.raises(FuenteNoDisponible):
        await api.get_json(RUTA)


async def test_memoria_cuando_una_entrada_pasa_las_24_horas_se_descarta_al_escribir(crear_api, sitio, relojes):
    api = crear_api()
    await api.get_json(RUTA, {"search": "vieja"})
    relojes.avanzar(86401)
    await api.get_json(RUTA, {"search": "nueva"})
    assert all("vieja" not in clave for clave in api._cache)


async def test_memoria_cuando_supera_el_tope_de_claves_descarta_las_mas_viejas(crear_api, sitio, monkeypatch):
    from asistente.infrastructure.wordpress import api as modulo

    monkeypatch.setattr(modulo, "MAX_CLAVES", 2)
    api = crear_api()
    for texto in ("a", "b", "c"):
        await api.get_json(RUTA, {"search": texto})
    assert len(api._cache) == 2
    assert all("'a'" not in clave for clave in api._cache)


async def test_enfriamiento_cuando_el_pedido_fallido_tarda_se_cuenta_desde_que_termino(crear_api, sitio, relojes):
    api = crear_api()

    def lento_y_caido(request):
        relojes.avanzar(100)  # el sitio tarda en fallar
        return httpx.Response(503)

    sitio.manejador = lento_y_caido
    with pytest.raises(FuenteNoDisponible):
        await api.get_json(RUTA)
    relojes.avanzar(30)  # 130 s tras el inicio, 30 s tras el fallo: sigue enfriando
    with pytest.raises(FuenteNoDisponible):
        await api.get_json(RUTA)
    assert len(sitio.pedidos) == 1


async def test_guardado_concurrente_cuando_varios_pedidos_fallan_a_la_vez_deja_una_sola_fila(
    crear_api, sitio, url_db, caplog
):
    import asyncio

    api = crear_api(url_db)
    await asyncio.gather(*(api.get_json(RUTA, {"per_page": 1}) for _ in range(8)))
    assert len(await _filas(url_db)) == 1
    assert "No se pudo guardar la copia" not in caplog.text
