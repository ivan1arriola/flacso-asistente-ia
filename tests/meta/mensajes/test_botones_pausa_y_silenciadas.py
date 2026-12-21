"""Botones de Telegram de la pausa y de las conversaciones silenciadas."""

from datetime import UTC, datetime, timedelta

import pytest
from dobles_meta import TelegramFalso

from asistente.infrastructure.meta.silenciadas import SilenciadasStore
from asistente.interfaces.meta.pausa import TEXTO_SIN_CONFIG, TEXTO_VENCIDO, VIGENCIA_SEGUNDOS, Pausa
from asistente.interfaces.meta.silenciadas import Silenciadas

T0 = datetime(2026, 12, 21, 17, 0, tzinfo=UTC)


class Interruptor:
    def __init__(self, pausada=False, motivo=None):
        self.pausada, self.motivo, self.cambios = pausada, motivo, []

    async def fijar(self, pausada, quien):
        if self.motivo:
            return self.motivo
        self.pausada = pausada
        self.cambios.append((pausada, quien))
        return None


@pytest.mark.parametrize("pausar", [True, False])
async def test_pedir_avisa_si_ya_estaba_asi(pausar):
    tg = TelegramFalso()
    await Pausa(tg, lambda: pausar).pedir(pausar)
    assert tg.mensajes == [] and len(tg.textos) == 1


@pytest.mark.parametrize("pausar,dato", [(True, "z:p:1000"), (False, "z:r:1000")])
async def test_confirmar_cambia_y_edita_el_aviso(pausar, dato):
    tg, sw = TelegramFalso(), Interruptor(pausada=not pausar)
    pausa = Pausa(tg, lambda: sw.pausada, sw.fijar, reloj=lambda: 1000.4)
    await pausa.pedir(pausar)
    (_, botones), = tg.mensajes
    assert botones[0][0][1] == dato and all(len(d.encode()) <= 64 for fila in botones for _, d in fila)
    assert await pausa.pulsar(dato, 7, "42") in ("En pausa.", "Reanudado.")
    assert sw.cambios == [(pausar, "telegram:42")] and tg.ediciones[0][0] == 7
    # Segundo toque: no cambia nada.
    assert await pausa.pulsar(dato, 7, "42") == "Ya estaba así."
    assert len(sw.cambios) == 1


async def test_cancelar_sin_config_y_rechazo():
    tg = TelegramFalso(falla_edicion=True)
    assert await Pausa(tg, lambda: False).pulsar("z:x", 3, "1") == "Cancelado."
    ahora = __import__("time").time()
    assert await Pausa(tg, lambda: False).pulsar(f"z:p:{int(ahora)}", 3, "1") == TEXTO_SIN_CONFIG
    sw = Interruptor(motivo="No se pudo guardar")
    assert await Pausa(tg, lambda: False, sw.fijar).pulsar(f"z:p:{int(ahora)}", None, "1") == "No se pudo guardar"


@pytest.mark.parametrize("dato", ["z:r", "z:r:1000"])
async def test_confirmacion_vieja_o_sin_hora_no_cambia_nada(dato):
    tg, sw = TelegramFalso(), Interruptor(pausada=True)
    pausa = Pausa(tg, lambda: sw.pausada, sw.fijar, reloj=lambda: 1000 + VIGENCIA_SEGUNDOS + 1)
    assert await pausa.pulsar(dato, 5, "1") == "Venció."
    assert sw.cambios == [] and tg.ediciones[0][1] == TEXTO_VENCIDO
    assert await Pausa(tg, lambda: False).pulsar("otro:p", 3, "1") is None


@pytest.fixture
async def store(tmp_path):
    s = SilenciadasStore(f"sqlite+aiosqlite:///{tmp_path / 's.db'}")
    yield s
    await s.close()


async def _silenciar(store, conv="instagram:ig1:u1", permanente=False):
    fila = await store.silenciar(conv, "instagram", "ig1", "bot", {"senales": ["eco"], "mensajes": 4, "minutos": 3}, T0, T0)
    if permanente:
        await store.hacer_permanente(fila["id"], fila["episodio"])
    return await store.obtener(fila["id"])


async def test_reanudar_y_silenciar_siempre_desde_telegram(store):
    tg = TelegramFalso()
    servicio = Silenciadas(store, tg, ahora=lambda: T0 + timedelta(minutes=5))
    fila = await _silenciar(store)
    base = f"s:%s:{fila['id']}:{fila['episodio']}"
    assert await servicio.pulsar(base % "p", 9, "42") == "Silenciada siempre."
    assert await servicio.pulsar(base % "p", 9, "42") == "Ya estaba silenciada siempre."
    assert await servicio.pulsar(base % "r", 9, "42") == "Reanudada."
    assert await servicio.pulsar(base % "r", 9, "42") == "Ya estaba reanudada."
    assert (await store.obtener(fila["id"]))["reanudada_por"] == "telegram:42"
    assert all(e[0] == 9 for e in tg.ediciones)


async def test_aviso_viejo_y_dato_ajeno(store):
    servicio = Silenciadas(store, TelegramFalso())
    fila = await _silenciar(store)
    assert "viejo" in await servicio.pulsar(f"s:r:{fila['id']}:{fila['episodio'] + 1}", 1, "1")
    assert "viejo" in await servicio.pulsar("s:r:999:1", 1, "1")
    assert await servicio.pulsar("x:r:1:1", 1, "1") is None


async def test_silenciadas_de_a_una_con_siguiente(store):
    tg = TelegramFalso()
    servicio = Silenciadas(store, tg)
    assert await servicio.enviar_siguiente() == "No hay conversaciones silenciadas."
    a = await _silenciar(store, "instagram:ig1:a")
    await _silenciar(store, "instagram:ig1:b", permanente=True)
    assert await servicio.enviar_siguiente() == ""
    texto, botones = tg.mensajes[-1]
    assert "Instagram" in texto and botones[-1] == [("⏭ Siguiente", f"s:n:{a['id']}")]
    assert await servicio.pulsar(f"s:n:{a['id']}", 1, "1") == ""
    texto, botones = tg.mensajes[-1]
    assert "siempre" in texto and len(botones) == 1  # la última: sin «Siguiente»
    assert await servicio.enviar_siguiente(10_000) == "No hay más conversaciones silenciadas."
    tg.falla_envio = True
    assert "no aceptó" in await servicio.enviar_siguiente()
