"""CLI provisorias `asistente-palabras` y `asistente-usuarios`, sobre SQLite temporal y sin red."""

import json
from types import SimpleNamespace

import pytest

from asistente.infrastructure.meta.admin_usuarios import MIN_CLAVE
from asistente.operacion import palabras, usuarios


@pytest.fixture
def url(tmp_path, monkeypatch):
    base = f"sqlite+aiosqlite:///{tmp_path / 'cli.db'}"
    ajustes = SimpleNamespace(
        database_url=base, admin_token=SimpleNamespace(get_secret_value=lambda: "token-del-panel"),
    )
    monkeypatch.setattr(palabras, "get_settings", lambda: ajustes)
    monkeypatch.setattr(usuarios, "get_settings", lambda: ajustes)
    return ajustes


def _palabras(monkeypatch, *argv):
    monkeypatch.setattr("sys.argv", ["asistente-palabras", *argv])
    with pytest.raises(SystemExit) as salida:
        palabras.main()
    return salida.value.code


def _usuarios(monkeypatch, *argv):
    monkeypatch.setattr("sys.argv", ["asistente-usuarios", *argv])
    try:
        usuarios.main()
    except SystemExit as salida:
        return salida.code
    return None


# --- palabras ----------------------------------------------------------------------------------


def test_parametros_cuando_son_clave_valor_los_arma_y_separa_los_programas():
    assert palabras._parametros(["programa=Maestría X", "programas=A; B ;"]) == {
        "programa": "Maestría X", "programas": ["A", "B"],
    }


@pytest.mark.parametrize("par", ["sinigual", "=valor"])
def test_parametros_cuando_el_formato_es_invalido_sale_con_mensaje(par):
    with pytest.raises(SystemExit, match="Parámetro inválido"):
        palabras._parametros([par])


def test_palabras_sin_database_url_sale_con_mensaje(monkeypatch):
    monkeypatch.setattr(palabras, "get_settings", lambda: SimpleNamespace(database_url=""))
    monkeypatch.setattr("sys.argv", ["asistente-palabras", "listar"])
    with pytest.raises(SystemExit, match="Se requiere DATABASE_URL"):
        palabras.main()


def test_palabras_agrega_lista_prueba_y_quita(url, monkeypatch, capsys):
    assert _palabras(monkeypatch, "agregar", "contacto-ig", "--palabras", "contacto, info",
                     "--respuesta", "contacto", "--publicacion", "123") == 0
    assert "Guardada." in capsys.readouterr().out

    assert _palabras(monkeypatch, "listar") == 0
    fila = json.loads(capsys.readouterr().out)
    assert (fila["id"], fila["palabras"], fila["publicacion"], fila["activo"]) == (
        "contacto-ig", ["contacto", "info"], "123", True,
    )

    assert _palabras(monkeypatch, "probar", "contacto", "--publicacion", "123") == 0
    assert capsys.readouterr().out.strip() == "responder → contacto-ig"

    assert _palabras(monkeypatch, "probar", "buenas tardes") == 0
    assert capsys.readouterr().out.strip() == "ignorar"

    assert _palabras(monkeypatch, "quitar", "contacto-ig") == 0
    assert "Quitada." in capsys.readouterr().out
    assert _palabras(monkeypatch, "quitar", "contacto-ig") == 0
    assert "No existe." in capsys.readouterr().out


def test_palabras_agregar_cuando_el_disparador_no_es_valido_devuelve_uno_y_no_guarda(url, monkeypatch, capsys):
    assert _palabras(monkeypatch, "agregar", "x", "--respuesta", "ficha_programa") == 1
    assert "programa" in capsys.readouterr().out.lower()
    _palabras(monkeypatch, "listar")
    assert capsys.readouterr().out == ""


# --- usuarios ----------------------------------------------------------------------------------

CLAVE = "clave-segura-123"
assert len(CLAVE) >= MIN_CLAVE


def _claves(monkeypatch, *claves):
    respuestas = iter(claves)
    monkeypatch.setattr(usuarios.getpass, "getpass", lambda prompt: next(respuestas))


def test_usuarios_crea_lista_y_desactiva(url, monkeypatch, capsys):
    _claves(monkeypatch, CLAVE, CLAVE)
    assert _usuarios(monkeypatch, "crear", "ana", "--rol", "editor") is None
    assert "Usuario creado." in capsys.readouterr().out

    _usuarios(monkeypatch, "listar")
    fila = capsys.readouterr().out.strip().split("\t")
    assert fila == ["ana", "editor", "activo", "sin ingresos"]

    _usuarios(monkeypatch, "desactivar", "ana")
    assert "Usuario desactivado." in capsys.readouterr().out
    _usuarios(monkeypatch, "desactivar", "nadie")
    assert "No existe." in capsys.readouterr().out


def test_usuarios_crear_cuando_ya_existe_pide_otro_nombre(url, monkeypatch, capsys):
    _claves(monkeypatch, CLAVE, CLAVE, CLAVE, CLAVE)
    _usuarios(monkeypatch, "crear", "ana")
    capsys.readouterr()
    assert _usuarios(monkeypatch, "crear", "ana") == 2
    assert "Ese usuario ya existe." in capsys.readouterr().err


@pytest.mark.parametrize(
    ("claves", "mensaje"),
    [
        (("corta", "corta"), "al menos"),
        ((CLAVE, "otra-distinta-123"), "coincidir"),
        (("token-del-panel", "token-del-panel"), "coincidir"),
    ],
)
def test_usuarios_crear_con_clave_invalida_se_rechaza(url, monkeypatch, capsys, claves, mensaje):
    _claves(monkeypatch, *claves)
    assert _usuarios(monkeypatch, "crear", "ana") == 2
    assert mensaje in capsys.readouterr().err


def test_usuarios_con_nombre_invalido_se_rechaza_antes_de_pedir_clave(url, monkeypatch, capsys):
    assert _usuarios(monkeypatch, "crear", "a b!") == 2
    assert "solo admite letras" in capsys.readouterr().err


@pytest.mark.parametrize("base", ["", "sqlite+aiosqlite:///:memory:"])
def test_usuarios_sin_base_persistente_se_rechaza(monkeypatch, capsys, base):
    monkeypatch.setattr(usuarios, "get_settings", lambda: SimpleNamespace(database_url=base))
    assert _usuarios(monkeypatch, "listar") == 2
    assert "DATABASE_URL persistente" in capsys.readouterr().err


def test_usuarios_cuando_no_hay_token_de_admin_solo_valida_largo_y_coincidencia(url, monkeypatch, capsys):
    url.admin_token = SimpleNamespace(get_secret_value=lambda: "")
    _claves(monkeypatch, CLAVE, CLAVE)
    _usuarios(monkeypatch, "crear", "bea")
    assert "Usuario creado." in capsys.readouterr().out
