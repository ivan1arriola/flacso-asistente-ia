"""Ramas de guardrails y retención que los escenarios de punta a punta no recorren (relojes inyectados)."""

import asyncio
import logging
from collections import deque
from datetime import UTC, datetime, timedelta, timezone

from asistente.application.guardrails import Admision, LimitadorFrecuencia, Limits
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
from asistente.application.retencion import (
    PoliticaRetencion,
    PurgarSesionesVencidas,
    TareaPurgaPeriodica,
    a_utc,
    aplicar_expiracion,
    tiene_registro_incierto_vigente,
)
from asistente.domain.consulta_informacion import DatosContacto, EtapaInformacion, ProcesoInformacion
from asistente.domain.conversacion import Etapa, EstadoConversacion
from asistente.domain.programas import Categoria, Foco

AHORA = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
FOCO = Foco(Categoria.OFERTA, 17, "Maestría en Género")
ACTIVA = PoliticaRetencion(expiracion_habilitada=True)


def _sesion(etapa=EtapaInformacion.CONFIRMANDO, incierto=False, foco=FOCO):
    info = ProcesoInformacion(etapa, DatosContacto(nombre="Lucía"), foco, registro_incierto=incierto)
    return Sesion(estado=EstadoConversacion(Etapa.EN_PROGRAMA, foco, info), opciones=())


# --- Limitador -------------------------------------------------------------------------------


def test_admitir_llamada_ia_cuando_supera_el_tope_global_la_rechaza_y_luego_se_recupera():
    reloj = [0.0]
    lim = LimitadorFrecuencia(
        Limits(ventana_frecuencia_segundos=10.0, max_llamadas_ia_globales_por_ventana=1), lambda: reloj[0]
    )
    assert lim.admitir_llamada_ia() is True
    assert lim.admitir_llamada_ia() is False
    reloj[0] = 11.0
    assert lim.admitir_llamada_ia() is True


def test_admitir_llamada_ia_sin_tope_siempre_admite():
    assert LimitadorFrecuencia(Limits(max_llamadas_ia_globales_por_ventana=0)).admitir_llamada_ia() is True


def test_admitir_mensaje_cuando_la_ventana_vence_descarta_la_cola_de_la_sesion():
    reloj = [0.0]
    lim = LimitadorFrecuencia(Limits(ventana_frecuencia_segundos=10.0, max_mensajes_por_ventana=1), lambda: reloj[0])
    assert lim.admitir_mensaje("k") is Admision.ADMITIDO and lim.admitir_mensaje("k") is Admision.PRIMER_RECHAZO
    reloj[0] = 20.0
    assert lim.admitir_mensaje("k") is Admision.ADMITIDO


def test_limpiar_con_ventana_cero_vacia_la_cola():
    lim = LimitadorFrecuencia(Limits(ventana_frecuencia_segundos=0.0))
    cola = deque([1.0, 2.0])
    lim._limpiar(cola, 5.0)
    assert not cola


# --- a_utc -----------------------------------------------------------------------------------


def test_a_utc_sin_valor_devuelve_none():
    assert a_utc(None) is None


def test_a_utc_con_texto_iso_lo_interpreta_como_utc():
    assert a_utc("2026-11-01T12:00:00") == AHORA


def test_a_utc_con_texto_invalido_devuelve_none():
    assert a_utc("no es fecha") is None


def test_a_utc_con_zona_distinta_convierte_a_utc():
    assert a_utc(datetime(2026, 11, 1, 9, 0, tzinfo=timezone(timedelta(hours=-3)))) == AHORA


# --- aplicar_expiracion ----------------------------------------------------------------------


def test_aplicar_expiracion_con_politica_apagada_devuelve_la_misma_sesion():
    s = _sesion()
    assert aplicar_expiracion(s, AHORA - timedelta(days=999), AHORA, PoliticaRetencion()) is s


def test_aplicar_expiracion_sin_marca_de_tiempo_devuelve_la_misma_sesion():
    s = _sesion()
    assert aplicar_expiracion(s, None, AHORA, ACTIVA) is s


def test_aplicar_expiracion_con_marca_futura_devuelve_la_misma_sesion():
    s = _sesion()
    assert aplicar_expiracion(s, AHORA + timedelta(hours=1), AHORA, ACTIVA) is s


def test_aplicar_expiracion_con_registro_incierto_pasada_la_conciliacion_descarta_el_pedido():
    r = aplicar_expiracion(_sesion(incierto=True), AHORA - timedelta(days=31), AHORA, ACTIVA)
    assert r.estado.informacion is None and r.estado.pedido_expirado is True and r.history == []


def test_aplicar_expiracion_con_registro_incierto_pasada_la_confirmacion_exige_revisar_y_conserva_el_pedido():
    r = aplicar_expiracion(_sesion(incierto=True), AHORA - timedelta(hours=3), AHORA, ACTIVA)
    assert r.estado.informacion.confirmacion_expirada is True
    assert r.estado.informacion.etapa is EtapaInformacion.RECOPILANDO
    assert r.estado.informacion.registro_incierto is True


def test_aplicar_expiracion_con_registro_incierto_reciente_no_cambia_el_pedido():
    r = aplicar_expiracion(_sesion(incierto=True), AHORA - timedelta(minutes=5), AHORA, ACTIVA)
    assert r.estado.informacion.etapa is EtapaInformacion.CONFIRMANDO


def test_aplicar_expiracion_con_pedido_pendiente_pasadas_24_horas_lo_descarta():
    r = aplicar_expiracion(_sesion(), AHORA - timedelta(hours=25), AHORA, ACTIVA)
    assert r.estado.informacion is None and r.estado.pedido_expirado is True


def test_aplicar_expiracion_con_confirmacion_vieja_vuelve_a_recopilar():
    r = aplicar_expiracion(_sesion(), AHORA - timedelta(hours=3), AHORA, ACTIVA)
    assert r.estado.informacion.confirmacion_expirada is True
    assert r.estado.informacion.etapa is EtapaInformacion.RECOPILANDO


def test_aplicar_expiracion_con_pedido_fuera_de_confirmacion_pasada_la_confirmacion_lo_conserva():
    r = aplicar_expiracion(_sesion(EtapaInformacion.RECOPILANDO), AHORA - timedelta(hours=3), AHORA, ACTIVA)
    assert r.estado.informacion.confirmacion_expirada is False


def test_aplicar_expiracion_pasada_la_hora_quita_las_opciones_y_antes_las_conserva():
    s = Sesion(estado=EstadoConversacion(Etapa.EXPLORANDO), opciones=(Opcion("A"),))
    assert aplicar_expiracion(s, AHORA - timedelta(hours=2), AHORA, ACTIVA).opciones == ()
    assert aplicar_expiracion(s, AHORA - timedelta(minutes=5), AHORA, ACTIVA).opciones == (Opcion("A"),)


def test_aplicar_expiracion_con_sesion_inactiva_y_sin_pedido_reinicia_la_conversacion():
    s = Sesion(history=[], estado=EstadoConversacion(Etapa.EN_PROGRAMA, FOCO))
    r = aplicar_expiracion(s, AHORA - timedelta(days=181), AHORA, ACTIVA)
    assert r.estado == EstadoConversacion() and r.history == []


def test_aplicar_expiracion_con_sesion_inactiva_y_registro_incierto_vigente_conserva_el_pedido_con_programa():
    ttl = PoliticaRetencion(expiracion_habilitada=True, ttl_inactividad_sesion=timedelta(days=1))
    r = aplicar_expiracion(_sesion(incierto=True), AHORA - timedelta(days=2), AHORA, ttl)
    assert r.estado.informacion.registro_incierto is True
    assert r.estado.etapa is Etapa.EN_PROGRAMA and r.estado.foco == FOCO


def test_aplicar_expiracion_con_sesion_inactiva_y_pedido_incierto_sin_programa_vuelve_a_inicio():
    ttl = PoliticaRetencion(expiracion_habilitada=True, ttl_inactividad_sesion=timedelta(days=1))
    r = aplicar_expiracion(_sesion(incierto=True, foco=None), AHORA - timedelta(days=2), AHORA, ttl)
    assert r.estado.etapa is Etapa.INICIO and r.estado.informacion is not None


# --- tiene_registro_incierto_vigente ---------------------------------------------------------


def test_registro_incierto_vigente_sin_marca_o_anterior_al_limite_es_falso():
    limite = AHORA - timedelta(days=30)
    assert tiene_registro_incierto_vigente(_sesion(incierto=True), None, limite) is False
    assert tiene_registro_incierto_vigente(_sesion(incierto=True), limite - timedelta(days=1), limite) is False


def test_registro_incierto_vigente_con_sesion_depende_del_indicador():
    limite = AHORA - timedelta(days=30)
    assert tiene_registro_incierto_vigente(_sesion(incierto=True), AHORA, limite) is True
    assert tiene_registro_incierto_vigente(_sesion(incierto=False), AHORA, limite) is False
    assert tiene_registro_incierto_vigente(Sesion(), AHORA, limite) is False


def test_registro_incierto_vigente_con_diccionario_lee_el_indicador_guardado():
    limite = AHORA - timedelta(days=30)
    assert tiene_registro_incierto_vigente({"estado": {"informacion": {"registro_incierto": True}}}, AHORA, limite)
    assert not tiene_registro_incierto_vigente({"estado": {"informacion": {"registro_incierto": False}}}, AHORA, limite)
    assert not tiene_registro_incierto_vigente({"estado": None}, AHORA, limite)
    assert not tiene_registro_incierto_vigente({"estado": {"informacion": None}}, AHORA, limite)


# --- Purga -----------------------------------------------------------------------------------


async def test_purgar_cuando_el_almacen_no_sabe_purgar_devuelve_cero_con_los_cortes():
    r = await PurgarSesionesVencidas(object(), PoliticaRetencion(), lambda: AHORA).ejecutar()
    assert r.eliminadas == 0 and r.corte_inactividad == AHORA - timedelta(days=30)


async def test_purgar_con_almacen_que_purga_informa_lo_eliminado_y_registra_sin_datos(caplog):
    class Almacen:
        async def purge_older_than(self, corte, preservar_inciertos_hasta):
            self.args = (corte, preservar_inciertos_hasta)
            return 3

    almacen = Almacen()
    with caplog.at_level(logging.INFO):
        r = await PurgarSesionesVencidas(almacen, PoliticaRetencion(), lambda: AHORA).ejecutar()
    assert r.eliminadas == 3 and almacen.args == (r.corte_inactividad, r.corte_inciertos)
    assert "eliminadas=3" in caplog.text


# --- Tarea periódica -------------------------------------------------------------------------


class _Purgador:
    def __init__(self, falla=False):
        self.llamadas = 0
        self.falla = falla

    async def ejecutar(self):
        self.llamadas += 1
        if self.falla:
            raise RuntimeError("secreto")


async def test_tarea_periodica_ejecuta_la_purga_y_se_detiene_al_cerrar():
    p = _Purgador()
    tarea = TareaPurgaPeriodica(p)
    tarea._intervalo = 0.01
    tarea.iniciar()
    tarea.iniciar()  # idempotente mientras corre
    await asyncio.sleep(0.05)
    await tarea.close()
    assert p.llamadas >= 1 and tarea._tarea is None
    await tarea.close()  # cerrar dos veces no falla


async def test_tarea_periodica_cuando_la_purga_falla_sigue_viva_y_no_filtra_el_mensaje(caplog):
    p = _Purgador(falla=True)
    tarea = TareaPurgaPeriodica(p)
    tarea._intervalo = 0.01
    with caplog.at_level(logging.WARNING):
        tarea.iniciar()
        await asyncio.sleep(0.05)
        await tarea.close()
    assert p.llamadas >= 2
    assert "RuntimeError" in caplog.text and "secreto" not in caplog.text


# --- Sin tope y recorte del historial --------------------------------------------------------


def test_admitir_mensaje_sin_tope_siempre_admite():
    lim = LimitadorFrecuencia(Limits(max_mensajes_por_ventana=0))
    assert all(lim.admitir_mensaje("k") is Admision.ADMITIDO for _ in range(50))


def test_trim_history_cuando_cabe_devuelve_el_historial_tal_cual():
    from asistente.application.guardrails import trim_history
    from asistente.application.llm import Message

    historial = [Message(role="user", text="a"), Message(role="assistant", text="b")]
    assert trim_history(historial, 5) is historial


def test_trim_history_al_recortar_descarta_hasta_un_turno_del_usuario():
    from asistente.application.guardrails import trim_history
    from asistente.application.llm import Message

    historial = [Message(role="user", text="a"), Message(role="assistant", text="b"), Message(role="user", text="c")]
    assert trim_history(historial, 2) == [Message(role="user", text="c")]
