# Verificación contra la documentación de Meta (02/11/2026)

Fuentes consultadas el 02/11/2026 en developers.facebook.com: Private Replies de Instagram Platform, webhooks
(ejemplos y matriz de campos) y moderación de comentarios. Lo que la documentación no dice figura como **sin verificar**.

## Confirmado

| Tema | Qué dice Meta | Efecto en el código |
|---|---|---|
| Plazo | La respuesta privada se envía dentro de los **7 días** del comentario. En una transmisión en vivo, solo mientras dura. | Ventana por defecto 144 h (`META_COMENTARIOS_VENTANA_HORAS`); antes era 24 h. |
| Cantidad | **Un mensaje por comentarista.** Los siguientes solo si la persona responde, dentro de las 24 h de esa respuesta. | Se manda un único texto; la continuación la atiende el flujo de mensajes privados. |
| Contenido | Solo se documenta `message.text`; no menciona plantillas ni botones. La respuesta incluye un enlace a la publicación. | Es texto plano, con las opciones escritas debajo. Sin cambios. |
| Envío | `POST https://<host>/<versión>/<cuenta>/messages`, cuerpo `recipient.comment_id` + `message.text`, `Authorization: Bearer`. Responde `recipient_id` y `message_id`. Host `graph.instagram.com` con Instagram Login. | Coincide con `MetaClient.responder_privado`. |
| Respuesta pública | `POST /<comment_id>/replies`, parámetro `message`, responde `{"id": ...}`. | Coincide con `MetaClient.responder_publico`. |
| Permisos (Instagram Login) | Envío privado: `instagram_business_basic` + `instagram_business_manage_comments`. Webhook `comments` (y `live_comments`) suscripto. Acceso avanzado si la app atiende cuentas ajenas. | Documentar al activar; sin código. |
| Payload | **Con Instagram Login, `field` y `value` van directo en la entrada** y el ID del comentario es `value.id`. Con Unified Login van en `changes[]` y es `value.comment_id`. `parent_id` aparece en los comentarios hechos sobre otro comentario. | **Corregido:** `normalizar_comentarios` acepta las dos formas y ambos nombres de ID. |

## Sin verificar

- **Que `from.id` del comentario sea el mismo ID que llega como `sender.id` en el mensaje privado posterior.** Meta
  lo llama «Instagram-scoped ID» en ambos lados, pero no afirma que coincidan. Si no coinciden, la conversación
  pierde el contexto de la ficha enviada. Probar con una cuenta de prueba.
- **Límites de tasa** de ambos endpoints: la documentación consultada no los indica.
- **Reglas propias de anuncios** (publicaciones promocionadas): se las lista como elegibles, sin detalle.
- El ensayo con una cuenta real: nada de esto se ejecutó contra Meta.
