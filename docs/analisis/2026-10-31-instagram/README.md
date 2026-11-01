# Análisis del historial de Instagram y casos de uso

Documentación para **flacso-asistente-ia**, preparada el 31/10/2026 a partir del historial exportado de Instagram y de una revisión del código disponible durante el análisis.

## Por dónde empezar

1. [Casos de uso](casos-de-uso-flacso-asistente-ia.md): 13 casos, 46 criterios de aceptación y 6 requisitos transversales.
2. [Diagnóstico del asistente](diagnostico-flacso-asistente-ia.md): capacidades, brechas y prioridades propuestas.

3. [CU-13: seguimiento desde comentarios](cu-13-seguimiento-comentarios.md): requisito nuevo del usuario y propuesta de funcionamiento; implementación pendiente.

## Evidencia y formatos reutilizables

- [Casos de uso en JSON](casos-de-uso-flacso-asistente-ia.json).
- [Registro de evidencias](evidencias-casos-de-uso.json): mensajes seleccionados con localizadores sin nombres de participantes, métricas y referencias al código.
- [Métricas verificadas del ZIP](metricas-verificadas.json).
- [Comprobaciones locales del diagnóstico](comprobaciones-asistente.json): datos ficticios y transportes/modelo controlados.
- [Casos iniciales de evaluación](casos-evaluacion-asistente.json): 22 escenarios propuestos; no equivalen a pruebas aprobadas del proveedor.

## Alcance y vigencia

Los documentos son una fotografía de la revisión, no una certificación del estado actual del código. Las referencias a hashes y pruebas corresponden al momento del diagnóstico; los cambios posteriores pueden resolver o modificar los hallazgos. Las prioridades y comportamientos futuros son propuestas, no funcionalidades implementadas.

El ZIP original no se incorpora al repositorio. Los mensajes históricos no acreditan precios, beneficios o condiciones académicas actuales. Los artefactos de Claude no pudieron consultarse por requerir inicio de sesión.

Los archivos se copiaron desde los entregables del chat y se verificaron por SHA-256. Se conservaron las copias originales del chat.