"""Resumen del servicio para el comando /estado de Telegram. Solo lee; no incluye secretos ni datos de personas."""

import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from asistente.infrastructure.meta.errores import explicar
from asistente.infrastructure.meta.permisos import resumen as resumen_permisos
from asistente.interfaces.meta.rechazos import NOMBRE_RED as _NOMBRE


async def _dato(consulta, por_defecto="sin datos"):
    """Un dato que no se puede leer no tiene que dejar sin respuesta al resto."""
    try:
        return await consulta
    except Exception:
        return por_defecto


def _hora(momento: datetime | None, zona: ZoneInfo) -> str:
    return momento.astimezone(zona).strftime("%d/%m %H:%M") if momento else "ninguno todavía"


async def _permisos(canales) -> list[str]:
    """Una línea por canal que permite consultar los permisos de su token (hoy, Facebook)."""
    async def uno(canal, cliente):
        consulta = getattr(cliente, "permisos", None)
        if consulta is None:
            return ""
        permisos = await _dato(consulta(), None)
        if permisos is None:
            return ""  # Instagram, o una falla al consultar: no suma ruido
        return resumen_permisos(canal, _NOMBRE.get(canal, canal), permisos, datetime.now(UTC))
    return [linea for linea in await asyncio.gather(*(uno(c, cl) for c, cl in canales)) if linea]


async def resumen_estado(runtime, *, enviar: bool, zona: ZoneInfo) -> str:
    salud = getattr(runtime.aplicacion, "salud", None)
    ia = salud.estado() if salud is not None else None
    if ia is None or ia.ok is None:
        linea_ia = "⚪ Gemini: sin uso desde que arrancó"
    else:
        linea_ia = "✅ Gemini responde" if ia.ok else f"❌ Gemini: {ia.mensaje or 'no responde'}"
    canales = list(runtime.clientes.items())
    codigos = await asyncio.gather(*(_dato(c.comprobar(), "error") for _, c in canales))
    lineas = ["Estado del asistente", "", linea_ia]
    lineas += [f"✅ {_NOMBRE.get(canal, canal)} responde" if not codigo else f"❌ {_NOMBRE.get(canal, canal)}: {codigo}. {explicar(codigo)}".rstrip()
               for (canal, _), codigo in zip(canales, codigos, strict=True)]
    lineas += await _permisos(canales)
    lineas.append("✅ Telegram: botones registrados" if runtime.webhook_telegram_ok
                  else f"❌ Telegram: botones sin registrar ({runtime.webhook_telegram_motivo or 'sin intento'})")
    lineas.append("✅ Respuestas reales activas" if enviar else "⚠️ Modo ensayo: no responde a las personas")
    lineas.append("⏸ En pausa: no se contesta a nadie. /reanudar para volver."
                  if getattr(getattr(runtime, "consumidor", None), "pausada", False) else "✅ Sin pausa: el asistente responde")
    lineas.append("")
    if runtime.comentarios is not None:
        ultimo = await _dato(runtime.comentarios.ultimo_recibido())
        lineas.append(f"Último comentario: {ultimo if isinstance(ultimo, str) else _hora(ultimo, zona)}")
        rechazadas = await _dato(runtime.comentarios.rechazadas(datetime.now(UTC) - timedelta(days=7)), {})
        lineas += [f"⚠️ {_NOMBRE.get(canal, canal)} rechazó {n} respuestas a comentarios en los últimos 7 días"
                   for canal, n in rechazadas.items()]
    mensajes = await _dato(runtime.store.recuentos())
    lineas.append(f"Mensajes para revisar: {mensajes if isinstance(mensajes, str) else mensajes.get('review', 0)}")
    if getattr(runtime, "silenciadas", None) is not None:
        silenciadas = await _dato(runtime.silenciadas.store.contar())
        lineas.append(f"Conversaciones silenciadas: {silenciadas}" + (" (/silenciadas)" if silenciadas not in (0, "sin datos") else ""))
    if runtime.decisiones is not None:
        lineas.append(f"Comentarios por decidir: {await _dato(runtime.decisiones.contar_pendientes())}")
    if runtime.publicaciones is not None:
        lineas.append(f"Publicaciones por vincular: {await _dato(runtime.publicaciones.store.contar_por_decidir())}")
        if runtime.publicaciones.ultimo_error:
            lineas.append(f"⚠️ Publicaciones: {runtime.publicaciones.ultimo_error}")
    return "\n".join(lineas)
