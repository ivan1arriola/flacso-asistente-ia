"""Resuelve el `ad_id` de un chat abierto desde un anuncio a su nombre, conjunto y campaña."""

import logging
import time
from typing import Any

import httpx

from asistente.infrastructure.meta.client import calcular_appsecret_proof
from asistente.infrastructure.meta.models import AnuncioMeta, PublicacionMeta

log = logging.getLogger(__name__)

_TTL = 6 * 3600.0
_TTL_FALLO = 300.0
_MAX_CACHE = 500


class ResolutorAnuncios:
    """GET `/{ad_id}?fields=name,adset{name},campaign{name}` con un token con `ads_read` (solo lectura).

    Mejor esfuerzo: si falta el token o Graph falla, devuelve el anuncio solo con su id, sin lanzar.
    El resultado se cachea en memoria; un fallo se recuerda poco tiempo para reintentar pronto.
    """

    def __init__(self, access_token: str, api_version: str, app_secret: str = "",
                 http: httpx.AsyncClient | None = None, cuenta_publicitaria: str = "") -> None:
        self._token, self._version, self._secret = access_token, api_version, app_secret
        self.cuenta_publicitaria = cuenta_publicitaria
        self._propio = http is None
        self._http = http if http is not None else httpx.AsyncClient(follow_redirects=False, timeout=8.0)
        self._cache: dict[str, tuple[float, AnuncioMeta]] = {}

    async def close(self) -> None:
        if self._propio:
            await self._http.aclose()

    async def resolver(self, ad_id: str) -> AnuncioMeta:
        ahora = time.monotonic()
        vigente = self._cache.get(ad_id)
        if vigente is not None and vigente[0] > ahora:
            return vigente[1]
        anuncio = await self._pedir(ad_id)
        completo = bool(anuncio.anuncio)
        if len(self._cache) >= _MAX_CACHE:
            self._cache.clear()
        self._cache[ad_id] = (ahora + (_TTL if completo else _TTL_FALLO), anuncio)
        return anuncio

    async def _pedir(self, ad_id: str) -> AnuncioMeta:
        vacio = AnuncioMeta(ad_id)
        if not self._token or not self._version:
            return vacio
        params: dict[str, Any] = {"fields": "name,adset{name},campaign{name}"}
        if (proof := calcular_appsecret_proof(self._token, self._secret)):
            params["appsecret_proof"] = proof
        try:
            r = await self._http.get(
                f"https://graph.facebook.com/{self._version}/{ad_id}", params=params,
                headers={"Authorization": f"Bearer {self._token}"},
            )
            datos = r.json() if r.is_success else {}
        except (httpx.HTTPError, ValueError):
            log.warning("No se pudo leer el anuncio desde Graph")
            return vacio
        if not isinstance(datos, dict) or not datos:
            log.warning("Graph no devolvió el anuncio (¿falta ads_read?)")
            return vacio

        def nombre(clave: str) -> str:
            valor = datos.get(clave)
            valor = valor.get("name") if isinstance(valor, dict) else valor
            return valor.strip()[:200] if isinstance(valor, str) else ""

        return AnuncioMeta(ad_id, nombre("name"), nombre("adset"), nombre("campaign"))

    async def listar_publicaciones(self, paginas: int = 3, por_pagina: int = 50) -> tuple[list[PublicacionMeta], str]:
        """Las publicaciones que usan los anuncios activos de la cuenta publicitaria, sin repetir.

        GET `/{act_id}/ads` con el `effective_object_story_id` de cada creatividad (solo lectura, ads_read). La fecha es la
        de creación del anuncio; el enlace y el texto completo se piden después con el token de la Página.
        """
        url = f"https://graph.facebook.com/{self._version}/{self.cuenta_publicitaria}/ads"
        params: dict[str, Any] = {
            "fields": "created_time,creative{effective_object_story_id,body}",
            "effective_status": '["ACTIVE"]', "limit": por_pagina,
        }
        if (proof := calcular_appsecret_proof(self._token, self._secret)):
            params["appsecret_proof"] = proof
        encontradas: dict[str, PublicacionMeta] = {}
        for _ in range(paginas):
            try:
                r = await self._http.get(url, params=params, headers={"Authorization": f"Bearer {self._token}"})
            except httpx.TimeoutException:
                return [], "timeout"
            except httpx.HTTPError:
                return [], "error_transporte"
            if not r.is_success:
                codigo = f"http_{r.status_code}"
                try:
                    interno = r.json().get("error", {}).get("code")
                    if isinstance(interno, int) and not isinstance(interno, bool):
                        codigo += f":{interno}"
                except Exception:
                    pass
                return [], codigo
            try:
                datos = r.json()
                for anuncio in datos.get("data") or []:
                    creatividad = anuncio.get("creative") or {}
                    post = str(creatividad.get("effective_object_story_id") or "").strip()
                    if post and post not in encontradas:
                        encontradas[post] = PublicacionMeta(post, str(creatividad.get("body") or ""), "", "",
                                                            str(anuncio.get("created_time") or ""))
                paginacion = datos.get("paging") or {}
                despues = str((paginacion.get("cursors") or {}).get("after") or "")
            except (ValueError, AttributeError, TypeError):
                return [], "respuesta_invalida"
            if not despues or not paginacion.get("next"):
                break
            params["after"] = despues
        return list(encontradas.values()), ""
