# Tarea: Optimización y Actualización de la Integración con Gemini

> **Nota:** Este archivo es una especificación de tarea transitoria. Una vez implementados, probados y commiteados los cambios, debe ser eliminado de la raíz del repositorio.

---

## 1. Contexto y Motivación

El asistente utiliza la API de Google Gemini (`google-genai` SDK v2.x) mediante un adaptador hexagonal en `src/asistente/infrastructure/gemini/client.py`.
Actualmente se presentan oportunidades de mejora en rendimiento, robustez y observabilidad:

1. **Latencia elevada por "Thinking" por defecto:** Gemini 3.x activa razonamiento dinámico (*thinking*) en nivel `MEDIUM` o `HIGH` por defecto. Al encadenar varias llamadas por turno (clasificación + herramientas + respuesta), cada llamada genera cientos de tokens de razonamiento, elevando la latencia a 8–15 segundos. Reducir el nivel de pensamiento a `low` (o `minimal`) reduce el tiempo por llamada a ~1.5s.
2. **Limpieza preventiva de `temperature`:** Aunque en pruebas en vivo con `gemini-3.6-flash` enviar `temperature=0.3` no arrojó error (la API lo tolera/ignora actualmente), la documentación oficial de Google lo declara formalmente deprecado para la familia 3.x en favor de directivas en `system_instruction`. Se retira por consistencia y prolijidad hacia adelante.
3. **Resiliencia ante picos de carga:** `HttpRetryOptions` solo reintenta en `[429, 503]`. Errores transitorios `500` (Internal Server Error), `502` (Bad Gateway) y `504` (Gateway Timeout) de Google deben reintentarse automáticamente para evitar caídas innecesarias al fallback.
4. **Preservar `call_id` en respuestas de herramientas:** En `_to_content`, `types.Part.from_function_response` no propaga el `id` original de la llamada. Instanciar explícitamente `types.FunctionResponse(name=..., response=..., id=...)` garantiza el apareamiento correcto con el modelo.
5. **Observabilidad ante respuestas vacías:** Si un candidato viene vacío o sin texto (por ejemplo, bloqueado por seguridad o límite de tokens), `_to_reply` debe registrar en el log el motivo (`finish_reason`) antes de retornar `LLMReply()`.
6. **Cierre limpio de recursos:** `genai.Client.aio` mantiene una sesión HTTP asíncrona. Exponer `async def close(self) -> None` en `GeminiClient` para cerrarla limpiamente en apagados del servicio.

---

## 2. Reglas Arquitectónicas (Imprescindibles)

- **Hexagonal puro:** Ninguna dependencia de `google.genai` sale de `src/asistente/infrastructure/gemini/`. El resto del sistema interactúa únicamente a través de los tipos neutros de `application/llm.py` (`Message`, `ToolCall`, `ToolResult`, `ToolSpec`, `LLMReply`).
- **Idioma:** Código, comentarios y docstrings en español (voseo en textos al usuario).
- **Pruebas:** No romper los tests existentes. `pytest -q` debe pasar completamente sin requerir conexión a internet ni llamadas reales a la API.

---

## 3. Archivos y Cambios Requeridos

### a) `src/asistente/config.py`
Agregar el parámetro `gemini_thinking_level` a `Settings`:

```python
class Settings(BaseSettings):
    ...
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_thinking_level: str = "low"  # minimal | low | medium | high
```

### b) `.env.example`
Documentar la variable:

```dotenv
# Nivel de pensamiento para modelos Gemini 3.x (minimal, low, medium, high).
# "low" es el balance recomendado para reducir latencia en bucles con herramientas.
GEMINI_THINKING_LEVEL=low
```

### c) `src/asistente/infrastructure/gemini/client.py`

1. **Logging y `finish_reason` en `_to_reply`:**
   ```python
   import logging
   log = logging.getLogger(__name__)

   def _to_reply(response: types.GenerateContentResponse) -> LLMReply:
       if not response.candidates or not response.candidates[0].content:
           motivo = response.candidates[0].finish_reason if response.candidates else "sin candidatos"
           log.warning("Gemini devolvió una respuesta sin contenido (motivo: %s)", motivo)
           return LLMReply()
       ...
   ```

2. **Propagar `call_id` en `_to_content`:**
   ```python
   def _to_content(message: Message) -> types.Content:
       if message.role == "tool":
           return types.Content(
               role="user",
               parts=[
                   types.Part(
                       function_response=types.FunctionResponse(
                           name=r.name, response=r.data, id=r.call_id
                       )
                   )
                   for r in message.tool_results
               ],
           )
   ```

3. **Configuración de `GeminiClient`:**
   - Aceptar `thinking_level: str = "low"` en `__init__` y validar contra `{"MINIMAL", "LOW", "MEDIUM", "HIGH"}` (lanzar `ValueError` si es inválido).
   - Ampliar `http_status_codes=[429, 500, 502, 503, 504]`.
   - En `generate(...)`:
     - Retirar `temperature=0.3`.
     - Agregar `thinking_config=types.ThinkingConfig(thinking_level=self._thinking_level)`.
     - Mantener el soporte para `tool_config` cuando `forzar_herramienta` esté presente:
       ```python
       tool_config=(
           types.ToolConfig(
               function_calling_config=types.FunctionCallingConfig(
                   mode=types.FunctionCallingConfigMode.ANY,
                   allowed_function_names=[forzar_herramienta],
               )
           )
           if forzar_herramienta
           else None
       )
       ```
   - Agregar método de cierre asíncrono:
     ```python
     async def close(self) -> None:
         await self._client.aio.aclose()
     ```

### d) `src/asistente/container.py`
En `build_application`, la instancia de `GeminiClient` se crea una única vez para compartirse entre el agente, el clasificador de intenciones y el proceso de precios. Pasar `settings.gemini_thinking_level` en esa línea:

```python
def build_application(
    settings: Settings,
    llm: LLMClient | None = None,
    store: SessionStore | None = None,
    registro: RegistroConsultas | None = None,
) -> Aplicacion:
    store = store or build_store(settings)
    llm = llm or GeminiClient(
        settings.gemini_api_key,
        settings.gemini_model,
        settings.gemini_thinking_level,
    )
    registro = registro or build_registro(settings)
    agent = Agent(
        llm=llm,
        tools=build_tools(settings),
        store=store,
        system_prompt=SYSTEM_PROMPT,
        limits=Limits(...),
        clasificador=ClasificadorIntencion(llm),
        precios=ProcesoPreciosFlow(llm, RegistrarConsultaPrecios(registro)),
    )
    ...
```

---

## 4. Casos de Prueba Requeridos

En `tests/test_agent.py` (o en un archivo dedicado `tests/test_gemini_client.py`), asegurar la cobertura de:

1. **`_to_content` con `call_id`:**
   Comprobar que una respuesta con `ToolResult(name="eco", data={"k": "v"}, call_id="call-7")` produce un `FunctionResponse` con `name="eco"`, `id="call-7"` y `response={"k": "v"}`.
2. **Validación del nivel de razonamiento:**
   `GeminiClient("clave", "modelo", "minimal")` instancia correctamente; valores inválidos como `"enorme"` lanzan `ValueError`.
3. **Armado de `GenerateContentConfig` con `forzar_herramienta` y `thinking_level`:**
   Verificar (mediante mock/spy de `client._client.aio.models.generate_content`) que al llamar a `generate(..., forzar_herramienta="elegir_intencion")`:
   - `config.thinking_config.thinking_level == types.ThinkingLevel.LOW` (o el configurado).
   - `config.tool_config.function_calling_config.mode == types.FunctionCallingConfigMode.ANY`.
   - `config.tool_config.function_calling_config.allowed_function_names == ["elegir_intencion"]`.
   - `config.temperature` no está seteado.

---

## 5. Criterios de Aceptación

1. `.venv\Scripts\pytest -q` corre y pasan todos los tests (sin red).
2. `git diff` no muestra imports de `google.genai` fuera de `src/asistente/infrastructure/gemini/`.
3. Una vez verificado y commiteado el código, **eliminar este archivo** `TAREA_MEJORA_GEMINI.md`.
