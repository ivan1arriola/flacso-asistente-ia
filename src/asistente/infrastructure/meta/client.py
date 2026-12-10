"""Cliente HTTP asíncrono para las APIs Graph de Meta."""

import asyncio
import hashlib
import hmac
import re
from time import monotonic
from typing import Any
import httpx

from asistente.infrastructure.meta.models import MetaCuenta, PublicacionMeta, ResultadoEnvio
from asistente.infrastructure.meta.publicaciones import codigo_de_publicacion
from asistente.interfaces.presentacion import (
    Mensaje,
    MensajeBotones,
    MensajeLista,
    MensajeRespuestasRapidas,
    MensajeTexto,
)


def calcular_appsecret_proof(access_token: str, app_secret: str) -> str:
    """Calcula appsecret_proof (HMAC-SHA256 hex); devuelve vacío si falta token o secreto."""
    if not access_token or not app_secret:
        return ""
    return hmac.new(
        app_secret.encode("utf-8"),
        access_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


class MetaClient:
    """Cliente para la API Graph de Meta (Instagram y Facebook Messenger)."""

    def __init__(self, cuenta: MetaCuenta, http: httpx.AsyncClient | None = None) -> None:
        self.cuenta = cuenta
        self._propio = http is None
        self._http = http if http is not None else httpx.AsyncClient(follow_redirects=False, timeout=8.0)
        self._cache_publicaciones: dict[tuple[bool, str], tuple[float, PublicacionMeta | None]] = {}

    async def close(self) -> None:
        """Cierra el cliente HTTP si fue instanciado internamente."""
        if self._propio:
            await self._http.aclose()

    async def enviar(self, user_id: str, mensaje: Mensaje) -> ResultadoEnvio:
        """Envía un mensaje a un destinatario a través de la API Graph.

        Traduce las opciones y plantillas en payloads de Meta sin truncar
        silenciosamente. Clasifica el resultado en 'enviada', 'rechazada' o
        'incierta'. No efectúa reintentos automáticos ni registra datos privados.
        """
        body = self._construir_body(user_id, mensaje)
        return await self._post(f"{self._base()}/{self.cuenta.account_id}/messages", body, "message_id")

    async def responder_privado(self, comentario_id: str, texto: str) -> ResultadoEnvio:
        """Private Reply: el único mensaje que se puede mandar a quien comentó antes de que escriba."""
        body = {"recipient": {"comment_id": comentario_id}, "message": {"text": texto}}
        return await self._post(f"{self._base()}/{self.cuenta.account_id}/messages", body, "message_id")

    async def responder_publico(self, comentario_id: str, texto: str) -> ResultadoEnvio:
        """Respuesta visible debajo del comentario."""
        ruta = "comments" if self.cuenta.channel == "messenger" else "replies"
        return await self._post(f"{self._base()}/{comentario_id}/{ruta}", {"message": texto}, "id")

    async def ocultar_comentario(self, comentario_id: str, ocultar: bool = True) -> ResultadoEnvio:
        """Oculta (o vuelve a mostrar) un comentario. No lo borra: lo ve solo quien lo escribió.

        Meta no permite ocultar los comentarios de la propia cuenta ni los de transmisiones en vivo.
        """
        url = f"{self._base()}/{comentario_id}"
        headers = {"Authorization": f"Bearer {self.cuenta.access_token}"}
        parametro = "is_hidden" if self.cuenta.channel == "messenger" else "hide"
        try:
            respuesta = await self._http.post(
                url, params=self._params({parametro: "true" if ocultar else "false"}),
                headers=headers, follow_redirects=False,
            )
        except httpx.TimeoutException:
            return ResultadoEnvio(estado="incierta", codigo="timeout")
        except Exception:
            return ResultadoEnvio(estado="incierta", codigo="error_transporte")
        if respuesta.is_success:
            try:
                if respuesta.json().get("success") is True:
                    return ResultadoEnvio(estado="enviada")
            except Exception:
                pass
            return ResultadoEnvio(estado="incierta", codigo="2xx_sin_success")
        if 400 <= respuesta.status_code < 500:
            codigo = f"http_{respuesta.status_code}"
            try:
                interno = respuesta.json().get("error", {}).get("code")
                if isinstance(interno, int) and not isinstance(interno, bool):
                    codigo += f":{interno}"
            except Exception:
                pass
            return ResultadoEnvio(estado="rechazada", codigo=codigo)
        return ResultadoEnvio(estado="incierta", codigo=f"http_{respuesta.status_code}")

    async def eliminar_comentario(self, comentario_id: str) -> ResultadoEnvio:
        """Elimina un comentario de forma definitiva. Solo se usa tras una decisión humana confirmada."""
        headers = {"Authorization": f"Bearer {self.cuenta.access_token}"}
        try:
            respuesta = await self._http.delete(
                f"{self._base()}/{comentario_id}", params=self._params(), headers=headers,
                follow_redirects=False,
            )
        except httpx.TimeoutException:
            return ResultadoEnvio(estado="incierta", codigo="timeout")
        except Exception:
            return ResultadoEnvio(estado="incierta", codigo="error_transporte")
        if respuesta.is_success:
            try:
                if respuesta.json().get("success") is True:
                    return ResultadoEnvio(estado="enviada")
            except Exception:
                pass
            return ResultadoEnvio(estado="incierta", codigo="2xx_sin_success")
        if 400 <= respuesta.status_code < 500:
            codigo = f"http_{respuesta.status_code}"
            try:
                interno = respuesta.json().get("error", {}).get("code")
                if isinstance(interno, int) and not isinstance(interno, bool):
                    codigo += f":{interno}"
            except Exception:
                pass
            return ResultadoEnvio(estado="rechazada", codigo=codigo)
        return ResultadoEnvio(estado="incierta", codigo=f"http_{respuesta.status_code}")

    async def detalle_comentario(self, comentario_id: str, publicacion_id: str) -> tuple[str, str]:
        """(usuario, enlace de la publicación) para el aviso a quien modera. Mejor esfuerzo: vacío si falla."""
        headers = {"Authorization": f"Bearer {self.cuenta.access_token}"}
        facebook = self.cuenta.channel == "messenger"

        async def pedir(ruta: str, campo: str) -> str:
            try:
                r = await self._http.get(
                    f"{self._base()}/{ruta}", params=self._params({"fields": campo}), headers=headers,
                    follow_redirects=False,
                )
                datos = r.json() if r.is_success else {}
                # En Facebook el usuario viene anidado: from{name}.
                valor = (datos.get("from") or {}).get("name") if campo == "from{name}" else datos.get(campo)
                return valor if isinstance(valor, str) else ""
            except Exception:
                return ""

        if facebook:
            return await pedir(comentario_id, "from{name}"), await pedir(publicacion_id, "permalink_url")
        return await pedir(comentario_id, "username"), await pedir(publicacion_id, "permalink")

    async def obtener_publicacion(self, identificador: str, *, por_codigo: bool = False) -> PublicacionMeta | None:
        """Enriquecimiento de mejor esfuerzo, con presupuesto total para Graph."""
        if not por_codigo and not re.fullmatch(r"[0-9]+(?:_[0-9]+)?", identificador):
            return None
        # Hay un cliente y una caché por cuenta.
        clave = (por_codigo, identificador)
        guardada = self._cache_publicaciones.get(clave)
        if guardada and monotonic() < guardada[0]:
            return guardada[1]

        publicacion = None
        try:
            async with asyncio.timeout(2.5):
                if por_codigo:
                    # shortcut: solo la primera página para un permalink sin ID, hasta tener un índice local.
                    lista, _ = await self.listar_publicaciones(paginas=1)
                    publicacion = next((p for p in lista if
                                       codigo_de_publicacion(p.permalink, solo_enlace=True) == identificador), None)
                else:
                    texto, enlace = ("message", "permalink_url") if self.cuenta.channel == "messenger" else ("caption", "permalink")
                    respuesta = await self._http.get(
                        f"{self._base()}/{identificador}", params=self._params({"fields": f"{texto},{enlace}"}),
                        headers={"Authorization": f"Bearer {self.cuenta.access_token}"}, follow_redirects=False,
                    )
                    if respuesta.is_success:
                        datos = respuesta.json()
                        publicacion = PublicacionMeta(
                            identificador, str(datos.get(texto) or ""), str(datos.get(enlace) or ""), "", "",
                        )
        except (TimeoutError, httpx.HTTPError, ValueError, AttributeError):
            pass
        if len(self._cache_publicaciones) >= 256:
            self._cache_publicaciones.pop(next(iter(self._cache_publicaciones)))
        self._cache_publicaciones[clave] = (monotonic() + (300 if publicacion else 30), publicacion)
        return publicacion

    # Si Meta rechaza algún campo (400), se reintenta con menos: lo mínimo es el ID y el enlace.
    _CAMPOS_PUBLICACION = (
        ("id", "caption", "permalink", "timestamp", "media_type"),
        ("id", "caption", "permalink", "timestamp"),
        ("id", "permalink"),
    )

    async def listar_publicaciones(
        self, paginas: int = 3, por_pagina: int = 50
    ) -> tuple[list[PublicacionMeta], str]:
        """Las publicaciones más recientes de la cuenta. Devuelve (lista, código de error o vacío)."""
        return await self._listar(self._CAMPOS_PUBLICACION, "media", paginas, por_pagina)

    # Publicaciones de anuncios de la Página (incluidas las que no aparecen en el muro).
    _CAMPOS_ANUNCIO = (
        ("id", "message", "permalink_url", "created_time"),
        ("id", "permalink_url"),
    )

    async def listar_anuncios(
        self, paginas: int = 3, por_pagina: int = 50
    ) -> tuple[list[PublicacionMeta], str]:
        """Las publicaciones de anuncios de la Página (`ads_posts`; Meta exige pages_manage_ads y ads_management)."""
        return await self._listar(self._CAMPOS_ANUNCIO, "ads_posts", paginas, por_pagina)

    async def _listar(
        self, opciones: tuple[tuple[str, ...], ...], arista: str, paginas: int, por_pagina: int
    ) -> tuple[list[PublicacionMeta], str]:
        codigo = ""
        for campos in opciones:
            lista, codigo = await self._publicaciones(campos, paginas, por_pagina, arista)
            if lista is not None:
                return lista, ""
            if not codigo.startswith("http_400"):
                break
        return [], codigo

    async def _publicaciones(
        self, campos: tuple[str, ...], paginas: int, por_pagina: int, arista: str = "media"
    ) -> tuple[list[PublicacionMeta] | None, str]:
        url = f"{self._base()}/{self.cuenta.account_id}/{arista}"
        headers = {"Authorization": f"Bearer {self.cuenta.access_token}"}
        encontradas: list[PublicacionMeta] = []
        despues = ""
        for _ in range(paginas):
            params = {"fields": ",".join(campos), "limit": por_pagina}
            if despues:
                params["after"] = despues
            try:
                respuesta = await self._http.get(
                    url, params=self._params(params), headers=headers, follow_redirects=False,
                )
            except httpx.TimeoutException:
                return None, "timeout"
            except Exception:
                return None, "error_transporte"
            if not respuesta.is_success:
                codigo = f"http_{respuesta.status_code}"
                try:
                    interno = respuesta.json().get("error", {}).get("code")
                    if isinstance(interno, int) and not isinstance(interno, bool):
                        codigo += f":{interno}"
                except Exception:
                    pass
                return None, codigo
            try:
                datos = respuesta.json()
                for item in datos.get("data") or []:
                    if isinstance(item, dict) and str(item.get("id") or "").strip():
                        encontradas.append(PublicacionMeta(
                            id=str(item["id"]), titulo=str(item.get("caption") or item.get("message") or ""),
                            permalink=str(item.get("permalink") or item.get("permalink_url") or ""),
                            tipo=str(item.get("media_type") or ""),
                            fecha=str(item.get("timestamp") or item.get("created_time") or ""),
                        ))
                paginacion = datos.get("paging") or {}
                despues = str((paginacion.get("cursors") or {}).get("after") or "")
                if not despues or not paginacion.get("next"):
                    break
            except Exception:
                return None, "respuesta_invalida"
        return encontradas, ""

    def _params(self, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        params = dict(extra) if extra else {}
        # Solo graph.facebook.com (Messenger) valida appsecret_proof;
        # graph.instagram.com (Instagram Login) ignora el parámetro.
        if self.cuenta.channel == "messenger":
            proof = calcular_appsecret_proof(self.cuenta.access_token, self.cuenta.app_secret)
            if proof:
                params["appsecret_proof"] = proof
        return params

    def _base(self) -> str:
        host = "graph.instagram.com" if self.cuenta.channel == "instagram" else "graph.facebook.com"
        return f"https://{host}/{self.cuenta.api_version}"

    async def _post(self, url: str, body: dict[str, Any], campo_id: str) -> ResultadoEnvio:
        headers = {
            "Authorization": f"Bearer {self.cuenta.access_token}",
            "Content-Type": "application/json",
        }
        try:
            response = await self._http.post(
                url, params=self._params(), json=body, headers=headers, follow_redirects=False,
            )
        except httpx.TimeoutException:
            return ResultadoEnvio(estado="incierta", codigo="timeout")
        except httpx.RequestError:
            return ResultadoEnvio(estado="incierta", codigo="error_transporte")
        except Exception:
            return ResultadoEnvio(estado="incierta", codigo="error_transporte")

        if response.is_success:
            try:
                data = response.json()
                if isinstance(data, dict) and isinstance(data.get(campo_id), str) and data[campo_id].strip():
                    return ResultadoEnvio(
                        estado="enviada",
                        message_id=str(data[campo_id]),
                    )
            except Exception:
                pass
            return ResultadoEnvio(estado="incierta", codigo=f"2xx_sin_{campo_id}")

        if 400 <= response.status_code < 500:
            codigo = f"http_{response.status_code}"
            try:
                err_info = response.json().get("error", {})
                subcode = err_info.get("error_subcode") or err_info.get("code")
                if isinstance(subcode, int) and not isinstance(subcode, bool):
                    codigo = f"http_{response.status_code}:{subcode}"
            except Exception:
                pass
            return ResultadoEnvio(estado="rechazada", codigo=codigo)

        return ResultadoEnvio(estado="incierta", codigo=f"http_{response.status_code}")

    def _construir_body(self, user_id: str, mensaje: Mensaje) -> dict[str, Any]:
        """Convierte los mensajes presentados al formato Graph correspondiente."""
        msg_payload: dict[str, Any]

        if isinstance(mensaje, MensajeTexto):
            msg_payload = {"text": mensaje.texto}
        elif isinstance(mensaje, MensajeRespuestasRapidas):
            quick_replies = [
                {
                    "content_type": "text",
                    "title": o.titulo,
                    "payload": o.valor or o.titulo,
                }
                for o in mensaje.opciones
            ]
            msg_payload = {
                "text": mensaje.texto,
                "quick_replies": quick_replies,
            }
        elif isinstance(mensaje, MensajeBotones):
            buttons = []
            for o in mensaje.opciones:
                if getattr(o, "es_enlace", False) or getattr(o, "url", ""):
                    buttons.append({
                        "type": "web_url",
                        "url": o.url,
                        "title": o.titulo,
                    })
                else:
                    buttons.append({
                        "type": "postback",
                        "title": o.titulo,
                        "payload": o.valor or o.titulo,
                    })
            msg_payload = {
                "attachment": {
                    "type": "template",
                    "payload": {
                        "template_type": "button",
                        "text": mensaje.texto,
                        "buttons": buttons,
                    },
                }
            }
        elif isinstance(mensaje, MensajeLista):
            elements = []
            for el in mensaje.elementos:
                element_dict: dict[str, Any] = {
                    "title": el.titulo,
                    "buttons": [
                        {
                            "type": "postback",
                            "title": "Elegir",
                            "payload": el.valor or el.titulo,
                        }
                    ],
                }
                if getattr(el, "detalle", ""):
                    element_dict["subtitle"] = el.detalle
                elements.append(element_dict)
            msg_payload = {
                "attachment": {
                    "type": "template",
                    "payload": {
                        "template_type": "generic",
                        "elements": elements,
                    },
                }
            }
        else:
            msg_payload = {"text": getattr(mensaje, "texto", str(mensaje))}

        body: dict[str, Any] = {
            "recipient": {"id": user_id},
            "message": msg_payload,
        }

        if self.cuenta.channel == "messenger":
            body["messaging_type"] = "RESPONSE"

        return body
