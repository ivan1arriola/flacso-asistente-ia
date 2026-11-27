from dataclasses import make_dataclass
from datetime import UTC, datetime, timedelta

import pytest

from asistente.application.llm import Message, ToolCall, ToolResult
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
from asistente.domain.conversacion import EstadoConversacion, Etapa, Foco
from asistente.domain.programas import Categoria
from asistente.infrastructure.storage.serialization import a_dict, desde_dict
from asistente.infrastructure.storage.sql import SqlSessionStore


@pytest.fixture
async def store(tmp_path):
    store = SqlSessionStore(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    yield store
    await store.close()


def _sesion() -> Sesion:
    return Sesion(
        history=[
            Message(role="user", text="hola"),
            Message(
                role="assistant",
                tool_calls=(ToolCall("buscar", {"q": "maestría"}, "1", {"thought_signature": "YQ=="}),),
            ),
            Message(role="tool", tool_results=(ToolResult("buscar", {"n": 2}, "1"),)),
        ],
        estado=EstadoConversacion(Etapa.EN_PROGRAMA, Foco(Categoria.OFERTA, 7, "Maestría X")),
    )


async def test_sesion_inexistente_es_vacia(store):
    assert await store.load("nadie") == Sesion()


def test_opciones_de_sesion_compatibles_con_rollback():
    opcion_anterior = make_dataclass("OpcionAnterior", [(campo, str) for campo in (
        "titulo", "valor", "url", "detalle", "corto",
    )])
    sesion = Sesion(opciones=(
        Opcion("Ver", "ver"),
        Opcion("Pedir", plantilla="pedir_informacion", parametros={"programa": "Diploma"}),
    ))
    datos = a_dict(sesion)
    assert [opcion_anterior(**o).titulo for o in datos["opciones"]] == ["Ver", "Pedir"]
    assert desde_dict(datos) == sesion
    anterior = {k: datos[k] for k in ("v", "opciones", "estado", "history")}
    assert desde_dict(anterior).opciones == (Opcion("Ver", "ver"), Opcion("Pedir"))


async def test_guarda_y_recupera_sin_perder_nada(store):
    await store.save("wa:1", _sesion())
    assert await store.load("wa:1") == _sesion()


async def test_guardar_dos_veces_actualiza(store):
    await store.save("wa:1", _sesion())
    await store.save("wa:1", Sesion(history=[Message(role="user", text="otra")]))
    assert [m.text for m in (await store.load("wa:1")).history] == ["otra"]


async def test_sesiones_independientes(store):
    await store.save("wa:1", _sesion())
    assert await store.load("wa:2") == Sesion()


async def test_purge_borra_solo_las_inactivas(store):
    await store.save("wa:1", _sesion())
    assert await store.purge_older_than(datetime.now(UTC) - timedelta(days=1)) == 0
    assert await store.purge_older_than(datetime.now(UTC) + timedelta(days=1)) == 1
    assert await store.load("wa:1") == Sesion()
