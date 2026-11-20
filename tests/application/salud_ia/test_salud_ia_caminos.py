"""Caminos de `SaludIA` y `LLMVigilado` que faltaban. Sin red."""

import asyncio

from asistente.application.llm import LLMReply
from asistente.application.salud_ia import CUOTA, EstadoIA, LLMVigilado, SaludIA


def test_mensaje_cuando_el_estado_esta_sano_es_vacio():
    assert EstadoIA(ok=True).mensaje == ""
    assert EstadoIA(ok=False, tipo=CUOTA).mensaje != ""


async def test_fallo_sin_canal_de_aviso_solo_registra_el_log(caplog):
    salud = SaludIA(avisar=None)
    await salud.fallo(ValueError("x"))
    await salud.fallo(ValueError("x"))
    await salud.fallo(ValueError("x"))
    assert "sin canal de aviso" in caplog.text


def test_enviar_fuera_de_un_loop_no_lanza():
    avisos = []

    async def avisar(texto):
        avisos.append(texto)

    salud = SaludIA(avisar=avisar)
    salud._enviar("hola")  # sin loop corriendo: se descarta en silencio
    assert avisos == []


class _Cerrable:
    def __init__(self, asincrono):
        self.asincrono, self.cierres = asincrono, 0

    async def generate(self, *a, **k):
        return LLMReply()

    def close(self):
        self.cierres += 1
        if self.asincrono:
            async def _c():
                return None

            return _c()


class _Aclose(_Cerrable):
    close = None

    async def aclose(self):
        self.cierres += 1


class _Sin:
    async def generate(self, *a, **k):
        return LLMReply()


async def test_vigilado_close_delega_en_close_asincrono_o_sincrono_o_aclose_o_nada():
    for llm in (_Cerrable(True), _Cerrable(False), _Aclose(False)):
        await LLMVigilado(llm, SaludIA()).close()
        assert llm.cierres == 1
    await LLMVigilado(_Sin(), SaludIA()).close()
