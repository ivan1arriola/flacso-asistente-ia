"""get_json_paginado: consolida las páginas de un endpoint y las cachea como una sola lista."""

import httpx
import pytest

from asistente.domain.ports import FuenteNoDisponible

RUTA = "/wp-json/flacso/v1/cohortes"


def _paginas(sitio, paginas: list[list], total: str | None = None, fallar_desde: int | None = None):
    def manejador(request: httpx.Request) -> httpx.Response:
        n = int(request.url.params["page"])
        if fallar_desde is not None and n >= fallar_desde:
            return httpx.Response(500)
        if n > len(paginas):
            return httpx.Response(400, json={"code": "rest_post_invalid_page_number"})
        return httpx.Response(200, json=paginas[n - 1], headers={"X-WP-TotalPages": total} if total else {})

    sitio.manejador = manejador


async def test_paginado_con_header_cuando_hay_varias_paginas_se_consolidan_y_se_cachean(crear_api, sitio):
    _paginas(sitio, [[1, 2], [3, 4], [5]], total="3")
    api = crear_api()
    assert await api.get_json_paginado(RUTA, {"per_page": 2}) == [1, 2, 3, 4, 5]
    assert len(sitio.pedidos) == 3
    assert await api.get_json_paginado(RUTA, {"per_page": 2}) == [1, 2, 3, 4, 5]
    assert len(sitio.pedidos) == 3


async def test_paginado_sin_header_cuando_una_pagina_viene_corta_se_detiene(crear_api, sitio):
    _paginas(sitio, [[1, 2], [3]])
    assert await crear_api().get_json_paginado(RUTA, {"per_page": 2}) == [1, 2, 3]
    assert len(sitio.pedidos) == 2


async def test_paginado_sin_header_cuando_la_ultima_pagina_viene_llena_la_pagina_inexistente_termina(
    crear_api, sitio
):
    _paginas(sitio, [[1, 2], [3, 4]])
    assert await crear_api().get_json_paginado(RUTA, {"per_page": 2}) == [1, 2, 3, 4]
    assert len(sitio.pedidos) == 3


async def test_paginado_con_header_ilegible_cuando_llega_se_trata_como_ausente(crear_api, sitio):
    _paginas(sitio, [[1, 2], [3]], total="muchas")
    assert await crear_api().get_json_paginado(RUTA, {"per_page": 2}) == [1, 2, 3]


async def test_paginado_cuando_hay_mas_paginas_que_el_tope_se_corta_en_el_tope(crear_api, sitio):
    _paginas(sitio, [[1], [2], [3], [4], [5]], total="50")
    assert await crear_api().get_json_paginado(RUTA, {"per_page": 1}, max_paginas=3) == [1, 2, 3]
    assert len(sitio.pedidos) == 3


async def test_paginado_cuando_falla_la_pagina_2_se_usa_la_copia_consolidada_anterior(
    crear_api, sitio, relojes
):
    _paginas(sitio, [[1, 2], [3]], total="2")
    api = crear_api()
    assert await api.get_json_paginado(RUTA, {"per_page": 2}) == [1, 2, 3]
    relojes.avanzar(301)
    _paginas(sitio, [[1, 2], [3]], total="2", fallar_desde=2)
    assert await api.get_json_paginado(RUTA, {"per_page": 2}) == [1, 2, 3]


async def test_paginado_cuando_falla_la_pagina_1_sin_copia_no_esta_disponible(crear_api, sitio):
    sitio.caido = True
    with pytest.raises(FuenteNoDisponible):
        await crear_api().get_json_paginado(RUTA, {"per_page": 2})


async def test_paginado_cuando_la_pagina_1_da_404_devuelve_none(crear_api, sitio):
    sitio.estado = 404
    assert await crear_api().get_json_paginado(RUTA) is None


async def test_paginado_cuando_la_respuesta_no_es_una_lista_se_devuelve_tal_cual(crear_api, sitio):
    sitio.cuerpo = {"items": []}
    assert await crear_api().get_json_paginado(RUTA) == {"items": []}


async def test_paginado_cuando_se_reinicia_sirve_la_lista_consolidada_de_la_base(
    crear_api, sitio, relojes, url_db
):
    _paginas(sitio, [[1, 2], [3]], total="2")
    await crear_api(url_db).get_json_paginado(RUTA, {"per_page": 2})
    relojes.avanzar(400)
    sitio.manejador = lambda request: httpx.Response(503)
    assert await crear_api(url_db).get_json_paginado(RUTA, {"per_page": 2}) == [1, 2, 3]


async def test_paginado_cuando_el_plugin_ignora_page_no_duplica_y_se_detiene(crear_api, sitio):
    _paginas(sitio, [[{"id": 1}, {"id": 2}]] * 5)
    sitio_manejador = sitio.manejador
    sitio.manejador = lambda r: sitio_manejador(httpx.Request("GET", str(r.url.copy_set_param("page", "1"))))
    assert await crear_api().get_json_paginado(RUTA, {"per_page": 2}) == [{"id": 1}, {"id": 2}]
    assert len(sitio.pedidos) == 2


async def test_paginado_cuando_una_pagina_repite_algunos_ids_se_quitan_los_repetidos(crear_api, sitio):
    _paginas(sitio, [[{"id": 1}, {"id": 2}], [{"id": 2}, {"id": 3}], [{"id": 4}]])
    assert await crear_api().get_json_paginado(RUTA, {"per_page": 2}) == [
        {"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}]
