"""Funciones de seguridad criptográfica para webhooks de Meta."""

import hashlib
import hmac
import re


def verificar_firma(body: bytes, signature: str | None, secret: str) -> bool:
    """Verifica la firma HMAC-SHA256 (X-Hub-Signature-256) del webhook.

    Calcula HMAC-SHA256 sobre los bytes originales del cuerpo utilizando el
    app_secret y compara en tiempo constante con la firma recibida.
    Exige el prefijo 'sha256=' y no acepta secretos vacíos.
    """
    if not isinstance(body, (bytes, bytearray)):
        return False
    if not secret or not secret.strip():
        return False
    if not signature or not isinstance(signature, str):
        return False
    if not signature.startswith("sha256="):
        return False

    hash_recibido = signature[7:]
    if not re.fullmatch(r'[0-9a-f]{64}', hash_recibido):
        return False

    esperado = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, hash_recibido)


def verificar_challenge(mode: str, token: str, challenge: str, expected: str) -> str | None:
    """Valida el desafío GET de verificación del webhook de Meta (hub.challenge).

    Exige que mode sea 'subscribe', que el token coincida con el verify_token
    esperado mediante comparación segura en tiempo constante, y que el valor esperado
    no sea vacío. Devuelve challenge si es válido, o None en caso contrario.
    """
    if not expected or not expected.strip():
        return None
    if not mode or not token or not challenge:
        return None
    if mode != "subscribe":
        return None

    if hmac.compare_digest(token.encode('utf-8'), expected.encode('utf-8')):
        return challenge
    return None
