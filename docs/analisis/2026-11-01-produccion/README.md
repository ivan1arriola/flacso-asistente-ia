# Auditoría de riesgos de producción — 01/11/2026

- [Informe y prioridades](riesgos-produccion-flacso-asistente-ia-2026-11-01.md).
- [Reproducciones y comprobaciones públicas](evidencia-riesgos-produccion-2026-11-01.json).
- [Señales del historial de Instagram](senales-instagram-produccion-2026-11-01.json).
- [Snapshot del código evaluado](snapshot-auditoria-2026-11-01.json).

Se revisó el working tree, incluidos cambios sin commit. Las pruebas de flujo usan datos ficticios y selección de IA controlada; las lecturas públicas fueron GET sin autenticación. No se hicieron envíos, registros ni llamadas a Gemini. Los mensajes del ZIP no se compartieron con proveedores. Los hallazgos no certifican el estado del código posterior a este snapshot.

> **Estado posterior:** el usuario informó corregidos F01–F09 y F11; F10 queda condicionado a una instancia. La suite actual pasa 241 tests. Ver el [control posterior de pendientes](../2026-11-01-control-pendientes/README.md). Este informe conserva la evidencia anterior a esas correcciones.
