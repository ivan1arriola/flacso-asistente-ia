# Resultado de ejecución — Pendientes del asistente actual (`2026-11-01`)

- **Base inicial:** commit `ce28114013fffcce069619e313fabd47994a4f22` (`241 passed`).
- **Resultado actual:** `267 passed` (`26` pruebas nuevas de regresión en `tests/test_siglas.py`, `tests/test_cierre_recursos.py` y `tests/test_limites_y_retencion.py`).
- **Alcance respetado:** `F01–F09` y `F11` se mantuvieron cerrados; `F10` (`P04`) sigue restringido explícitamente a un solo proceso (`--workers 1`); la adaptación a Meta no se tocó; los cambios documentales de Codex se preservaron íntegros; no se ejecutó borrado sobre datos reales (`RETENTION_PURGE_ENABLED=false` por defecto) ni se hicieron commits, pushes o escrituras externas.

---

## 1. Archivos creados y modificados

### Código de dominio, aplicación, infraestructura e interfaz
- `src/asistente/domain/programas.py`: se agregaron `abreviacion: str = ""` y `alias: tuple[str, ...] = ()` a `ResumenPrograma`.
- `src/asistente/domain/busqueda.py`: se agregaron `siglas_derivadas(nombre)` (acrónimos explícitos con y sin `y`, longitud mínima de 3 letras, sin eliminar palabras sustantivas como `especialización` ni fusionar `Diploma` con `Diplomado`) y `coincide_alias(consulta, alias, nombre, tipo)`.
- `src/asistente/domain/consulta_informacion.py`: se agregaron `registro_incierto: bool = False` y `confirmacion_expirada: bool = False` a `ProcesoInformacion`.
- `src/asistente/domain/conversacion.py`: se agregó `pedido_expirado: bool = False` a `EstadoConversacion`.
- `src/asistente/application/use_cases/programas.py`: `BuscarProgramas.ejecutar` resuelve con orden estricto de prioridad: (1) título completo y en orden (`contiene_titulo`), (2) `abreviacion` oficial de WordPress, (3) `alias` verificado, (4) todas las palabras significativas en `nombre` + `tipo` (`puntaje == 1.0`), y (5) `siglas_derivadas` explícitas. Devuelve todas las coincidencias del escalón ganador para que `ResolverPrograma` pida aclaración (`varios_tipos` o `varios`) si hay ambigüedad.
- `src/asistente/application/respuestas/parametros.py` y `src/asistente/application/respuestas/programas.py`: actualización de las descripciones de parámetros para contemplar siglas/abreviaciones.
- `src/asistente/application/retencion.py` (**nuevo**): `PoliticaRetencion`, `aplicar_expiracion`, `tiene_registro_incierto_vigente`, `ResultadoPurga`, `PurgarSesionesVencidas` y `TareaPurgaPeriodica`, con reloj inyectable (`Callable[[], datetime]`).
- `src/asistente/application/guardrails.py`: `LimitadorFrecuencia` (con reloj inyectable `Callable[[], float]`), `RATE_LIMIT_REPLY` y ampliación de `Limits` con propuestas configurables de ventana por conversación, margen para pedido activo, tope global de llamadas al modelo y tope de cola por conversación.
- `src/asistente/application/locks.py`: `KeyedLock.en_espera(key)` para medir la cola de espera por conversación sin bloquear el loop.
- `src/asistente/application/proceso_informacion.py`: bloqueo de envío si `confirmacion_expirada=True` (vuelve a mostrar el resumen actualizado y limpia la marca), cancelación determinista sin consumir llamadas al modelo (`es_cancelacion_determinista`), y marca `registro_incierto=True` cuando el registro remoto devuelve `no_disponible`.
- `src/asistente/application/agent.py`: integración de `LimitadorFrecuencia` (ventana por sesión, margen para pedido activo, paso libre para cancelación determinista y tope global antes de llamar al modelo), control de cola en `KeyedLock` y aviso determinista `TEXTO_PEDIDO_EXPIRADO` cuando un pedido incompleto venció por inactividad.
- `src/asistente/application/respuestas/vistas.py`: agregado de `TEXTO_PEDIDO_EXPIRADO`.
- `src/asistente/application/llm_respaldo.py`: agregado de `async def close(self) -> None` en `LLMConRespaldo` para cerrar tanto el cliente principal como el de respaldo sin exponer secretos en logs si falla el cierre.
- `src/asistente/infrastructure/wordpress/programas.py`: `WordPressProgramasRepository.listar` lee `abreviacion` y `alias` del catálogo y enriquece las ofertas publicadas en `/wp-json/flacso/v1/chatbot/catalogo` con el campo oficial `abreviacion` expuesto en `/wp-json/flacso/v1/ofertas?per_page=200` (tolerando `FuenteNoDisponible` en la fuente complementaria).
- `src/asistente/infrastructure/wordpress/api.py`: agregado de `async def close(self) -> None` en `WordPressApi`.
- `src/asistente/infrastructure/wordpress/consultas.py`: agregado de `async def close(self) -> None` en `WordPressRegistroConsultas` y `SimuladorRegistroConsultas`.
- `src/asistente/infrastructure/storage/serialization.py`: serialización y lectura retrocompatible de `registro_incierto`, `confirmacion_expirada` y `pedido_expirado`.
- `src/asistente/infrastructure/storage/memory.py` y `src/asistente/infrastructure/storage/sql.py`: aplicación de `aplicar_expiracion` en `load()` y preservación de sesiones con `registro_incierto` vigente en `purge_older_than(...)`.
- `src/asistente/config.py`: variables configurables `RATE_LIMIT_*`, `MAX_PENDING_PER_CONVERSATION` y `RETENTION_*` (con `retention_purge_enabled: bool = False` por defecto).
- `src/asistente/container.py`: cierre coordinado e idempotente en `Aplicacion.close()` y soporte de `async with Aplicacion` (`tarea_purga`, `llm`, `api`, `registro`, `store`), cableando `Limits`, `LimitadorFrecuencia` y `PoliticaRetencion` en `build_application`.
- `src/asistente/interfaces/cli.py`: ejecución unificada dentro de `asyncio.run(...)` con `try ... finally` que invoca `_cerrar_aplicacion(app)` en salida normal, `KeyboardInterrupt`/`EOFError` o excepción no controlada antes de cerrar el event loop.

### Pruebas
- `tests/helpers.py`: soporte de `abreviacion` y `alias` en `resumen()`, `close()` en `ScriptLLM` y `RegistroFalso`, y parámetros de límites/frecuencia en `armar()`.
- `tests/test_siglas.py` (**nuevo**, 9 tests): resolución de `MEDUTIC`, `medutic` y `MEIT` hacia la oferta `24160`, prioridad de `abreviacion` oficial sobre sigla derivada, alias verificados, preservación de `Diploma != Diplomado` ante ambigüedad (`DES`/`DECVBG`), ambigüedad dentro del mismo tipo (`MES`), no invención de siglas históricas ausentes (`DAVIA` cuando no figura en el catálogo) y enriquecimiento desde `/wp-json/flacso/v1/ofertas`.
- `tests/test_cierre_recursos.py` (**nuevo**, 6 tests): idempotencia y orden de `Aplicacion.close()`, cierre en `cli.main` ante salida normal (`salir`), interrupción (`EOFError`) y excepción inesperada, compatibilidad con dobles de prueba simples (`SimpleNamespace`) y ausencia de secretos/datos personales en logs si un recurso falla al cerrar.
- `tests/test_limites_y_retencion.py` (**nuevo**, 8 tests): bloqueo de ráfagas por sesión con reloj simulado, margen adicional para confirmar/corregir con pedido activo, cancelación determinista bajo límite de frecuencia, tope global de llamadas al modelo, expiración de sesión a los 180 días en memoria y SQLite, expiración de confirmación entre 2 h y 24 h (re-muestra resumen antes de enviar), expiración de pedido pendiente a las >24 h con aviso `TEXTO_PEDIDO_EXPIRADO`, y preservación/conciliación de `registro_incierto=True` (`id_proceso` / `eventId`) frente a `PurgarSesionesVencidas`.

### Documentación
- `.env.example`, `AGENTS.md`, `docs/arquitectura.md`, `docs/conversacion.md`, `docs/operacion.md`: actualizados con el comportamiento de siglas, cierre de recursos, propuestas configurables de límites y retención (con purga desactivada por defecto) y restricción explícita a un solo proceso.
- `docs/analisis/2026-11-01-control-pendientes/README.md` y `docs/analisis/2026-11-01-control-pendientes/resultado-antigravity.md`: registro de este resultado preservando los documentos de Codex.

---

## 2. Comportamiento por pendiente

### P03 — Búsqueda por abreviaciones oficiales, alias verificados y siglas derivadas
- **Evidencia previa:** `/wp-json/flacso/v1/chatbot/catalogo` expone `id, title, kind, type, url` pero no incluye `abreviacion`, mientras `/wp-json/flacso/v1/ofertas` sí expone `abreviacion` (por ejemplo, oferta `24160` → `"MEDUTIC"`).
- **Solución implementada:**
  1. `WordPressProgramasRepository.listar()` cruza las ofertas publicadas del catálogo con `/wp-json/flacso/v1/ofertas?per_page=200` (ambas cacheadas por `WordPressApi`) para poblar `ResumenPrograma.abreviacion` únicamente en ofertas presentes y publicadas en el catálogo.
  2. `BuscarProgramas.ejecutar()` evalúa cinco escalones de prioridad sin mezclar resultados de menor prioridad cuando hay coincidencias en un escalón superior:
     - Escalón 1: Título completo y en orden (`contiene_titulo`).
     - Escalón 2: `abreviacion` oficial exacta (insensible a mayúsculas/acentos).
     - Escalón 3: `alias` verificado (`coincide_alias`).
     - Escalón 4: Todas las palabras significativas en `nombre` + `tipo` (`puntaje == 1.0`).
     - Escalón 5: `siglas_derivadas` explícitas (iniciales de palabras sustantivas del título, con y sin conjunción `y`, largo mínimo 3, sin descartar palabras sustantivas como `especialización`).
  3. `Diploma` y `Diplomado` permanecen estrictamente separados. Si una sigla o alias coincide con más de un programa en el mismo escalón, `ResolverPrograma` devuelve `varios_tipos` o `varios` y pide aclaración antes de abrir ficha o iniciar `pedir_informacion`.

### P05 — Cierre coordinado de recursos de aplicación y CLI
- `WordPressApi.close()`, `WordPressRegistroConsultas.close()`, `SimuladorRegistroConsultas.close()`, `LLMConRespaldo.close()` (que cierra `principal` y `respaldo`), `GeminiClient.close()` y `SessionStore.close()` son invocados de forma coordinada e idempotente por `Aplicacion.close()`.
- Si un componente falla al cerrar, se registra únicamente el nombre del recurso y el tipo de excepción (`type(exc).__name__`), sin imprimir tokens, claves ni datos personales, y el resto de los recursos se cierra igual.
- `cli.main()` ejecuta el ciclo de lectura y el `await _cerrar_aplicacion(app)` dentro del mismo `asyncio.run(...)` mediante `try ... finally`, garantizando que los transportes HTTP y motores async se cierren antes de que termine el event loop tanto en salida normal (`salir`) como ante `KeyboardInterrupt`, `EOFError` o error inesperado.

### P01 — Política configurable de límite por persona y por proceso
- `LimitadorFrecuencia` (`src/asistente/application/guardrails.py`) controla:
  1. **Ventana por conversación** (`max_mensajes_por_ventana` en `ventana_segundos`, con reloj inyectable).
  2. **Margen adicional con pedido activo** (`margen_pedido_activo`): cuando la conversación tiene un `ProcesoInformacion` en curso, permite mensajes adicionales en la ventana para no bloquear a quien envía sus datos en varios mensajes cortos, corrige un campo o confirma el resumen.
  3. **Cancelación determinista siempre permitida:** decir «cancelar» o «no enviar» con un pedido activo cancela el pedido de forma determinista sin consumir llamadas a la IA, incluso si la persona ya había alcanzado el tope de la ventana.
  4. **Tope de cola por conversación** (`max_en_espera_por_conversacion` en `KeyedLock.en_espera`) y **tope global de llamadas al modelo** (`max_llamadas_ia_globales` en `ventana_global_ia_segundos`), respondiendo `RATE_LIMIT_REPLY` sin llamar al proveedor cuando se supera el umbral.

### P02 — Política configurable de retención, expiración y conciliación
- `PoliticaRetencion` y `aplicar_expiracion` (`src/asistente/application/retencion.py`) aplican cuatro reglas coordinadas con reloj inyectable:
  1. **Expiración de confirmación (`ttl_confirmacion`, propuesto 2 h):** si un pedido quedó en etapa `CONFIRMANDO` y transcurre más de `ttl_confirmacion` (pero menos de `ttl_pedido_pendiente`), se marca `confirmacion_expirada=True`. Si la persona luego escribe «sí», `ProcesoInformacionFlow` no envía a ciegas: vuelve a mostrar el resumen actualizado y pide confirmación fresca.
  2. **Expiración de pedido incompleto (`ttl_pedido_pendiente`, propuesto 24 h):** si un pedido sin `registro_incierto` lleva más de `ttl_pedido_pendiente` sin actividad, se limpia `proceso_info` y se marca `pedido_expirado=True` para que en el próximo turno el asistente avise (`TEXTO_PEDIDO_EXPIRADO`) antes de continuar.
  3. **Preservación de pedidos con resultado remoto incierto (`ttl_registro_incierto`, propuesto 30 días):** cuando `RegistrarConsultaInformacion` devuelve `no_disponible` (timeout o 5xx de WordPress), `ProcesoInformacionFlow` marca `registro_incierto=True`. Durante `ttl_registro_incierto`:
     - El pedido no se borra a las 24 h ni se purga de la base de datos.
     - Se conserva intacto su `id_proceso` (y por lo tanto su `eventId = metabot-<sha256>`), de modo que si la persona vuelve a confirmar horas o días después, el puente de WordPress concilia por `eventId` y responde `duplicada` o `registrada` sin duplicar la consulta ni enviar doble correo.
     - Si pasaron más de `ttl_confirmacion` horas, se exige re-verificación del resumen antes de reintentar el envío con el mismo `id_proceso`.
  4. **Expiración de sesión (`ttl_sesion`, propuesto 180 días) y purga desactivada por defecto:** al cargar una sesión vencida sin `registro_incierto` vigente, se reinician su historial, opciones y estado. `PurgarSesionesVencidas` y `TareaPurgaPeriodica` están listos y probados, pero `RETENTION_PURGE_ENABLED=false` viene **desactivado por defecto** para no borrar datos reales sin aprobación previa.

### P04 — Restricción explícita a un solo proceso (`F10`)
- Se mantuvo y documentó explícitamente en `AGENTS.md`, `docs/arquitectura.md` y `docs/operacion.md` que `KeyedLock` y `LimitadorFrecuencia` son estructuras en memoria del proceso y que el servicio debe ejecutarse con **un solo proceso / `--workers 1`**. El bloqueo distribuido en PostgreSQL queda como pendiente explícito para cuando se requiera escalar a múltiples instancias.

---

## 3. Pruebas ejecutadas, revisión estática y verificaciones de red

| Tipo de verificación | Comando / Método | Resultado exacto |
|---|---|---|
| **Suite completa de pruebas unitarias e integración local (sin red)** | `.venv\Scripts\pytest.exe -q` | `267 passed in 7.38s` (base `241` + `26` pruebas nuevas en `test_siglas.py`, `test_cierre_recursos.py` y `test_limites_y_retencion.py`). |
| **Verificación de lectura pública contra WordPress (`https://flacso.edu.uy`)** | `WordPressProgramasRepository(WordPressApi("https://flacso.edu.uy"))` + `ResolverPrograma(BuscarProgramas(...))` + `await api.close()` | `Maestría en Educación, Innovación y Tecnologías` → `unico`, `id=24160`, `abreviacion="MEDUTIC"`; `MEDUTIC` → `unico`, `id=24160`; `medutic` → `unico`, `id=24160`; `MEIT` → `unico`, `id=24160`. Cierre limpio de `WordPressApi.close()`. |
| **Revisión estática de arquitectura hexagonal** | Búsqueda de imports de SDKs externos (`google.genai`, `httpx`, `sqlalchemy`) en `src/asistente/domain/` y `src/asistente/application/` | `0` imports de proveedores en `domain/` y `application/`. |

---

## 4. Decisiones propuestas para revisión del usuario

Los siguientes parámetros quedaron configurados como **propuestas técnicas editables** en `.env.example` y `src/asistente/config.py`, pendientes de tu confirmación antes de activar políticas de purga en producción:

1. **Límite por conversación (`RATE_LIMIT_MAX_MESSAGES=8`, `RATE_LIMIT_WINDOW_SECONDS=60`, `RATE_LIMIT_ACTIVE_ORDER_BONUS=4`):**
   - Admite hasta 8 mensajes por minuto en navegación normal (contemplando usuarios que dividen su consulta en 2–4 mensajes cortos) y suma 4 mensajes adicionales en la ventana cuando hay un pedido de información activo (total 12/min) para no bloquear el envío fragmentado de datos ni correcciones, además de permitir siempre cancelar sin gastar IA.
2. **Tope de cola y tope global de IA (`MAX_PENDING_PER_CONVERSATION=4`, `RATE_LIMIT_MAX_GLOBAL_LLM=120` en `60 s`):**
   - Evita acumular colas largas en `KeyedLock` ante ráfagas sobre una misma conversación y protege la cuota global del modelo en un proceso.
3. **Plazos de expiración lógica y conciliación (`RETENTION_CONFIRMATION_TTL_HOURS=2`, `RETENTION_PENDING_ORDER_TTL_HOURS=24`, `RETENTION_UNCERTAIN_REGISTRATION_TTL_DAYS=30`, `RETENTION_SESSION_TTL_DAYS=180`):**
   - Re-verifica el resumen en `CONFIRMANDO` tras 2 h de inactividad; limpia borradores abandonados tras 24 h con aviso explícito; conserva durante 30 días la identidad (`id_proceso` / `eventId`) de pedidos cuyo registro dio timeout/5xx (`registro_incierto=True`); y reinicia sesiones inactivas tras 180 días.
4. **Purga física en base de datos (`RETENTION_PURGE_ENABLED=false` por defecto):**
   - Se mantiene apagada hasta que confirmes los plazos definitivos de retención.

---

## 5. Pendientes y bloqueos

- **Bloqueos de ejecución o permisos:** ninguno. Todas las pruebas locales y la verificación de lectura pública corrieron sin inconvenientes.
- **Pendientes fuera de alcance de esta delegación:**
  1. **Aprobación de los umbrales propuestos** de `RATE_LIMIT_*` y `RETENTION_*`, y activación opcional de `RETENTION_PURGE_ENABLED=true` cuando se defina la política institucional de retención.
  2. **Exponer `abreviacion` directamente en `/wp-json/flacso/v1/chatbot/catalogo`** dentro del plugin `flacso-uruguay-plugin` para evitar la lectura complementaria a `/wp-json/flacso/v1/ofertas` (hoy resuelta y cacheada en `WordPressProgramasRepository`).
  3. **Escalado multi-proceso (`P04` / `F10`):** implementar bloqueo transaccional en PostgreSQL (`SELECT … FOR UPDATE` o advisory locks) y límite de frecuencia compartido si en el futuro se despliega más de un worker/instancia.
  4. **Adaptador de Meta (`interfaces/`):** pospuesto por indicación expresa del usuario.

