"""Moderación con una persona al mando: se detecta, se avisa por Telegram y una persona decide.

El sistema nunca oculta ni elimina por su cuenta. Un comentario sospechoso llega a Telegram con tres botones
(ocultar, eliminar, falsa alarma); eliminar pide una segunda confirmación porque no se puede deshacer, y un
comentario oculto puede volver a mostrarse. Si falla el evaluador, el comentario sigue su curso normal (ocultar de más es peor que dejar pasar);
si falla el aviso, queda «aviso_fallido» a la espera de un reintento o de una decisión desde el panel.
"""

import asyncio
import logging
from dataclasses import dataclass

from asistente.application.moderacion import ClasificadorModeracion
from asistente.domain.moderacion import NOMBRES_CATEGORIA, Veredicto, es_sospechoso
from asistente.infrastructure.meta.errores import explicar
from asistente.infrastructure.meta.models import ResultadoEnvio

log = logging.getLogger(__name__)

PREFIJO = "m"
_LINEA = {
    "oculto": "🙈 Ocultado por {quien}",
    "eliminado": "🗑 Eliminado por {quien}",
    "falsa_alarma": "✅ Falsa alarma, marcado por {quien}. Sigue su curso normal.",
    "mostrado": "👁 Vuelto a mostrar por {quien}",
}


def dato(accion: str, comentario_id: str) -> str:
    """callback_data de un botón: «m:<acción>:<comentario>» (Telegram admite hasta 64 bytes)."""
    return f"{PREFIJO}:{accion}:{comentario_id}"


def _motivo(resultado: ResultadoEnvio) -> str:
    codigo = resultado.codigo or resultado.estado
    return f"({codigo}). {explicar(codigo)}".rstrip()


def texto_no_autorizado(usuario_id: str) -> str:
    """Qué hacer para poder decidir. Cabe en la ventana de Telegram (200 caracteres)."""
    return (f"No estás autorizado/a para decidir. Tu ID de Telegram es {usuario_id}. "
            "Un administrador puede agregarlo en el panel: Configuración, Telegram.")


TEXTO_ENSAYO_NO_ELIMINA = "En modo ensayo no se elimina en Instagram."  # eliminar no se deshace: solo con envíos reales


def _botones_decision(comentario_id: str, con_eliminar: bool = True) -> list[list[tuple[str, str]]]:
    primera = [("🙈 Ocultar", dato("h", comentario_id))]
    if con_eliminar:
        primera.append(("🗑 Eliminar", dato("e", comentario_id)))
    return [primera, [("✅ Falsa alarma", dato("f", comentario_id))]]


def _botones_confirmar(comentario_id: str) -> list[list[tuple[str, str]]]:
    return [[("🗑 Sí, eliminar", dato("ec", comentario_id)), ("↩️ Cancelar", dato("x", comentario_id))]]


@dataclass(frozen=True)
class Resultado:
    ok: bool
    mensaje: str  # corto, sin valores sensibles; se muestra a quien decidió


class DecisionesModeracion:
    """Ejecuta lo que decide una persona, venga de un botón de Telegram o del panel."""

    def __init__(self, store, comentarios, instagram, telegram=None, usuarios_autorizados: frozenset[str] = frozenset(),
                 permite_eliminar: bool = True, facebook=None):
        self._store, self._comentarios, self._instagram, self._facebook = store, comentarios, instagram, facebook
        self._telegram = telegram
        self._autorizados = usuarios_autorizados
        self._reenvio = asyncio.Lock()
        self._permite_eliminar = permite_eliminar  # False en ensayo: solo acciones reversibles

    @property
    def secreto(self) -> str:
        return self._telegram.secreto if self._telegram else ""

    async def registrar_webhook(self, url: str) -> tuple[bool, str]:
        if self._telegram is None:
            return False, "sin_telegram"
        ok, motivo = await self._telegram.registrar_webhook(url)
        if ok:
            log.info("Webhook de Telegram registrado")
        else:
            log.warning("No se pudo registrar el webhook de Telegram (%s): los botones no van a responder", motivo)
        return ok, motivo

    # --- Decisiones --------------------------------------------------------------------------------

    async def aplicar(self, comentario_id: str, accion: str, quien: str) -> Resultado:
        """`accion`: ocultar, eliminar, falsa_alarma, mostrar u ocultar_igual (cambiar de idea tras no ocultar)."""
        fila = await self._store.obtener(comentario_id)
        if fila is None:
            return Resultado(False, "No hay un aviso de moderación para ese comentario.")
        if accion == "mostrar":
            return await self._mostrar(fila, quien)
        if accion == "reintentar_aviso":
            return await self._reintentar_aviso(fila)
        if accion == "eliminar" and not self._permite_eliminar:
            return Resultado(False, TEXTO_ENSAYO_NO_ELIMINA)
        cambio_de_idea, en_cola = accion == "ocultar_igual", ""
        if cambio_de_idea:
            if fila["estado"] not in ("falsa_alarma", "mostrado"):
                return Resultado(False, "Ese comentario no está para volver a ocultar.")
            origen, accion = fila["estado"], "ocultar"
        else:
            origen = "aviso_fallido" if fila["estado"] == "aviso_fallido" else "pendiente"
        if not await self._store.transicion(comentario_id, origen, "procesando"):
            return Resultado(False, "Ese comentario ya fue resuelto o se está resolviendo.")

        if accion == "falsa_alarma":
            await self._store.transicion(comentario_id, "procesando", "falsa_alarma", quien)
            await self._comentarios.devolver_a_la_cola(comentario_id)  # vuelve al flujo normal
            await self._cerrar_aviso(fila, "falsa_alarma", quien)
            return Resultado(True, "Marcado como falsa alarma.")

        if cambio_de_idea:  # puede estar en plena respuesta automática: primero se frena
            en_cola = await self._comentarios.retirar_de_la_cola(comentario_id)
        resultado, destino, nota = await self._actuar(accion, comentario_id)
        if resultado.estado != "enviada":
            await self._store.transicion(comentario_id, "procesando", origen, fila["decidido_por"])  # se puede reintentar
            sigue = "Sigue pendiente."
            if cambio_de_idea:
                sigue = "Sigue visible." if resultado.estado == "rechazada" else "Puede haberse ocultado: revisalo en la red."
                if en_cola:
                    await self._comentarios.marcar(comentario_id, en_cola, "")
            return Resultado(False, f"{await self._red(comentario_id)} no lo pudo {nota} {_motivo(resultado)} {sigue}")
        await self._store.transicion(comentario_id, "procesando", destino, quien)
        if cambio_de_idea:
            await self._comentarios.marcar_moderado(comentario_id, "hidden")
        else:
            await self._comentarios.marcar(comentario_id, "moderation", {"oculto": "hidden", "eliminado": "deleted"}[destino])
        await self._cerrar_aviso(fila, destino, quien)
        return Resultado(True, "Comentario oculto." if destino == "oculto" else "Comentario eliminado.")

    async def _cliente(self, comentario_id: str):
        """El cliente de la red donde está el comentario (Facebook si se guardó como de la Página)."""
        return self._facebook if await self._comentarios.canal(comentario_id) == "messenger" else self._instagram

    async def _red(self, comentario_id: str) -> str:
        return "Facebook" if await self._comentarios.canal(comentario_id) == "messenger" else "Instagram"

    async def _actuar(self, accion: str, comentario_id: str):
        try:
            cliente = await self._cliente(comentario_id)
            if accion == "eliminar":
                return await cliente.eliminar_comentario(comentario_id), "eliminado", "eliminar"
            return await cliente.ocultar_comentario(comentario_id), "oculto", "ocultar"
        except Exception as exc:
            log.warning("Falló una acción de moderación (%s)", type(exc).__name__)
            return ResultadoEnvio("incierta", codigo="error_local"), "oculto", "procesar"

    async def _reintentar_aviso(self, fila: dict) -> Resultado:
        comentario_id = fila["comentario_id"]
        if self._telegram is None:
            return Resultado(False, "Telegram no está configurado.")
        if not await self._store.transicion(comentario_id, "aviso_fallido", "procesando"):
            return Resultado(False, "Ese aviso ya no está pendiente de reenvío.")
        mensaje_id, motivo = await self._telegram.enviar_con_botones(
            fila["aviso"], _botones_decision(comentario_id, self._permite_eliminar) + await self._fila_siguiente(comentario_id))
        if mensaje_id is None:
            await self._store.transicion(comentario_id, "procesando", "aviso_fallido")
            return Resultado(False, f"Telegram no aceptó el aviso ({motivo}).")
        await self._store.fijar_mensaje(comentario_id, mensaje_id)
        await self._store.transicion(comentario_id, "procesando", "pendiente")
        await self._comentarios.marcar(comentario_id, "moderation", "pending")
        return Resultado(True, "Aviso reenviado por Telegram.")

    async def _mostrar(self, fila: dict, quien: str) -> Resultado:
        if fila["estado"] != "oculto":
            return Resultado(False, "Ese comentario no está oculto.")
        try:
            r = await (await self._cliente(fila["comentario_id"])).ocultar_comentario(fila["comentario_id"], False)
        except Exception as exc:
            log.warning("Falló volver a mostrar un comentario (%s)", type(exc).__name__)
            return Resultado(False, f"No se pudo consultar a {await self._red(fila['comentario_id'])}.")
        if r.estado != "enviada":
            return Resultado(False, f"{await self._red(fila['comentario_id'])} no lo volvió a mostrar {_motivo(r)}")
        await self._store.transicion(fila["comentario_id"], "oculto", "mostrado", quien)
        await self._comentarios.marcar_moderado(fila["comentario_id"], "shown")
        await self._cerrar_aviso(fila, "mostrado", quien)
        return Resultado(True, "El comentario se volvió a mostrar.")

    async def _cerrar_aviso(self, fila: dict, estado: str, quien: str) -> None:
        """Deja el mensaje de Telegram con lo decidido y, salvo si se eliminó, un botón para cambiar de idea."""
        if self._telegram is None or not fila.get("mensaje_id"):
            return
        texto = f"{fila['aviso']}\n\n{_LINEA[estado].format(quien=quien)}"
        botones = []
        if estado == "oculto":
            botones = [[("👁 Mostrar de nuevo", dato("m", fila["comentario_id"]))]]
        elif estado in ("falsa_alarma", "mostrado"):
            botones = [[("🙈 Ocultar igual", dato("hi", fila["comentario_id"]))]]
        botones += await self._fila_siguiente(fila["comentario_id"])
        ok, motivo = await self._telegram.editar(fila["mensaje_id"], texto, botones or None)
        if not ok:
            log.warning("No se pudo actualizar el mensaje de Telegram (%s)", motivo)

    # --- Pendientes ----------------------------------------------------------------------------------

    async def contar_pendientes(self) -> int:
        return await self._store.contar_por_decidir()

    async def _fila_siguiente(self, comentario_id: str) -> list[list[tuple[str, str]]]:
        """Botón para seguir con el próximo comentario, si después de este queda alguno."""
        if await self._store.siguiente_por_decidir(comentario_id) is None:
            return []
        return [[("⏭ Siguiente comentario", dato("n", comentario_id))]]

    async def enviar_siguiente(self, despues_de: str = "") -> str:
        """Vuelve a mandar el próximo pendiente con sus botones; el aviso anterior se cierra. Devuelve qué decir."""
        async with self._reenvio:
            return await self._enviar_siguiente(despues_de)

    async def _enviar_siguiente(self, despues_de: str) -> str:
        fila = await self._store.siguiente_por_decidir(despues_de)
        if fila is None:
            return "No quedan más comentarios pendientes."
        comentario_id = fila["comentario_id"]
        if fila["estado"] == "aviso_fallido":
            resultado = await self._reintentar_aviso(fila)
            return "" if resultado.ok else resultado.mensaje
        botones = _botones_decision(comentario_id, self._permite_eliminar) + await self._fila_siguiente(comentario_id)
        mensaje_id, motivo = await self._telegram.enviar_con_botones(fila["aviso"], botones)
        if mensaje_id is None:
            return f"Telegram no aceptó el aviso ({motivo})."
        await self._store.fijar_mensaje(comentario_id, mensaje_id)
        if fila["mensaje_id"]:
            ok, motivo = await self._telegram.editar(
                fila["mensaje_id"], f"{fila['aviso']}\n\n⬇️ Este aviso se volvió a mandar más abajo.", None)
            if not ok:
                log.warning("No se pudo cerrar el aviso anterior (%s)", motivo)
        return ""

    # --- Pulsaciones de Telegram ---------------------------------------------------------------------

    async def desde_telegram(self, actualizacion: dict) -> None:
        """Procesa una pulsación. Solo cuenta si viene del chat configurado (y de un usuario autorizado)."""
        if self._telegram is None:
            return
        pulsacion = actualizacion.get("callback_query")
        if not isinstance(pulsacion, dict):
            return
        mensaje = pulsacion.get("message") or {}
        if str((mensaje.get("chat") or {}).get("id", "")) != self._telegram.chat_id:
            return  # otro chat: se ignora sin responder
        usuario = pulsacion.get("from") or {}
        usuario_id = str(usuario.get("id", ""))
        pulsacion_id = str(pulsacion.get("id", ""))

        async def responder(texto: str = "", alerta: bool = False) -> None:
            await self._telegram.responder_pulsacion(pulsacion_id, texto, alerta=alerta)

        if usuario_id not in self._autorizados:
            await self._telegram.responder_pulsacion(pulsacion_id, texto_no_autorizado(usuario_id), alerta=True)
            return
        partes = str(pulsacion.get("data", "")).split(":", 2)
        if len(partes) != 3 or partes[0] != PREFIJO or not partes[2]:
            await responder()
            return
        accion, comentario_id = partes[1], partes[2]

        if accion == "n":
            await responder(await self.enviar_siguiente("" if comentario_id == "0" else comentario_id))
            return
        if accion == "e" and not self._permite_eliminar:
            await responder(TEXTO_ENSAYO_NO_ELIMINA)
            return
        if accion in ("e", "x"):  # eliminar pide confirmación; cancelar vuelve a los tres botones
            fila = await self._store.obtener(comentario_id)
            if fila is None or fila["estado"] != "pendiente":
                await responder("Ese comentario ya fue resuelto.")
                return
            if accion == "e":
                await self._telegram.editar(
                    fila["mensaje_id"], f"{fila['aviso']}\n\n⚠️ Eliminar es definitivo y no se puede deshacer. ¿Confirmás?",
                    _botones_confirmar(comentario_id))
            else:
                await self._telegram.editar(fila["mensaje_id"], fila["aviso"], _botones_decision(comentario_id, self._permite_eliminar)
                                            + await self._fila_siguiente(comentario_id))
            await responder()
            return

        traduccion = {"h": "ocultar", "ec": "eliminar", "f": "falsa_alarma", "m": "mostrar", "hi": "ocultar_igual"}
        if accion not in traduccion:
            await responder()
            return
        resultado = await self.aplicar(comentario_id, traduccion[accion], f"telegram:{usuario_id}")
        await responder(resultado.mensaje, alerta=not resultado.ok)  # un fallo se lee en una ventana, no al pasar


class Moderacion:
    """Detecta comentarios sospechosos y los manda a Telegram para que una persona decida."""

    def __init__(self, clasificador: ClasificadorModeracion, telegram, store, permite_eliminar: bool = True) -> None:
        self._permite_eliminar = permite_eliminar
        self._clasificador = clasificador
        self._telegram = telegram
        self._store = store

    async def revisar(self, comentario, comentarios, cliente) -> bool:
        """True si el comentario queda a la espera de una decisión (no sigue el flujo normal)."""
        previo = await self._store.obtener(comentario.comentario_id)
        if previo is not None:
            return previo["estado"] != "falsa_alarma"  # una falsa alarma vuelve al flujo normal, sin reevaluar
        try:
            veredicto = await self._clasificador.evaluar(comentario.texto)
        except Exception as exc:
            log.warning("Moderación no disponible (%s): el comentario sigue su curso", type(exc).__name__)
            return False
        if veredicto is None or not es_sospechoso(veredicto):
            return False

        aviso = await self._armar_aviso(comentario, veredicto, cliente)
        if not await self._store.crear(comentario.comentario_id, comentario.publicacion_id, comentario.texto,
                                       veredicto.categoria, veredicto.motivo, aviso, ",".join(veredicto.fuentes)):
            return True
        mensaje_id, motivo = await self._telegram.enviar_con_botones(
            aviso, _botones_decision(comentario.comentario_id, self._permite_eliminar))
        if mensaje_id is None:
            # Nadie lo vio: queda a la espera (panel: reintentar el aviso o decidir) y no sigue el flujo normal.
            log.warning("No se pudo avisar por Telegram (%s): queda a la espera en el panel", motivo)
            await self._store.transicion(comentario.comentario_id, "pendiente", "aviso_fallido")
            await comentarios.marcar(comentario.comentario_id, "moderation", "alert_failed")
            return True
        await self._store.fijar_mensaje(comentario.comentario_id, mensaje_id)
        await comentarios.marcar(comentario.comentario_id, "moderation", "pending")
        return True

    @staticmethod
    async def _armar_aviso(comentario, veredicto: Veredicto, cliente) -> str:
        usuario, enlace = "", ""
        try:
            usuario, enlace = await cliente.detalle_comentario(comentario.comentario_id, comentario.publicacion_id)
        except Exception:
            pass
        facebook = comentario.channel == "messenger"
        lineas = [f"⚠️ Comentario sospechoso en {'Facebook' if facebook else 'Instagram'}", "",
                  f"Motivo: {NOMBRES_CATEGORIA.get(veredicto.categoria, veredicto.categoria)}"
                  f" · confianza {veredicto.confianza}"]
        if veredicto.fuentes:
            lineas.append(f"Detectado por: {' + '.join(veredicto.fuentes)}")
        if veredicto.motivo:
            lineas.append(f"Detalle: {veredicto.motivo}")
        if usuario:
            lineas.append(f"Usuario: {usuario if facebook else '@' + usuario}")
        lineas.append(f"Publicación: {enlace or comentario.publicacion_id}")
        lineas += ["", f"Comentario: «{comentario.texto.strip()[:500]}»", "", "¿Qué hacemos?"]
        return "\n".join(lineas)
