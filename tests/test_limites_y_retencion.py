"""Pruebas de reloj para límite por persona, protección global y retención/expiración."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from helpers import (
    DATOS,
    RegistroFalso,
    RepoProgramas,
    ScriptLLM,
    armar,
    con_foco,
    elegir,
    interpretar,
    mensaje,
    oferta,
    resumen,
    sesion_de,
)

from asistente.application.guardrails import Limits
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
from asistente.application.respuestas import vistas
from asistente.application.retencion import PoliticaRetencion, PurgarSesionesVencidas
from asistente.domain.consulta_informacion import (
    DatosContacto,
    EtapaInformacion,
    NivelAcademico,
    ProcesoInformacion,
)
from asistente.domain.conversacion import EstadoConversacion, Etapa
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.storage.memory import InMemorySessionStore
from asistente.infrastructure.storage.sql import SqlSessionStore, sesiones

FOCO = Foco(Categoria.OFERTA, 17, "Maestría en Género")


# --- 1. Límite por persona y protección global ----------------------------------------------------


async def test_rafaga_de_30_mensajes_del_mismo_usuario_corta_sin_invocar_al_modelo_y_recupera_con_reloj():
    """Escenario P01: 30 mensajes seguidos no generan 30 llamadas al proveedor."""
    reloj = [100.0]
    limits = Limits(
        ventana_frecuencia_segundos=60.0,
        max_mensajes_por_ventana=5,
        margen_pedido_activo=2,
    )
    guion = [elegir("fuera_de_alcance") for _ in range(15)]
    llm = ScriptLLM(*guion)
    agente, _, _ = armar(llm, limits=limits, reloj=lambda: reloj[0])

    respuestas = [await agente.responder(mensaje(f"consulta {i}", usuario="u1")) for i in range(30)]
    assert llm.cantidad == 5
    assert respuestas[4].texto == vistas.TEXTO_FUERA_DE_ALCANCE
    assert all(r.texto == vistas.TEXTO_LIMITE_FRECUENCIA for r in respuestas[5:])

    # Otra persona en el mismo instante tiene su propia cuota y no se ve afectada.
    r_otro = await agente.responder(mensaje("consulta de otra persona", usuario="u2"))
    assert r_otro.texto == vistas.TEXTO_FUERA_DE_ALCANCE
    assert llm.cantidad == 6

    # Al avanzar el reloj más allá de la ventana, la primera persona recupera el servicio.
    reloj[0] += 61.0
    r_recuperado = await agente.responder(mensaje("nueva consulta", usuario="u1"))
    assert r_recuperado.texto == vistas.TEXTO_FUERA_DE_ALCANCE
    assert llm.cantidad == 7


async def test_fragmentos_normales_y_pedido_activo_permiten_confirmar_corregir_y_cancelar():
    reloj = [0.0]
    limits = Limits(
        ventana_frecuencia_segundos=60.0,
        max_mensajes_por_ventana=3,
        margen_pedido_activo=1,
    )
    repo = RepoProgramas(
        [resumen(17, "Maestría en Género", "maestria")],
        ofertas=[oferta(17, "Maestría en Género")],
    )
    llm = ScriptLLM(
        elegir("pedir_informacion", programa="Maestría en Género"),
        interpretar("continuar", nombre="Lucía", apellido="Pérez"),
        interpretar("continuar", correo="lucia@example.org", pais="Uruguay"),
        # El cuarto turno usa el margen_pedido_activo (3 base + 1 margen = 4):
        interpretar("continuar", nivel_academico="Título universitario"),
        interpretar("confirmar"),
    )
    agente, store, registro = armar(llm, repo, limits=limits, reloj=lambda: reloj[0])

    await agente.responder(mensaje("quiero info de la maestría en género"))
    await agente.responder(mensaje("Lucía Pérez"))
    await agente.responder(mensaje("lucia@example.org, Uruguay"))
    resumen_msg = await agente.responder(mensaje("Título universitario"))
    assert resumen_msg.texto.startswith("Por favor, verifique sus datos:")

    # Si supera incluso el margen del pedido activo antes de confirmar, no pierde el pedido ni las opciones.
    bloqueado = await agente.responder(mensaje("otro mensaje extra"))
    assert bloqueado.texto == vistas.TEXTO_LIMITE_FRECUENCIA_PEDIDO_ACTIVO
    assert [o.titulo for o in bloqueado.opciones] == ["Sí, enviar", "Corregir un dato", "Cancelar"]
    assert (await sesion_de(store)).estado.informacion.etapa is EtapaInformacion.CONFIRMANDO
    assert llm.cantidad == 4

    # Y al avanzar el reloj puede confirmar con el mismo id_proceso.
    reloj[0] += 61.0
    final = await agente.responder(mensaje("sí"))
    assert "quedó registrada" in final.texto
    assert len(registro.consultas) == 1


async def test_cancelar_pedido_activo_funciona_aun_con_el_limite_de_frecuencia_alcanzado():
    reloj = [0.0]
    limits = Limits(
        ventana_frecuencia_segundos=60.0,
        max_mensajes_por_ventana=1,
        margen_pedido_activo=0,
    )
    llm = ScriptLLM(elegir("pedir_informacion"))
    agente, store, _ = armar(llm, limits=limits, reloj=lambda: reloj[0])
    await con_foco(store, FOCO)

    await agente.responder(mensaje("precio?"))
    # Cuota agotada, pero «cancelar» cierra el proceso sin invocar a la IA.
    r_bloqueado = await agente.responder(mensaje("mi nombre es Lucía"))
    assert r_bloqueado.texto == vistas.TEXTO_LIMITE_FRECUENCIA_PEDIDO_ACTIVO
    assert llm.cantidad == 1

    r_cancelado = await agente.responder(mensaje("cancelar"))
    assert "No se envió ni se guardó nada" in r_cancelado.texto
    assert (await sesion_de(store)).estado.informacion is None
    assert llm.cantidad == 1


async def test_tope_global_de_ia_protege_costo_entre_usuarios():
    reloj = [0.0]
    limits = Limits(
        ventana_frecuencia_segundos=60.0,
        max_mensajes_por_ventana=10,
        max_llamadas_ia_globales_por_ventana=2,
    )
    llm = ScriptLLM(elegir("fuera_de_alcance"), elegir("fuera_de_alcance"), elegir("fuera_de_alcance"))
    agente, _, _ = armar(llm, limits=limits, reloj=lambda: reloj[0])

    assert (await agente.reply(mensaje("el clima", usuario="u1"))) == vistas.TEXTO_FUERA_DE_ALCANCE
    assert (await agente.reply(mensaje("el fútbol", usuario="u2"))) == vistas.TEXTO_FUERA_DE_ALCANCE
    assert (await agente.reply(mensaje("la bolsa", usuario="u3"))) == vistas.TEXTO_LIMITE_FRECUENCIA
    assert llm.cantidad == 2

    # Un saludo sigue respondiendo porque no consume llamadas a la IA.
    assert (await agente.reply(mensaje("hola", usuario="u3"))).startswith("Hola.")


# --- 2. Retención y expiración por inactividad ---------------------------------------------------


def _sesion_en_confirmacion(incierto: bool = False, id_proceso: str = "proc-fijo-123") -> Sesion:
    datos = DatosContacto(
        nombre="Lucía",
        apellido="Pérez",
        correo="lucia@example.org",
        pais="Chile",
        profesion="Psicóloga",
        nivel_academico=NivelAcademico.UNIVERSITARIO,
    )
    proceso = ProcesoInformacion(
        etapa=EtapaInformacion.CONFIRMANDO,
        datos=datos,
        programa=FOCO,
        id_proceso=id_proceso,
        registro_incierto=incierto,
    )
    return Sesion(
        history=[],
        estado=EstadoConversacion(etapa=Etapa.EN_PROGRAMA, foco=FOCO, informacion=proceso),
        opciones=(Opcion("Sí, enviar", "Sí, confirmo el envío"),),
    )


async def test_p02_sql_y_memoria_expiran_pedido_datos_y_opciones_tras_180_dias(tmp_path):
    """Escenario P02: una sesión de 180 días no recupera pedido pendiente, datos ni opciones."""
    ahora = [datetime(2026, 11, 1, 12, 0, tzinfo=UTC)]
    mem_store = InMemorySessionStore(ahora=lambda: ahora[0], politica=PoliticaRetencion(expiracion_habilitada=True))
    sql_store = SqlSessionStore(
        f"sqlite+aiosqlite:///{tmp_path / 'p02.db'}", ahora=lambda: ahora[0],
        politica=PoliticaRetencion(expiracion_habilitada=True),
    )
    try:
        await mem_store.save("consola:u1", _sesion_en_confirmacion())
        await sql_store.save("consola:u1", _sesion_en_confirmacion())

        # Simulamos que pasaron 180 días (también actualizando updated_at en SQL como en P02).
        hace_180_dias = ahora[0] - timedelta(days=180)
        async with sql_store._engine.begin() as conn:
            await conn.execute(
                update(sesiones)
                .where(sesiones.c.session_key == "consola:u1")
                .values(updated_at=hace_180_dias)
            )
        ahora[0] = ahora[0] + timedelta(days=180)

        for store in (mem_store, sql_store):
            cargada = await store.load("consola:u1")
            assert cargada.estado.informacion is None
            assert cargada.opciones == ()
            assert cargada.history == []
    finally:
        await sql_store.close()


async def test_sesion_expirada_no_reutiliza_confirmacion_antigua_al_decir_si():
    ahora = [datetime(2026, 11, 1, 12, 0, tzinfo=UTC)]
    store = InMemorySessionStore(ahora=lambda: ahora[0], politica=PoliticaRetencion(expiracion_habilitada=True))
    await store.save("consola:u1", _sesion_en_confirmacion())

    # Pasaron 2 días (> ttl_pedido_pendiente de 24h): los datos temporales caducaron.
    ahora[0] += timedelta(days=2)

    llm = ScriptLLM()  # 0 llamadas esperadas
    agente, _, registro = armar(llm, store=store)
    r = await agente.responder(mensaje("sí"))
    assert r.texto == vistas.TEXTO_PEDIDO_EXPIRADO
    assert r.opciones == vistas.MENU_INICIAL
    assert not registro.consultas
    assert llm.cantidad == 0


async def test_confirmacion_vencida_entre_2h_y_24h_exige_revisar_el_resumen_de_nuevo():
    ahora = [datetime(2026, 11, 1, 12, 0, tzinfo=UTC)]
    store = InMemorySessionStore(ahora=lambda: ahora[0], politica=PoliticaRetencion(expiracion_habilitada=True))
    await store.save("consola:u1", _sesion_en_confirmacion())

    # Pasaron 3 horas (> ttl_confirmacion de 2h, < ttl_pedido_pendiente de 24h).
    ahora[0] += timedelta(hours=3)

    llm = ScriptLLM(interpretar("confirmar"), interpretar("confirmar"))
    agente, _, registro = armar(llm, store=store)

    # El primer «sí» no registra: avisa que la confirmación venció y muestra el resumen de nuevo.
    r1 = await agente.responder(mensaje("sí"))
    assert not registro.consultas
    assert r1.texto.startswith("La confirmación anterior venció por inactividad. Por favor, verifique sus datos:")
    assert [o.titulo for o in r1.opciones] == ["Sí, enviar", "Corregir un dato", "Cancelar"]

    # Recién al confirmar sobre el resumen actualizado se registra.
    r2 = await agente.responder(mensaje("sí, enviar"))
    assert len(registro.consultas) == 1
    assert "quedó registrada" in r2.texto


async def test_pedido_con_resultado_incierto_preserva_identidad_para_conciliar_y_no_se_purga_antes_de_tiempo(
    tmp_path, caplog
):
    ahora = [datetime(2026, 11, 1, 12, 0, tzinfo=UTC)]
    politica = PoliticaRetencion(
        expiracion_habilitada=True,
        ttl_confirmacion=timedelta(hours=2),
        ttl_pedido_pendiente=timedelta(hours=24),
        ttl_inactividad_sesion=timedelta(days=2),
        ttl_conciliacion_incierto=timedelta(days=7),
        ttl_retencion_bd=timedelta(days=2),
    )
    sql_store = SqlSessionStore(
        f"sqlite+aiosqlite:///{tmp_path / 'incierto.db'}",
        politica=politica,
        ahora=lambda: ahora[0],
    )
    try:
        registro = RegistroFalso("no_disponible")
        llm = ScriptLLM(
            elegir("pedir_informacion"),
            interpretar("continuar", **DATOS),
            interpretar("confirmar"),
            interpretar("confirmar"),
            interpretar("confirmar"),
        )
        agente, _, _ = armar(llm, registro=registro, store=sql_store)  # type: ignore[arg-type]
        await con_foco(sql_store, FOCO)  # type: ignore[arg-type]

        await agente.responder(mensaje("precio?"))
        await agente.responder(mensaje("mis datos"))
        r_incierto = await agente.responder(mensaje("sí"))
        assert "No pudimos confirmar el registro" in r_incierto.texto
        primer_event_id = registro.consultas[0].event_id

        # Guardamos también una sesión normal sin resultado incierto y una sesión activa.
        await sql_store.save("consola:normal_vieja", _sesion_en_confirmacion(incierto=False))

        # Avanzamos el reloj 3 días (> ttl_pedido_pendiente=24h y > ttl_retencion_bd=2d,
        # pero dentro de ttl_conciliacion_incierto=7d).
        ahora[0] += timedelta(days=3)
        await sql_store.save("consola:activa", Sesion(estado=EstadoConversacion(foco=FOCO)))

        purgador = PurgarSesionesVencidas(sql_store, politica, ahora=lambda: ahora[0])
        with caplog.at_level(logging.INFO):
            resultado_purga = await purgador.ejecutar()

        # Solo se borró la sesión normal vieja (1); la activa y la incierta se preservaron.
        assert resultado_purga.eliminadas == 1
        assert (await sql_store.load("consola:normal_vieja")).estado.foco is None
        assert (await sql_store.load("consola:activa")).estado.foco == FOCO

        # La métrica en logs no contiene datos personales.
        logs = " ".join(r.getMessage() for r in caplog.records)
        assert "Purga de sesiones ejecutada: eliminadas=1" in logs
        assert "lucia@example.org" not in logs.lower()

        # Al volver la persona con el pedido incierto tras 3 días, primero revisa el resumen
        # y al confirmar reutiliza exactamente el mismo event_id para conciliar sin duplicar.
        registro.estado = "duplicada"
        r_resumen = await agente.responder(mensaje("sí"))
        assert r_resumen.texto.startswith("La confirmación anterior venció por inactividad.")
        assert len(registro.consultas) == 1

        r_reintento = await agente.responder(mensaje("sí, confirmo"))
        assert len(registro.consultas) == 2
        assert registro.consultas[1].event_id == primer_event_id
        assert "no se duplicó" in r_reintento.texto
    finally:
        await sql_store.close()
