"""`asistente-config`: preparar y aplicar cambios de Gemini sin exponer ni romper nada.

Todo ocurre en carpetas temporales y con un doble del servidor: nunca se toca un `.env` real, ni se
llama a Gemini o a Docker.
"""

import os
import stat
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from asistente.config import Settings
from asistente.operacion.aplicar import ErrorServicio, ErrorSonda, aplicar
from asistente.operacion.archivo_env import ArchivoEnv, escribir_atomico
from asistente.operacion.cli import main
from asistente.operacion.pendiente import Pendiente
from asistente.operacion.variables import (
    ErrorConfiguracion,
    enmascarar,
    validar_cambios,
    validar_con_settings,
)

CLAVE_VIEJA = "AIzaSyClaveVieja1234567890abcdef0000"
CLAVE_NUEVA = "AIzaSyClaveNueva9876543210zyxwvu1111"
PRIVADO = pytest.mark.skipif(os.name == "nt", reason="los permisos POSIX no se pueden comprobar en Windows")

ENV = (
    "# Configuración del asistente\n"
    "DATABASE_URL=postgresql+asyncpg://usuario:contrasena-secreta@db:5432/asistente\n"
    f"GEMINI_API_KEY={CLAVE_VIEJA}\n"
    "GEMINI_MODEL=gemini-3.5-flash-lite\n"
    "GEMINI_THINKING_LEVEL=minimal\n"
    "META_SEND_ENABLED=false\n"
)


@pytest.fixture
def env(tmp_path: Path) -> Path:
    ruta = tmp_path / ".env"
    ruta.write_bytes(ENV.encode())
    return ruta


class EntornoFalso:
    """Doble de Gemini, Docker y la salud del servicio."""

    def __init__(self, sano=(True,), sonda_falla=None, recrear_falla=False):
        self._sano = list(sano)
        self._sonda_falla = sonda_falla
        self._recrear_falla = recrear_falla
        self.sondas: list[tuple[str, str]] = []
        self.recreaciones = 0
        self._reloj = datetime(2026, 11, 1, 12, 0, 0)

    def sonda_gemini(self, clave, modelo, nivel):
        self.sondas.append((clave, modelo))
        if self._sonda_falla:
            raise ErrorSonda(f"{modelo}: HTTP {self._sonda_falla}")

    def recrear(self):
        self.recreaciones += 1
        if self._recrear_falla:
            raise ErrorServicio("docker compose terminó con código 1")

    def esta_sano(self):
        return self._sano.pop(0) if self._sano else True

    def ahora(self):
        self._reloj += timedelta(seconds=1)  # cada respaldo con su propio nombre
        return self._reloj

    def usuario(self):
        return "operador"


def preparar(env: Path, **cambios) -> str:
    pendiente = Pendiente(env)
    pendiente.guardar(cambios)
    return pendiente.huella()


# --- La lista cerrada y la validación ----------------------------------------------------------


@pytest.mark.parametrize("variable", ["META_SEND_ENABLED", "DATABASE_URL", "FLACSO_INQUIRIES_TOKEN", "META_VERIFY_TOKEN"])
def test_solo_se_pueden_cambiar_las_variables_de_gemini(variable):
    with pytest.raises(ErrorConfiguracion, match="no permitida"):
        validar_cambios({variable: "x"})


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("GEMINI_MODEL", "gemini-3.5\nMETA_SEND_ENABLED=true"),  # inyección de una variable nueva
        ("GEMINI_MODEL", "modelo con espacios"),
        ("GEMINI_MODEL", "../../etc/passwd"),
        ("GEMINI_MODEL", ""),
        ("GEMINI_FALLBACK_MODEL", "x\r\nGEMINI_API_KEY=otra"),
        ("GEMINI_API_KEY", CLAVE_NUEVA + "\nMETA_SEND_ENABLED=true"),
        ("GEMINI_API_KEY", "corta"),
        ("GEMINI_API_KEY", "con=igual" + "a" * 20),
        ("GEMINI_API_KEY", 'con"comillas' + "a" * 20),
        ("GEMINI_THINKING_LEVEL", "enorme"),
    ],
)
def test_un_valor_peligroso_o_mal_formado_se_rechaza_sin_repetirlo(variable, valor):
    with pytest.raises(ErrorConfiguracion) as error:
        validar_cambios({variable: valor})
    assert valor.strip()[:12] not in str(error.value) or valor.strip() == ""


def test_el_respaldo_puede_quedar_vacio_para_quitarlo():
    assert validar_cambios({"GEMINI_FALLBACK_MODEL": ""}) == {"GEMINI_FALLBACK_MODEL": ""}


def test_se_valida_con_el_mismo_settings_del_servicio():
    validar_con_settings({"GEMINI_MODEL": "gemini-3.5-flash", "GEMINI_THINKING_LEVEL": "low"})
    with pytest.raises(ErrorConfiguracion, match="GEMINI_THINKING_LEVEL") as error:
        validar_con_settings({"GEMINI_THINKING_LEVEL": "enorme"})
    assert "enorme" not in str(error.value)


def test_una_clave_solo_muestra_sus_ultimos_cuatro_caracteres():
    assert enmascarar(CLAVE_VIEJA, secreta=True) == "…0000"
    assert enmascarar("corta", secreta=True) == "…"
    assert enmascarar("", secreta=True) == "(vacío)"
    assert enmascarar("gemini-3.5-flash", secreta=False) == "gemini-3.5-flash"


def test_settings_no_muestra_la_clave_en_su_representacion():
    settings = Settings(_env_file=None, gemini_api_key=CLAVE_VIEJA)
    assert CLAVE_VIEJA not in repr(settings) and CLAVE_VIEJA not in str(settings)
    assert settings.gemini_api_key.get_secret_value() == CLAVE_VIEJA
    assert not Settings(_env_file=None).gemini_api_key  # vacía = falsa, como antes


# --- Leer y modificar el archivo ---------------------------------------------------------------------------


def test_modificar_conserva_comentarios_orden_y_las_demas_variables(env):
    nuevo = ArchivoEnv.leer(env).con_cambios({"GEMINI_MODEL": "gemini-3.5-flash"}).texto()
    assert nuevo == ENV.replace("GEMINI_MODEL=gemini-3.5-flash-lite", "GEMINI_MODEL=gemini-3.5-flash")


def test_una_variable_que_falta_se_agrega_al_final(env):
    nuevo = ArchivoEnv.leer(env).con_cambios({"GEMINI_FALLBACK_MODEL": "gemini-3.5-flash"}).texto()
    assert nuevo == ENV + "GEMINI_FALLBACK_MODEL=gemini-3.5-flash\n"


def test_un_comentario_con_el_mismo_nombre_no_se_toca(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_bytes(b"# GEMINI_MODEL=viejo\nGEMINI_MODEL=actual\n")  # bytes: sin traducir saltos de línea
    assert ArchivoEnv.leer(ruta).con_cambios({"GEMINI_MODEL": "nuevo"}).texto() == "# GEMINI_MODEL=viejo\nGEMINI_MODEL=nuevo\n"


def test_se_respeta_el_fin_de_linea_del_archivo(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_bytes(b"GEMINI_MODEL=a\r\nOTRA=1\r\n")
    assert ArchivoEnv.leer(ruta).con_cambios({"GEMINI_MODEL": "b"}).texto() == "GEMINI_MODEL=b\r\nOTRA=1\r\n"


def test_una_variable_repetida_es_ambigua_y_se_rechaza(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_text("GEMINI_MODEL=a\nGEMINI_MODEL=b\n")
    with pytest.raises(ErrorConfiguracion, match="más de una vez"):
        ArchivoEnv.leer(ruta).con_cambios({"GEMINI_MODEL": "c"})


def test_un_archivo_inexistente_no_se_lee(tmp_path):
    with pytest.raises(ErrorConfiguracion, match="no existe"):
        ArchivoEnv.leer(tmp_path / "no-existe")


def test_un_archivo_que_no_esta_en_utf8_da_un_error_claro_y_no_un_traceback(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_bytes("# Configuración\n".encode("latin-1"))
    with pytest.raises(ErrorConfiguracion, match="UTF-8"):
        ArchivoEnv.leer(ruta)


@PRIVADO
def test_la_escritura_es_atomica_y_de_uso_privado(tmp_path):
    ruta = tmp_path / "salida"
    escribir_atomico(ruta, b"datos exactos\r\n")
    assert ruta.read_bytes() == b"datos exactos\r\n"
    assert stat.S_IMODE(ruta.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["salida"]  # sin temporales


# --- Cambios pendientes ---------------------------------------------------------------------------------------


@PRIVADO
def test_el_pendiente_es_privado_y_acumula_cambios(env):
    pendiente = Pendiente(env)
    pendiente.guardar({"GEMINI_MODEL": "gemini-3.5-flash"})
    pendiente.guardar({"GEMINI_THINKING_LEVEL": "low"})
    assert pendiente.leer() == {"GEMINI_MODEL": "gemini-3.5-flash", "GEMINI_THINKING_LEVEL": "low"}
    assert stat.S_IMODE(pendiente.ruta.stat().st_mode) == 0o600


def test_la_huella_cambia_cuando_cambia_el_pendiente(env):
    pendiente = Pendiente(env)
    pendiente.guardar({"GEMINI_MODEL": "gemini-3.5-flash"})
    primera = pendiente.huella()
    assert pendiente.huella() == primera
    pendiente.guardar({"GEMINI_MODEL": "gemini-3.6-flash"})
    assert pendiente.huella() != primera


def test_un_pendiente_editado_a_mano_se_vuelve_a_validar(env):
    pendiente = Pendiente(env)
    pendiente.ruta.write_text("META_SEND_ENABLED=true\n")
    with pytest.raises(ErrorConfiguracion, match="no permitida"):
        pendiente.leer()


def test_la_comparacion_enmascara_las_claves(env):
    pendiente = Pendiente(env)
    pendiente.guardar({"GEMINI_API_KEY": CLAVE_NUEVA, "GEMINI_MODEL": "gemini-3.5-flash"})
    filas = {nombre: (antes, despues) for nombre, antes, despues in pendiente.comparar_con_activa()}
    assert filas["GEMINI_API_KEY"] == ("…0000", "…1111")
    assert filas["GEMINI_MODEL"] == ("gemini-3.5-flash-lite", "gemini-3.5-flash")


# --- El comando: preparar, ver, estado ------------------------------------------------------------------------------


def correr(env, *argumentos, **inyectados):
    salida: list[str] = []
    codigo = main(["--env", str(env), *argumentos], salida=salida.append, **inyectados)
    return codigo, "\n".join(salida)


def test_set_prepara_el_cambio_sin_tocar_la_configuracion_activa(env):
    antes = env.read_bytes()
    codigo, texto = correr(env, "set", "--modelo", "gemini-3.5-flash", "--razonamiento", "low")
    assert codigo == 0 and "no se aplicó nada" in texto
    assert env.read_bytes() == antes
    assert Pendiente(env).leer() == {"GEMINI_MODEL": "gemini-3.5-flash", "GEMINI_THINKING_LEVEL": "low"}


def test_la_clave_se_pide_por_entrada_oculta_y_nunca_se_muestra(env):
    codigo, texto = correr(env, "set", "--clave", pedir_clave=lambda _: CLAVE_NUEVA)
    assert codigo == 0 and CLAVE_NUEVA not in texto
    codigo, texto = correr(env, "show")
    assert "…1111" in texto and CLAVE_NUEVA not in texto and "…0000" in texto


def test_la_clave_tambien_puede_venir_de_la_entrada_estandar(env):
    correr(env, "set", "--clave-stdin", leer_entrada=lambda: CLAVE_NUEVA + "\n")
    assert Pendiente(env).leer() == {"GEMINI_API_KEY": CLAVE_NUEVA}


@pytest.mark.parametrize(
    "argumentos",
    [
        (),
        ("--clave", "--clave-stdin"),
        ("--respaldo", "gemini-x", "--sin-respaldo"),
        ("--modelo", "gemini\nMETA_SEND_ENABLED=true"),
    ],
)
def test_set_rechaza_pedidos_incompletos_o_peligrosos(env, argumentos):
    codigo, texto = correr(env, "set", *argumentos, pedir_clave=lambda _: CLAVE_NUEVA, leer_entrada=lambda: CLAVE_NUEVA)
    assert codigo == 1 and texto.startswith("Error:")
    assert not Pendiente(env).existe()


def test_sin_respaldo_deja_el_respaldo_vacio(env):
    correr(env, "set", "--sin-respaldo")
    assert Pendiente(env).leer() == {"GEMINI_FALLBACK_MODEL": ""}


def test_show_sin_cambios_y_descartar(env):
    assert correr(env, "show")[1] == "No hay cambios pendientes."
    correr(env, "set", "--modelo", "gemini-3.5-flash")
    _, texto = correr(env, "show")
    assert "Huella:" in texto
    assert "GEMINI_MODEL" in texto and "->" in texto
    assert texto.encode("cp1252")
    correr(env, "descartar")
    assert not Pendiente(env).existe()


def _responde(salud=200, lista=(503, "Integración desactivada")):
    def obtener(url, timeout):
        if url.endswith("/health"):
            return httpx.Response(salud, json={"status": "ok"})
        codigo, detalle = lista
        return httpx.Response(codigo, json={"detail": detalle} if codigo != 200 else {"status": "ready"})

    return obtener


def test_status_resume_el_estado_sin_secretos_y_entiende_que_meta_este_apagado(env):
    codigo, texto = correr(env, "status", obtener=_responde())
    assert codigo == 0
    assert "clave configurada (…0000)" in texto and "modelo: gemini-3.5-flash-lite" in texto
    assert "modo prueba" in texto and "Meta: Instagram no | Messenger no | envíos no" in texto
    assert "esperado: Meta está desactivado" in texto
    assert CLAVE_VIEJA not in texto and "contrasena-secreta" not in texto  # ni la clave ni la contraseña de la base
    assert "postgresql+asyncpg" in texto  # de la base solo se dice el tipo


def test_status_avisa_si_el_servicio_no_responde_o_falta_la_clave(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_text("GEMINI_MODEL=gemini-3.5-flash\n")

    def caido(url, timeout):
        raise httpx.ConnectError("sin conexión")

    texto = correr(ruta, "status", obtener=caido)[1]
    assert "clave FALTA" in texto and "No responde en" in texto and "en memoria" in texto


# --- Aplicar ------------------------------------------------------------------------------------------------------------


def test_aplicar_valida_respalda_escribe_recrea_y_limpia(env):
    original = env.read_bytes()
    huella = preparar(env, GEMINI_API_KEY=CLAVE_NUEVA, GEMINI_MODEL="gemini-3.5-flash", GEMINI_FALLBACK_MODEL="gemini-3.5-flash-lite")
    entorno = EntornoFalso()
    avisos: list[str] = []
    resultado = aplicar(env, huella, entorno, avisar=avisos.append)

    assert resultado.estado == "aplicado"
    activo = ArchivoEnv.leer(env).valores()
    assert activo["GEMINI_API_KEY"] == CLAVE_NUEVA and activo["GEMINI_MODEL"] == "gemini-3.5-flash"
    assert "contrasena-secreta" in env.read_text(encoding="utf-8")  # lo demás quedó intacto
    (respaldo,) = env.parent.glob(".env.bak.*")
    assert respaldo.read_bytes() == original  # copia exacta de lo anterior
    assert entorno.recreaciones == 1 and not Pendiente(env).existe()
    assert [m for _, m in entorno.sondas] == ["gemini-3.5-flash", "gemini-3.5-flash-lite"]
    assert not list(env.parent.glob("*.lock"))


@PRIVADO
def test_el_respaldo_es_privado(env):
    aplicar(env, preparar(env, GEMINI_MODEL="gemini-3.5-flash"), EntornoFalso())
    (respaldo,) = env.parent.glob(".env.bak.*")
    assert stat.S_IMODE(respaldo.stat().st_mode) == 0o600


def test_aplicar_deja_constancia_sin_valores(env):
    huella = preparar(env, GEMINI_API_KEY=CLAVE_NUEVA, GEMINI_MODEL="gemini-3.5-flash")
    avisos: list[str] = []
    resultado = aplicar(env, huella, EntornoFalso(), avisar=avisos.append)
    bitacora = (env.parent / ".env.cambios.log").read_text(encoding="utf-8")
    assert "operador aplicado [GEMINI_API_KEY, GEMINI_MODEL]" in bitacora and huella in bitacora
    for texto in (bitacora, resultado.mensaje, *avisos):
        assert CLAVE_NUEVA not in texto and CLAVE_VIEJA not in texto


def test_una_huella_distinta_no_aplica_nada(env):
    original = env.read_bytes()
    preparar(env, GEMINI_MODEL="gemini-3.5-flash")
    entorno = EntornoFalso()
    resultado = aplicar(env, "000000000000", entorno)
    assert resultado.estado == "rechazado" and "cambió" in resultado.mensaje
    assert env.read_bytes() == original and entorno.recreaciones == 0 and not entorno.sondas


def test_sin_cambios_pendientes_no_hay_nada_que_aplicar(env):
    assert aplicar(env, "x", EntornoFalso()).estado == "rechazado"


def test_si_gemini_rechaza_la_configuracion_no_se_toca_nada(env):
    original = env.read_bytes()
    huella = preparar(env, GEMINI_API_KEY=CLAVE_NUEVA, GEMINI_MODEL="modelo-que-no-existe")
    entorno = EntornoFalso(sonda_falla=404)
    resultado = aplicar(env, huella, entorno)
    assert resultado.estado == "rechazado" and "No se cambió nada" in resultado.mensaje
    assert env.read_bytes() == original and entorno.recreaciones == 0
    assert not list(env.parent.glob(".env.bak.*")) and Pendiente(env).existe()
    assert CLAVE_NUEVA not in resultado.mensaje


def test_al_cambiar_la_clave_con_un_env_minimo_se_prueba_el_modelo_predeterminado(env, monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_FALLBACK_MODEL", raising=False)
    env.write_text(f"GEMINI_API_KEY={CLAVE_VIEJA}\n", encoding="utf-8")
    entorno = EntornoFalso(sonda_falla=404)
    resultado = aplicar(env, preparar(env, GEMINI_API_KEY=CLAVE_NUEVA), entorno)
    assert resultado.estado == "rechazado"
    assert entorno.sondas == [(CLAVE_NUEVA, "gemini-3.5-flash-lite")]
    assert ArchivoEnv.leer(env).valores()["GEMINI_API_KEY"] == CLAVE_VIEJA


def test_se_puede_omitir_la_sonda(env):
    entorno = EntornoFalso(sonda_falla=500)
    resultado = aplicar(env, preparar(env, GEMINI_MODEL="gemini-3.5-flash"), entorno, omitir_sonda=True)
    assert resultado.estado == "aplicado" and not entorno.sondas


def test_una_configuracion_que_el_servicio_no_aceptaria_se_rechaza_antes_de_aplicar(env):
    env.write_bytes((ENV + "GEMINI_THINKING_LEVEL=enorme\n").encode("utf-8"))  # ya tiene un valor inválido
    resultado = aplicar(env, preparar(env, GEMINI_MODEL="gemini-3.5-flash"), EntornoFalso())
    assert resultado.estado == "rechazado" and "GEMINI_THINKING_LEVEL" in resultado.mensaje


def test_si_el_servicio_no_queda_sano_se_vuelve_a_la_configuracion_anterior(env):
    original = env.read_bytes()
    huella = preparar(env, GEMINI_API_KEY=CLAVE_NUEVA)
    entorno = EntornoFalso(sano=(False, True))
    resultado = aplicar(env, huella, entorno)
    assert resultado.estado == "revertido" and "El pendiente sigue guardado" in resultado.mensaje
    assert env.read_bytes() == original  # exactamente como estaba
    assert entorno.recreaciones == 2 and Pendiente(env).existe()
    assert "revertido" in (env.parent / ".env.cambios.log").read_text(encoding="utf-8")


def test_si_docker_falla_tambien_se_revierte(env):
    original = env.read_bytes()
    entorno = EntornoFalso(recrear_falla=True, sano=(True,))
    resultado = aplicar(env, preparar(env, GEMINI_MODEL="gemini-3.5-flash"), entorno)
    assert resultado.estado == "revertido" and env.read_bytes() == original
    assert "código 1" in resultado.mensaje


def test_si_la_reversion_tampoco_levanta_el_servicio_se_avisa_con_el_respaldo(env):
    resultado = aplicar(env, preparar(env, GEMINI_MODEL="gemini-3.5-flash"), EntornoFalso(sano=(False, False)))
    assert resultado.estado == "revertido" and resultado.mensaje.startswith("ATENCIÓN") and ".env.bak." in resultado.mensaje
    assert "REVERSIÓN FALLIDA" in (env.parent / ".env.cambios.log").read_text(encoding="utf-8")


def test_dos_aplicaciones_a_la_vez_no_se_pisan(env):
    huella = preparar(env, GEMINI_MODEL="gemini-3.5-flash")
    candado = env.parent / ".env.lock"
    candado.write_text("")
    resultado = aplicar(env, huella, EntornoFalso())
    assert resultado.estado == "rechazado" and "otra aplicación en curso" in resultado.mensaje
    assert candado.exists()  # el candado ajeno no se borra


def test_el_candado_se_libera_aunque_falle(env):
    aplicar(env, preparar(env, GEMINI_MODEL="gemini-3.5-flash"), EntornoFalso(sano=(False, False)))
    assert not list(env.parent.glob("*.lock"))


def test_solo_se_conservan_los_ultimos_respaldos(env):
    entorno = EntornoFalso()
    for i in range(8):
        aplicar(env, preparar(env, GEMINI_MODEL=f"gemini-3.{i}-flash"), entorno, conservar_respaldos=5)
    assert len(list(env.parent.glob(".env.bak.*"))) == 5


def test_sin_reinicio_solo_escribe_el_archivo(env):
    entorno = EntornoFalso()
    resultado = aplicar(env, preparar(env, GEMINI_MODEL="gemini-3.5-flash"), entorno, recrear=False)
    assert resultado.estado == "aplicado" and "a mano" in resultado.mensaje
    assert entorno.recreaciones == 0 and ArchivoEnv.leer(env).valores()["GEMINI_MODEL"] == "gemini-3.5-flash"


def test_apply_por_el_comando_devuelve_el_codigo_de_salida(env):
    correr(env, "set", "--modelo", "gemini-3.5-flash")
    huella = Pendiente(env).huella()
    codigo, texto = correr(env, "apply", huella, entorno=EntornoFalso())
    assert codigo == 0 and "servicio sano" in texto
    correr(env, "set", "--modelo", "gemini-3.6-flash")
    assert correr(env, "apply", "000000000000", entorno=EntornoFalso())[0] == 1
