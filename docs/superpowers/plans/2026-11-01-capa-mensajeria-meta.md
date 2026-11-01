# Plan de implementación de mensajes privados Meta

**Objetivo:** integrar directamente Instagram/Messenger manteniendo neutral el núcleo.
**Diseño aprobado:** ../specs/2026-11-01-capa-mensajeria-meta.md.
**Tecnología:** Python, FastAPI, httpx, SQLAlchemy, PostgreSQL/SQLite.

## Restricciones

- No comentarios públicos ni WhatsApp; no despliegue ni DMs reales.
- Una instancia/un consumidor. Guardar eventos antes del HTTP 200.
- Sin secretos ni payloads privados en logs. Pruebas con eventos ficticios y HTTP simulado.
- Núcleo sin tipos/nombres de canal, firmas, tokens, formatos Graph o presentación por plataforma.
- Preservar claves de sesiones y eventId de pedidos existentes durante el desacople.

## Tareas

- [x] Neutralizar entrada/contexto/registro, trasladar presentadores y atribución a adaptadores. Probar consola y estabilidad de identidad.
- [x] Implementar seguridad, normalización y serialización Graph en infraestructura Meta; probar texto, opciones, ecos, cuentas, firma y errores.
- [x] Agregar puerto de mensajería y coordinación neutral de trabajos. Persistencia inbox/outbox y recuperación conservadora ante interrupciones.
- [x] Crear interfaz HTTP, arranque/cierre y configuración explícita. Webhook persiste antes del 200; consumidor separado del request.
- [x] Probar integración local, duplicados, envíos parciales/inciertos, ventana y reinicio. Revisar con otro LLM por CLI.
- [x] Documentar ejecución y configuración de cuentas, límites y pruebas pendientes con Meta real.

## Revisión prioritaria

- El mismo ID de persona en cuentas distintas no comparte conversación.
- Un evento repetido no produce otro registro o envío confirmado.
- Timeout o caída durante una acción externa queda incierto, sin reenvío ciego.
- Postback no autoriza acciones fuera del flujo de confirmación ya existente.
- El núcleo funciona con un adaptador ficticio que no identifica ninguna plataforma.

No hacer commits automáticos: conservar el árbol de trabajo existente del usuario.
