"""Consumidor de comentarios: qué se envía por privado y por público, y qué queda para revisión."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from asistente.application.comentarios import AtenderComentario, Comentario
from asistente.application.llm import Message
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
from asistente.domain.comentarios import Disparador
from asistente.domain.consulta_informacion import DatosContacto, EtapaInformacion, ProcesoInformacion
from asistente.domain.conversacion import EstadoConversacion
from asistente.infrastructure.meta.comentarios import ComentarioMeta, ComentarioStore
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.interfaces.meta.comentarios import ConsumidorComentarios
from dobles_comentarios import GENERO, POR_DEFECTO, LISTA_INAU, PROPUESTAS, ClienteFalso, RepoFijo, _armar, _comentario, _correr, _programas_inau
from helpers import ScriptLLM, armar
from helpers import ScriptLLM, armar


async def test_un_fallo_al_preparar_comentario_no_guarda_el_turno(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    comentario = _comentario()
    anterior = Sesion(history=[Message(role='assistant', text='Turno anterior')])
    try:
        await sesiones.save(comentario.conversation_id, anterior)
        await store.guardar([comentario])
        with closing(sqlite3.connect(tmp_path / 'c.db')) as conn, conn:
            conn.execute("""
                CREATE TRIGGER fallar_preparacion BEFORE UPDATE ON meta_comentarios
                WHEN NEW.status = 'prepared'
                BEGIN SELECT RAISE(ABORT, 'falló la preparación'); END
            """)
        await _correr(consumidor)
        assert await store.estado(comentario.comentario_id) == 'review'
        assert await sesiones.load(comentario.conversation_id) == anterior
        assert not cliente.enviados
    finally:
        await store.close()
        await sesiones.close()


async def test_un_comentario_no_pisa_el_pedido_activo_por_dm(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    comentario = _comentario()
    anterior = Sesion(
        estado=EstadoConversacion(informacion=ProcesoInformacion(EtapaInformacion.RECOPILANDO, DatosContacto())),
        history=[Message(role='assistant', text='¿Cuál es su nombre?')],
        opciones=(Opcion('Cancelar'),),
    )
    try:
        await sesiones.save(comentario.conversation_id, anterior)
        await store.guardar([comentario])
        await _correr(consumidor)
        assert await store.estado(comentario.comentario_id) == 'ignored'
        assert await sesiones.load(comentario.conversation_id) == anterior
        assert not cliente.enviados
    finally:
        await store.close()
        await sesiones.close()


@pytest.mark.parametrize('estado', ['done', 'simulated', 'ignored', 'expired', 'resolved'])
async def test_comentario_terminal_vacia_texto_y_respuestas(tmp_path, estado):
    archivo = tmp_path / 'c.db'
    store = ComentarioStore(f'sqlite+aiosqlite:///{archivo}')
    try:
        await store.guardar([_comentario()])
        await store.preparar('c1', 'respuesta privada', 'respuesta pública')
        if estado in ('done', 'simulated'):
            envio = 'simulada' if estado == 'simulated' else 'enviada'
            await store.resultado('c1', 'privado', envio)
            await store.resultado('c1', 'publico', envio)
        elif estado == 'resolved':
            await store.resultado('c1', 'privado', 'rechazada')
            assert await store.cerrar_revision('c1')
        else:
            await store.marcar('c1', estado, '')
        with closing(sqlite3.connect(archivo)) as conn:
            assert conn.execute('SELECT status, texto, privado, publico FROM meta_comentarios').fetchone() == (
                estado, '', '', '',
            )
    finally:
        await store.close()


async def test_palabra_clave_manda_la_ficha_por_privado_y_despues_responde_en_el_comentario(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        (tipo1, id1, privado), (tipo2, id2, publico) = cliente.enviados
        assert (tipo1, id1, tipo2, id2) == ("privado", "c1", "publico", "c1")
        assert privado.startswith("Hola, vimos su comentario en nuestra publicación.")
        assert "Maestría en Género" in privado and "La preinscripción está abierta." in privado
        assert publico == "Le enviamos un mensaje privado con la información."
        assert await store.estado("c1") == "done"
        # La conversación sigue con contexto: el foco quedó guardado para la respuesta de la persona.
        sesion = await sesiones.load("instagram:ig1:u1")
        assert sesion.estado.foco.nombre == "Maestría en Género"
        assert sesion.history[0].text == "(comentario en una publicación)"
    finally:
        await store.close()
        await sesiones.close()


async def test_un_reintento_del_webhook_no_repite_nada(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        assert await store.guardar([_comentario()]) == 1
        await _correr(consumidor)
        assert await store.guardar([_comentario()]) == 0
        await _correr(consumidor)
        assert len(cliente.enviados) == 2
    finally:
        await store.close()
        await sesiones.close()


async def test_un_comentario_social_no_envia_nada(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario(texto="Felicitaciones 👏")])
        await _correr(consumidor)
        assert cliente.enviados == [] and await store.estado("c1") == "ignored"
    finally:
        await store.close()
        await sesiones.close()


async def test_pedido_generico_sin_programa_pregunta_con_el_menu(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario(texto="info")])
        await _correr(consumidor)
        privado = cliente.enviados[0][2]
        assert "¿Sobre qué le gustaría consultar?" in privado and "1. Ver posgrados" in privado
        assert privado.endswith("Responda con el número de la opción.")
        assert (await sesiones.load("instagram:ig1:u1")).opciones  # «2» o un botón se entienden después
    finally:
        await store.close()
        await sesiones.close()


async def test_si_el_privado_es_rechazado_no_se_publica_nada_y_queda_para_revisar(tmp_path):
    cliente = ClienteFalso(privado="rechazada")
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert [e[0] for e in cliente.enviados] == ["privado"]
        assert await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


async def test_si_el_privado_es_incierto_no_se_reenvia_ni_se_publica(tmp_path):
    cliente = ClienteFalso(privado="incierta")
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        await _correr(consumidor)
        assert [e[0] for e in cliente.enviados] == ["privado"] and await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


async def test_si_falla_la_respuesta_publica_no_se_repite_el_privado(tmp_path):
    cliente = ClienteFalso(publico="rechazada")
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        await _correr(consumidor)
        assert [e[0] for e in cliente.enviados] == ["privado", "publico"]
        assert await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


async def test_comentario_vencido_no_se_atiende(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario(edad=timedelta(hours=30))])
        await _correr(consumidor)
        assert cliente.enviados == [] and await store.estado("c1") == "expired"
    finally:
        await store.close()
        await sesiones.close()


async def test_en_ensayo_no_se_envia_nada(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO, enviar=False)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert cliente.enviados == [] and await store.estado("c1") == "simulated"
    finally:
        await store.close()
        await sesiones.close()


async def test_un_envio_interrumpido_pasa_a_revision_al_reiniciar(tmp_path):
    consumidor, store, sesiones = await _armar(tmp_path, ClienteFalso(), GENERO)
    try:
        await store.guardar([_comentario()])
        await store.reclamar()
        await store.recuperar_interrumpidos()
        assert await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


async def test_un_programa_que_no_existe_en_el_sitio_no_rompe_el_privado(tmp_path):
    roto = Disparador("x", ("género",), "ficha_programa", {"programa": "Programa que no existe"})
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, roto)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert cliente.enviados[0][0] == "privado" and "Hola, vimos su comentario" in cliente.enviados[0][2]
    finally:
        await store.close()
        await sesiones.close()


async def test_la_lista_se_manda_numerada_y_el_numero_se_entiende_despues(tmp_path):
    from asistente.application.seleccion import resolver_opcion

    url = f"sqlite+aiosqlite:///{tmp_path / 'l.db'}"
    sesiones = SqlSessionStore(url)
    agente, _, _ = armar(ScriptLLM(), programas=_programas_inau(), store=sesiones)
    store = ComentarioStore(url)
    cliente = ClienteFalso()
    consumidor = ConsumidorComentarios(AtenderComentario(agente, RepoFijo(LISTA_INAU)), store,
                                       {"instagram": cliente}, sesiones=sesiones, enviar=True)
    try:
        await store.guardar([_comentario(texto="Me interesa")])
        await _correr(consumidor)
        privado = cliente.enviados[0][2]
        assert privado.startswith("Hola, vimos su comentario en nuestra publicación. Esa publicación presenta")
        assert "Esto es lo que encontramos" not in privado
        for numero, nombre in enumerate(PROPUESTAS, 1):
            assert f"{numero}. {nombre}" in privado
        assert privado.endswith("Responda con el número de la opción.") and len(privado) <= 1000
        sesion = await sesiones.load("instagram:ig1:u1")
        assert resolver_opcion("2", sesion.opciones).titulo == PROPUESTAS[1]
        assert resolver_opcion("la tercera", sesion.opciones).titulo == PROPUESTAS[2]
    finally:
        await store.close()
        await sesiones.close()


async def test_la_lista_omite_lo_que_no_esta_en_el_sitio_y_sin_nada_cae_al_menu(tmp_path):
    agente, _, _ = armar(ScriptLLM(), programas=_programas_inau())
    atender = AtenderComentario(agente, RepoFijo(Disparador(
        "x", (), "elegir_programa", {"programas": [PROPUESTAS[0], "No existe", "Tampoco"]}, publicacion="P1")))
    parcial = await atender.ejecutar(Comentario("c1", "P1", "instagram:ig1:u1", "u1", "Info"))
    assert [o.titulo for o in parcial.privado.opciones] == [PROPUESTAS[0]]
    vacia = AtenderComentario(agente, RepoFijo(Disparador(
        "y", (), "elegir_programa", {"programas": ["No existe", "Tampoco"]}, publicacion="P1")))
    r = await vacia.ejecutar(Comentario("c2", "P1", "instagram:ig1:u2", "u2", "Info"))
    assert "¿Sobre qué le gustaría consultar?" in r.privado.texto


async def test_quien_vuelve_a_comentar_la_misma_publicacion_no_recibe_otro_privado(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, POR_DEFECTO)
    try:
        await store.guardar([_comentario("c1", "Me interesa")])
        await _correr(consumidor)
        await store.guardar([_comentario("c2", "Más información")])
        await _correr(consumidor)
        assert len(cliente.enviados) == 2  # el privado y la pública del primero; nada del segundo
        assert await store.estado("c2") == "ignored"
        otra = ComentarioMeta("c3", "instagram", "ig1", "u1", "P2", "Más información", datetime.now(UTC))
        await store.guardar([otra])
        await _correr(consumidor)
        assert len(cliente.enviados) == 4  # otra publicación: sí se atiende
    finally:
        await store.close()
        await sesiones.close()
