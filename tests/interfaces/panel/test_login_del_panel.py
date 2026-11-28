"""Login, throttling, cookie de sesión, cambio de clave y salida del panel."""

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from asistente.infrastructure.meta import admin_usuarios
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore, verificar_clave
from asistente.interfaces import admin
from dobles_panel import (  # noqa: F401
    CLAVE_ADMIN, CLAVE_EDITORA, TOKEN, Panel, csrf_de, entrar, fallos_limpios, panel,
)

FIRMA_SESION = "clave-de-firma-inventada-para-las-pruebas"


@pytest.fixture
def reloj_admin(monkeypatch):
    reloj = [1000.0]
    monkeypatch.setattr(admin, "time", SimpleNamespace(monotonic=lambda: reloj[0], time=time.time))
    return reloj


# --- Entrar ------------------------------------------------------------------------------------------


async def test_login_cuando_la_clave_es_correcta_entrega_la_sesion_con_sus_cabeceras(panel):
    async with panel.http(panel.app()) as http:
        csrf = await entrar(http)
        pagina = await http.get("/admin/palabras")
    assert csrf and TOKEN not in pagina.text and http.cookies.get("admin_sesion")
    assert pagina.headers["cache-control"] == "no-store"
    assert "default-src 'self'" in pagina.headers["content-security-policy"]
    assert pagina.headers["x-content-type-options"] == "nosniff"
    assert pagina.headers["referrer-policy"] == "no-referrer"


async def test_login_cuando_la_clave_es_incorrecta_no_entrega_sesion(panel):
    async with panel.http(panel.app()) as http:
        r = await http.post("/admin/entrar", data={"usuario": "admin", "clave": "incorrecta"})
    assert r.status_code == 200 and "set-cookie" not in r.headers and "Usuario o clave incorrectos" in r.text


async def test_login_cuando_el_usuario_no_existe_no_entrega_sesion(panel):
    async with panel.http(panel.app()) as http:
        r = await http.post("/admin/entrar", data={"usuario": "nadie", "clave": CLAVE_ADMIN})
    assert r.status_code == 200 and "set-cookie" not in r.headers


async def test_login_cuando_la_pagina_se_pide_por_get_muestra_el_formulario(panel):
    async with panel.http(panel.app()) as http:
        r = await http.get("/admin/entrar")
    assert r.status_code == 200 and 'name="usuario"' in r.text


async def test_sesion_cuando_vence_redirige_a_entrar(panel, monkeypatch):
    async with panel.http(panel.app()) as http:
        await entrar(http)
        ahora = admin.time.time()
        monkeypatch.setattr(admin.time, "time", lambda: ahora + 8 * 3600 + 1)
        r = await http.get("/admin/palabras")
    assert r.status_code == 303 and r.headers["location"].endswith("/entrar")


async def test_sesion_con_firma_configurada_sobrevive_al_cambio_de_token_de_arranque(panel):
    async with panel.http(panel.app(admin_session_secret=FIRMA_SESION)) as http:
        await entrar(http)
        cookie = http.cookies.get(admin.COOKIE)
        config = await http.get("/admin/configuracion")
        assert FIRMA_SESION not in config.text

    nueva_app = panel.app(admin_token="", admin_session_secret=FIRMA_SESION)
    async with panel.http(nueva_app) as http:
        http.cookies.set(admin.COOKIE, cookie, path="/admin")
        assert (await http.get("/admin/palabras")).status_code == 200

    nueva_app = panel.app(admin_session_secret=FIRMA_SESION + "-rotada")
    async with panel.http(nueva_app) as http:
        http.cookies.set(admin.COOKIE, cookie, path="/admin")
        assert (await http.get("/admin/palabras")).headers["location"] == "/admin/entrar"


async def test_sesion_sin_firma_configurada_caduca_al_recrear_la_app(panel):
    async with panel.http(panel.app()) as http:
        await entrar(http)
        cookie = http.cookies.get(admin.COOKIE)

    async with panel.http(panel.app()) as http:
        http.cookies.set(admin.COOKIE, cookie, path="/admin")
        assert (await http.get("/admin/palabras")).headers["location"] == "/admin/entrar"
        await entrar(http)


@pytest.mark.parametrize("firma", [TOKEN, "firma-corta"])
def test_la_firma_configurada_debe_ser_extensa_y_distinta_del_token(panel, firma):
    with pytest.raises(ValueError, match="ADMIN_SESSION_SECRET") as error:
        panel.app(admin_session_secret=firma)
    assert firma not in str(error.value)


async def test_sesion_cuando_la_cookie_esta_alterada_redirige_a_entrar(panel):
    async with panel.http(panel.app()) as http:
        await entrar(http)
        http.cookies.set("admin_sesion", "a.b.c", path="/admin")
        r = await http.get("/admin/palabras")
        http.cookies.set("admin_sesion", "!!.firma.v2", path="/admin")
        r2 = await http.get("/admin/palabras")
    assert r.headers["location"].endswith("/entrar") and r2.headers["location"].endswith("/entrar")


# --- Throttling --------------------------------------------------------------------------------------


async def test_login_tras_fallos_seguidos_responde_demasiados_intentos(panel):
    async with panel.http(panel.app()) as http:
        for _ in range(3):
            await http.post("/admin/entrar", data={"usuario": "nadie", "clave": "incorrecta"})
        bloqueado = await http.post("/admin/entrar", data={"usuario": "nadie", "clave": "incorrecta"})
    assert "Demasiados intentos" in bloqueado.text
    assert admin._fallos[("127.0.0.1", "nadie")][1] > 0


async def test_login_cuando_cinco_fallos_bloquean_la_ip_otra_ip_puede_entrar(panel, reloj_admin):
    app = panel.app()
    async with panel.http(app, ip="10.0.0.1") as bloqueado:
        for intento, espera in enumerate((2, 4, 8, 16, 32), start=1):
            ahora = reloj_admin[0]
            fallo = await bloqueado.post("/admin/entrar", data={"usuario": "admin", "clave": "incorrecta"})
            assert "Usuario o clave incorrectos" in fallo.text
            if intento < 5:
                reloj_admin[0] += espera + 0.5
        for usuario, clave in (("admin", CLAVE_ADMIN), ("editora", CLAVE_EDITORA)):
            r = await bloqueado.post("/admin/entrar", data={"usuario": usuario, "clave": clave})
            assert "Demasiados intentos" in r.text
    async with panel.http(app, ip="10.0.0.2") as otro:
        r = await otro.post("/admin/entrar", data={"usuario": "admin", "clave": CLAVE_ADMIN})
        assert r.status_code == 303 and r.headers["location"].endswith("/palabras")
        assert admin._fallos[("10.0.0.1", "admin")][:2] == (5, ahora + 32)
        assert admin._fallos[("10.0.0.1",)][:2] == (5, ahora + 32)
        assert (await otro.get("/admin/palabras")).status_code == 200


async def test_login_cuando_pasan_quince_minutos_sin_fallos_reinicia_la_cuenta(panel, reloj_admin):
    app = panel.app()
    async with panel.http(app, ip="10.0.0.1") as c1:
        await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})
        reloj_admin[0] = 1002.5
        await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})
        reloj_admin[0] = 1902
        fallo = await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})
        assert "Usuario o clave incorrectos" in fallo.text
        assert admin._fallos[("10.0.0.1", "viejo")][:2] == (3, 1910)
        reloj_admin[0] = 2802
        await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})
        assert admin._fallos[("10.0.0.1", "viejo")] == admin._fallos[("10.0.0.1",)] == (1, 2804, 2802)
    reloj_admin[0] = 3702
    async with panel.http(app, ip="10.0.0.2") as c2:
        await c2.post("/admin/entrar", data={"usuario": "reciente", "clave": "incorrecta"})
    assert set(admin._fallos) == {("10.0.0.2", "reciente"), ("10.0.0.2",)}


async def test_login_cuando_se_supera_el_tope_de_fallos_expulsa_los_mas_viejos(panel, reloj_admin):
    anteriores = [(f"ip-{i}",) for i in range(4096)]
    admin._fallos.update(dict.fromkeys(anteriores, (1, 0, reloj_admin[0] - 10)))
    async with panel.http(panel.app(), ip="10.0.0.1") as http:
        r = await http.post("/admin/entrar", data={"usuario": "nadie", "clave": "incorrecta"})
    assert "Usuario o clave incorrectos" in r.text
    assert set(admin._fallos) == set(anteriores[2:]) | {("10.0.0.1",), ("10.0.0.1", "nadie")}


async def test_login_cuando_hay_un_intento_en_curso_reserva_cuenta_e_ip_y_limita_verificaciones(panel, monkeypatch):
    en_consulta, cuatro, cinco, consultar = asyncio.Event(), asyncio.Event(), asyncio.Event(), asyncio.Event()
    terminar = threading.Event()
    loop = asyncio.get_running_loop()
    llamadas = []
    app = panel.app()

    async def obtener(self, nombre):
        if nombre == "primera":
            en_consulta.set()
            await consultar.wait()
        return {"activo": True, "hash_clave": nombre}

    def verificar(clave, nombre):
        llamadas.append(nombre)
        if len(llamadas) == 4:
            loop.call_soon_threadsafe(cuatro.set)
        if len(llamadas) == 5:
            loop.call_soon_threadsafe(cinco.set)
        terminar.wait(5)
        return False

    async def intentar(nombre, ip):
        async with panel.http(app, ip=ip) as http:
            return await http.post("/admin/entrar", data={"usuario": nombre, "clave": "incorrecta"})

    monkeypatch.setattr(AdminUsuarioStore, "obtener", obtener)
    monkeypatch.setattr(admin, "verificar_clave", verificar)
    primera = asyncio.create_task(intentar("primera", "10.0.0.1"))
    otros = []
    try:
        await asyncio.wait_for(en_consulta.wait(), 2)
        for nombre, ip in (("PRIMERA", "10.0.0.1"), ("otra", "10.0.0.1")):
            assert "Demasiados intentos" in (await intentar(nombre, ip)).text
        consultar.set()
        otros = [asyncio.create_task(intentar("PRIMERA", f"10.0.1.{i}")) for i in range(4)]
        await asyncio.wait_for(cuatro.wait(), 2)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(cinco.wait(), 0.05)
    finally:
        consultar.set()
        terminar.set()
        await asyncio.gather(primera, *otros)
    assert len(llamadas) == 5


# --- Panel sin usuarios y arranque con ADMIN_TOKEN ---------------------------------------------------


@pytest.mark.parametrize("estado", ["sin-usuarios", "inactivo", "activo"])
async def test_panel_sin_token_requiere_al_menos_un_usuario_activo(tmp_path, estado):
    url = f"sqlite+aiosqlite:///{tmp_path / 'sin-token.db'}"
    p = Panel(url)
    app = p.app(admin_token="")
    usuarios = AdminUsuarioStore(url)
    app.state.admin_usuarios = usuarios
    try:
        if estado != "sin-usuarios":
            await usuarios.crear("admin", CLAVE_ADMIN, "admin")
        if estado == "inactivo":
            await usuarios.desactivar("admin")
        async with p.http(app) as http:
            pagina = await http.get("/admin/entrar")
            ingreso = await http.post("/admin/entrar", data={"usuario": "admin", "clave": CLAVE_ADMIN})
            if estado == "activo":
                assert pagina.status_code == 200 and ingreso.status_code == 303
                assert (await http.get("/admin/palabras")).status_code == 200
            else:
                assert pagina.status_code == ingreso.status_code == 404
                assert (await http.get("/admin/palabras")).status_code == 404
    finally:
        await p.cerrar()


async def test_arranque_con_admin_token_obliga_a_cambiar_la_clave_y_el_token_deja_de_servir(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'arranque.db'}"
    p = Panel(url)
    app = p.app()
    try:
        async with p.http(app) as http:
            r = await http.post("/admin/entrar", data={"usuario": "admin", "clave": TOKEN})
            assert r.status_code == 303 and r.headers["location"].endswith("/clave")
            assert (await http.get("/admin/palabras")).headers["location"].endswith("/clave")
            csrf = csrf_de((await http.get("/admin/clave")).text)
            cambio = await http.post("/admin/clave", data={
                "csrf": csrf, "actual": TOKEN, "nueva": "clave-definitiva-larga", "repetir": "clave-definitiva-larga"})
            assert cambio.status_code == 303 and cambio.headers["location"].endswith("/palabras")
            assert (await http.get("/admin/palabras")).status_code == 200
        async with p.http(app) as nuevo:
            con_token = await nuevo.post("/admin/entrar", data={"usuario": "admin", "clave": TOKEN})
            assert con_token.status_code == 200 and "set-cookie" not in con_token.headers
            assert (await nuevo.get("/admin/palabras")).headers["location"].endswith("/entrar")
        usuarios = AdminUsuarioStore(url)
        cuenta = await usuarios.obtener("admin")
        await usuarios.close()
        assert verificar_clave("clave-definitiva-larga", cuenta["hash_clave"])
        assert not verificar_clave(TOKEN, cuenta["hash_clave"])
    finally:
        await p.cerrar()


# --- Cambio de clave ---------------------------------------------------------------------------------


@pytest.mark.parametrize("datos", [
    {"actual": "otra-clave-equivocada", "nueva": "clave-definitiva-larga", "repetir": "clave-definitiva-larga"},
    {"actual": CLAVE_EDITORA, "nueva": "corta", "repetir": "corta"},
    {"actual": CLAVE_EDITORA, "nueva": "clave-definitiva-larga", "repetir": "otra-distinta-larga"},
    {"actual": CLAVE_EDITORA, "nueva": TOKEN, "repetir": TOKEN},
], ids=["actual-incorrecta", "demasiado-corta", "no-coincide", "igual-al-token"])
async def test_cambio_de_clave_cuando_los_datos_son_invalidos_responde_400_y_no_cambia(panel, datos):
    async with panel.http(panel.app()) as http:
        csrf = await entrar(http, "editora", CLAVE_EDITORA)
        r = await http.post("/admin/clave", data={"csrf": csrf, **datos})
    assert r.status_code == 400 and "al menos" in r.text
    usuarios = AdminUsuarioStore(panel.url)
    cuenta = await usuarios.obtener("editora")
    await usuarios.close()
    assert verificar_clave(CLAVE_EDITORA, cuenta["hash_clave"])


async def test_cambio_de_clave_cuando_los_datos_son_validos_guarda_y_mantiene_la_sesion(panel):
    async with panel.http(panel.app()) as http:
        csrf = await entrar(http, "editora", CLAVE_EDITORA)
        r = await http.post("/admin/clave", data={
            "csrf": csrf, "actual": CLAVE_EDITORA, "nueva": "clave-nueva-larga", "repetir": "clave-nueva-larga"})
        assert r.status_code == 303 and r.headers["location"].endswith("/palabras")
        assert (await http.get("/admin/palabras")).status_code == 200


async def test_cambio_de_clave_revoca_las_otras_sesiones_de_la_cuenta(panel):
    app = panel.app(admin_session_secret=FIRMA_SESION)
    async with panel.http(app) as actual, panel.http(app) as anterior:
        csrf = await entrar(actual, "editora", CLAVE_EDITORA)
        await entrar(anterior, "editora", CLAVE_EDITORA)
        cookie_anterior = anterior.cookies.get(admin.COOKIE)
        cuenta = await app.state.admin_usuarios.obtener("editora")
        contenido = admin._decodificar(cookie_anterior.split(".")[0])
        assert all(secreto not in contenido for secreto in (cuenta["hash_clave"], CLAVE_EDITORA, FIRMA_SESION, TOKEN))
        nueva = "clave-nueva-de-la-editora"
        r = await actual.post("/admin/clave", data={
            "csrf": csrf, "actual": CLAVE_EDITORA, "nueva": nueva, "repetir": nueva,
        })
        assert r.headers["location"] == "/admin/palabras"
        assert (await actual.get("/admin/palabras")).status_code == 200
        assert (await anterior.get("/admin/palabras")).headers["location"] == "/admin/entrar"

    nueva_app = panel.app(admin_session_secret=FIRMA_SESION)
    async with panel.http(nueva_app) as http:
        http.cookies.set(admin.COOKIE, cookie_anterior, path="/admin")
        assert (await http.get("/admin/palabras")).headers["location"] == "/admin/entrar"
        await entrar(http, "editora", nueva)


@pytest.mark.parametrize("desactivar", [False, True], ids=["reinicio", "reactivacion"])
async def test_reinicio_de_clave_revoca_sesiones_aunque_se_reutilice_la_clave(panel, desactivar):
    app = panel.app(admin_session_secret=FIRMA_SESION)
    async with panel.http(app) as responsable, panel.http(app) as editora:
        csrf = await entrar(responsable)
        await entrar(editora, "editora", CLAVE_EDITORA)
        if desactivar:
            baja = await responsable.post("/admin/usuarios/desactivar", data={"csrf": csrf, "usuario": "editora"})
            assert baja.headers["location"] == "/admin/usuarios"
            assert (await editora.get("/admin/palabras")).headers["location"] == "/admin/entrar"
        reinicio = await responsable.post("/admin/usuarios/reiniciar", data={
            "csrf": csrf, "usuario": "editora", "clave": CLAVE_EDITORA,
        })
        assert reinicio.headers["location"] == "/admin/usuarios"
        assert (await responsable.get("/admin/usuarios")).status_code == 200
        assert (await editora.get("/admin/palabras")).headers["location"] == "/admin/entrar"
        await entrar(editora, "editora", CLAVE_EDITORA)


async def test_cambio_de_clave_cuando_la_cuenta_se_desactivo_redirige_a_entrar(panel):
    async with panel.http(panel.app()) as http:
        csrf = await entrar(http, "editora", CLAVE_EDITORA)
        usuarios = AdminUsuarioStore(panel.url)
        await usuarios.desactivar("editora")
        await usuarios.close()
        r = await http.post("/admin/clave", data={"csrf": csrf, "actual": CLAVE_EDITORA, "nueva": "x" * 12, "repetir": "x" * 12})
    # La sesión ya no vale: el panel la manda a entrar antes de mirar la clave.
    assert r.status_code == 303 and r.headers["location"].endswith("/entrar")


@pytest.mark.parametrize("baja", [True, False], ids=["baja", "otra-clave"])
async def test_cambio_de_clave_cuando_hay_un_cambio_concurrente_lo_respeta(panel, monkeypatch, baja):
    app = panel.app()
    async with panel.http(app) as http:
        clave_nueva, clave_concurrente = "clave-definitiva-larga", "clave-del-reinicio"
        csrf = await entrar(http, "editora", CLAVE_EDITORA)
        usuarios = app.state.admin_usuarios
        to_thread = admin_usuarios.asyncio.to_thread

        async def calcular_con_cambio_concurrente(funcion, clave):
            calculado = await to_thread(funcion, clave)
            if clave == clave_nueva:
                if baja:
                    assert await usuarios.desactivar("editora")
                else:
                    assert await usuarios.cambiar_clave("editora", clave_concurrente)
            return calculado

        monkeypatch.setattr(admin_usuarios, "asyncio", SimpleNamespace(to_thread=calcular_con_cambio_concurrente))
        r = await http.post("/admin/clave", data={
            "csrf": csrf, "actual": CLAVE_EDITORA, "nueva": clave_nueva, "repetir": clave_nueva})
        despues = await usuarios.obtener("editora")
        assert despues["activo"] == (not baja)
        assert verificar_clave(CLAVE_EDITORA if baja else clave_concurrente, despues["hash_clave"])
        assert r.status_code == 303 and r.headers["location"] == "/admin/entrar" and "set-cookie" not in r.headers


# --- Cookie y salida ---------------------------------------------------------------------------------


def _cookie(r) -> str:
    return r.headers["set-cookie"].lower()


async def test_cookie_cuando_es_produccion_por_http_va_con_secure(panel):
    async with panel.http(panel.app(entorno="produccion"), base="http://prueba") as http:
        r = await http.post("/admin/entrar", data={"usuario": "admin", "clave": CLAVE_ADMIN})
    c = _cookie(r)
    assert all(x in c for x in ("secure", "httponly", "samesite=strict", "path=/admin"))


async def test_cookie_cuando_es_desarrollo_por_http_no_lleva_secure_y_el_login_funciona(panel):
    async with panel.http(panel.app(entorno="desarrollo"), base="http://prueba") as http:
        r = await http.post("/admin/entrar", data={"usuario": "admin", "clave": CLAVE_ADMIN})
        assert "secure" not in _cookie(r) and "httponly" in _cookie(r)
        assert (await http.get("/admin/palabras")).status_code == 200


async def test_cookie_cuando_es_desarrollo_por_https_va_con_secure(panel):
    async with panel.http(panel.app(entorno="desarrollo"), base="https://prueba") as http:
        r = await http.post("/admin/entrar", data={"usuario": "admin", "clave": CLAVE_ADMIN})
    assert "secure" in _cookie(r)


@pytest.mark.parametrize("entorno,base,secure", [
    ("produccion", "https://prueba", True), ("desarrollo", "http://prueba", False), ("desarrollo", "https://prueba", True),
])
async def test_salir_borra_la_cookie_con_los_mismos_flags_que_al_entrar(panel, entorno, base, secure):
    async with panel.http(panel.app(entorno=entorno), base=base) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/salir", data={"csrf": csrf})
    c = _cookie(r)
    assert r.status_code == 303 and r.headers["location"] == "/admin/entrar"
    assert "admin_sesion=" in c and "max-age=0" in c and "path=/admin" in c
    assert "httponly" in c and "samesite=strict" in c and ("secure" in c) is secure


async def test_salir_cuando_falta_el_csrf_se_rechaza(panel):
    async with panel.http(panel.app()) as http:
        await entrar(http)
        r = await http.post("/admin/salir", data={})
    assert r.status_code == 403
