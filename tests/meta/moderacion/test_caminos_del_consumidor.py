"""Caminos del consumidor de comentarios: bucle, recuperación, entrega y texto del privado."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from asistente.application.respuesta import Opcion, Respuesta
from asistente.interfaces.meta.comentarios import texto_privado
from dobles_comentarios import GENERO, ClienteFalso, _armar, _comentario, _correr


# --- texto_privado ------------------------------------------------------------------------------------------


def test_texto_privado_sin_opciones_devuelve_solo_el_texto():
    assert texto_privado(Respuesta("Hola")) == "Hola"


def test_texto_privado_con_solo_enlaces_los_lista_sin_pedir_un_numero():
    r = Respuesta("Hola", (Opcion("Ver carta", "ver", url="https://flacso.edu.uy/carta"),))
    assert texto_privado(r) == "Hola\n\nVer carta: https://flacso.edu.uy/carta"


def test_texto_privado_con_acciones_las_numera_y_pide_responder_con_el_numero():
    r = Respuesta("Elija", (Opcion("Maestría", "maestria", detalle="abierta"), Opcion("Diploma", "diploma")))
    assert texto_privado(r) == "Elija\n\n1. Maestría (abierta)\n2. Diploma\n\nResponda con el número de la opción."


# --- bucle y cierre ------------------------------------------------------------------------------------------


async def test_iniciar_cuando_ya_hay_una_tarea_no_crea_otra_y_close_la_termina_sin_cancelar(tmp_path):
    consumidor, store, sesiones = await _armar(tmp_path, ClienteFalso(), GENERO)
    try:
        consumidor.pausa = 0.01
        consumidor.iniciar()
        primera = consumidor._tarea
        consumidor.iniciar()
        assert consumidor._tarea is primera
        await consumidor.close()
        assert consumidor._tarea is None and primera.done() and not primera.cancelled()
        await consumidor.close()  # sin tarea no hace nada
    finally:
        await store.close()
        await sesiones.close()


async def test_bucle_procesa_lo_guardado_y_sigue_vivo_aunque_un_paso_falle(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        consumidor.pausa = 0.01
        original = store.reclamar
        fallos = []

        async def reclamar_con_un_fallo():
            if not fallos:
                fallos.append(1)
                raise RuntimeError("base caída")
            return await original()

        store.reclamar = reclamar_con_un_fallo
        await store.guardar([_comentario("c1", "Género")])
        consumidor.iniciar()
        for _ in range(200):
            if len(cliente.enviados) == 2:
                break
            await asyncio.sleep(0.02)
        assert [x[0] for x in cliente.enviados] == ["privado", "publico"] and fallos == [1]
    finally:
        await consumidor.close()
        await store.close()
        await sesiones.close()


async def test_paso_cuando_falla_recupera_lo_interrumpido_en_el_paso_siguiente(tmp_path):
    consumidor, store, sesiones = await _armar(tmp_path, ClienteFalso(), GENERO)
    try:
        await store.guardar([_comentario("c1", "Género")])
        original = store.reclamar

        async def reclamar_y_caer():
            await original()  # queda «processing»
            raise RuntimeError("corte")

        store.reclamar = reclamar_y_caer
        with pytest.raises(RuntimeError):
            await consumidor.paso()
        assert await store.estado("c1") == "processing"
        store.reclamar = original
        await consumidor.paso()
        assert await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


# --- entrega -------------------------------------------------------------------------------------------------


async def _preparado(tmp_path, cliente, **kw):
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO, **kw)
    await store.guardar([_comentario("c1", "Género")])
    assert await consumidor.paso()  # reclama y prepara
    assert await store.estado("c1") == "prepared"
    return consumidor, store, sesiones


async def test_entregar_cuando_se_vence_la_ventana_antes_de_enviar_marca_expired(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _preparado(tmp_path, cliente)
    try:
        consumidor.ahora = lambda: datetime.now(UTC) + timedelta(hours=48)
        await consumidor.paso()
        assert await store.estado("c1") == "expired" and cliente.enviados == []
    finally:
        await store.close()
        await sesiones.close()


async def test_entregar_cuando_otro_proceso_ya_reservo_la_parte_no_envia_nada(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _preparado(tmp_path, cliente)
    try:
        async def reservar_perdido(comentario_id, parte):
            return False

        store.reservar = reservar_perdido
        await consumidor.paso()
        assert cliente.enviados == []
    finally:
        await store.close()
        await sesiones.close()


async def test_entregar_cuando_el_cliente_lanza_marca_el_privado_como_incierto_y_pasa_a_revision(tmp_path):
    class Roto(ClienteFalso):
        async def responder_privado(self, comentario_id, texto):
            raise RuntimeError("timeout")

    consumidor, store, sesiones = await _preparado(tmp_path, Roto())
    try:
        await consumidor.paso()
        assert await store.estado("c1") == "review"
        assert await store.revisiones() == [{"comentario_id": "c1", "codigo": "privado_uncertain"}]
    finally:
        await store.close()
        await sesiones.close()


async def test_entregar_con_envios_apagados_simula_ambas_partes_y_no_llama_al_cliente(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _preparado(tmp_path, cliente, enviar=False)
    try:
        await _correr(consumidor)
        assert await store.estado("c1") == "simulated" and cliente.enviados == []
    finally:
        await store.close()
        await sesiones.close()


async def test_entregar_cuando_el_privado_ya_salio_envia_solo_la_publica(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _preparado(tmp_path, cliente)
    try:
        await store.reservar("c1", "privado")
        await store.resultado("c1", "privado", "enviada")
        await consumidor.paso()
        assert [x[0] for x in cliente.enviados] == ["publico"]
    finally:
        await store.close()
        await sesiones.close()


def test_texto_privado_cuando_el_texto_ya_trae_la_url_del_enlace_no_la_repite():
    r = Respuesta("Evento\n  https://flacso.edu.uy/e/50/", (Opcion("Charla", url="https://flacso.edu.uy/e/50/"),))
    assert texto_privado(r) == "Evento\n  https://flacso.edu.uy/e/50/"
