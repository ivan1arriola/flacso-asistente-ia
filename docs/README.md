# Documentación del asistente

Para quien mantiene o extiende el asistente de FLACSO Uruguay. Las instrucciones para agentes
de código están en [`AGENTS.md`](../AGENTS.md); la puesta en marcha rápida, en el
[`README`](../README.md) de la raíz.

| Documento | Para qué sirve |
|---|---|
| [Arquitectura](arquitectura.md) | Capas, recorrido de un mensaje, sesión, concurrencia y qué pasa cuando algo falla. |
| [Conversación](conversacion.md) | El catálogo de respuestas, la búsqueda por tipo y fecha, el proceso de pedir más información y la carta con UTM. |
| [Canales y presentación](canales-y-presentacion.md) | Listas y botones: la respuesta neutral, la estrategia por canal y cómo sumar un canal. |
| [Operación](operacion.md) | Configuración (y cómo cambiar la de Gemini con `asistente-config`), modo prueba, conexión con el plugin de WordPress, cuotas de Gemini, pruebas y problemas frecuentes. |
| [Mensajes privados Meta](meta-mensajes-privados.md) | Adaptadores directos, núcleo neutral, configuración, bandejas persistentes, recuperación y pruebas pendientes con cuentas reales. |
| [Plan maestro](plan-maestro.md) | Plan de evolución por fases, su verificación del 09/12/2026 contra código, GitHub y conversaciones, y el estado de cada paquete. |
| [Control actual de pendientes](analisis/2026-11-01-control-pendientes/README.md) | Revisión posterior a F01–F11: 241 tests, límite por persona, retención, abreviaciones, cierre y una instancia. Meta aplazado. |
| [Análisis del historial de Instagram](analisis/2026-10-31-instagram/README.md) | Estudio previo (31/10/2026) que motivó los casos de uso. Es una fotografía: puede estar desactualizado respecto del código. |

## Qué es y qué no es

Es un asistente de **consulta institucional** por mensajes directos: orienta sobre posgrados y
seminarios, eventos, convenios y preguntas frecuentes con datos del sitio, y recibe pedidos de
más información (fechas, precios, etc.) que se envía **por correo**. La IA solo elige qué respuesta de un catálogo corresponde y
completa sus parámetros; **el texto lo arma el código**.

- No informa precios en el chat, no promete descuentos ni becas, y no dice que reenvió o avisó
  nada al equipo.
- La única escritura que hace es registrar la consulta de «Más información» en WordPress, y solo
  después de que la persona confirma.

## Estado

Funciona por consola y tiene preparada la capa de DMs Meta, desactivada por defecto; ver
`meta-mensajes-privados.md`. Sigue pendiente probar cuentas reales y
agrupar mensajes seguidos. El detalle de lo pendiente está en la última sección de
[Operación](operacion.md#pendientes).
