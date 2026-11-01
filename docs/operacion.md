# Operación

Configuración, puesta en marcha, conexión con WordPress, pruebas y problemas frecuentes.

## Puesta en marcha

Python 3.12 o superior (probado con 3.14).

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
copy .env.example .env      # completar GEMINI_API_KEY
asistente-consola
```

Con Docker (perfiles en `docker-compose.yml`):

```bash
docker compose run --rm consola                 # chat por consola
docker compose --profile tests run --rm tests   # pruebas
docker compose --profile db up -d db            # PostgreSQL local
```

Para PostgreSQL local, en `.env`:
`DATABASE_URL=postgresql+asyncpg://asistente:asistente@db:5432/asistente`.

## Configuración

Se lee de `.env` (ver `.env.example`; **nunca se commitea**) o de variables de entorno.

| Variable | Por defecto | Qué hace |
|---|---|---|
| `GEMINI_API_KEY` | — | Clave de Google AI. Obligatoria. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Modelo principal. |
| `GEMINI_THINKING_LEVEL` | `minimal` | Razonamiento: `minimal`, `low`, `medium` o `high`. Más bajo = menos latencia y costo. Un valor inválido hace fallar el arranque. |
| `GEMINI_FALLBACK_MODEL` | vacío | Modelo de respaldo, con cuota propia, si el principal da 429, 5xx o timeout. Vacío = sin respaldo. |
| `DATABASE_URL` | vacío | Vacío = sesiones en memoria (se pierden al reiniciar). En producción, PostgreSQL. |
| `WORDPRESS_BASE_URL` | `https://flacso.edu.uy` | Sitio del que se leen los datos. |
| `TIMEZONE` | `America/Montevideo` | Para fechas y eventos. |
| `INSCRIPCIONES_EMAIL` | vacío | Correo general de contacto. Sin él, no hay correo general al derivar. |
| `FLACSO_INQUIRIES_TOKEN` | vacío | Token del puente de consultas del plugin. **Vacío = modo prueba.** |
| `HISTORY_MAX_MESSAGES` | `30` | Mensajes que se conservan de cada conversación. |

## Modo prueba

Sin `FLACSO_INQUIRIES_TOKEN`, el proceso de pedir más información **no registra ninguna consulta ni
envía ningún correo**: al confirmar muestra qué programa se consultaría (sin datos personales en
los logs) y aclara que no se envía nada. La consola lo avisa al iniciar. Es el estado seguro por
defecto: una prueba por consola no puede mandar un correo real por accidente.

## Conexión con el plugin de WordPress

La escritura se hace contra el puente del plugin `flacso-uruguay-plugin`
(`modules/consultas/includes/class-flacso-chatbot-inquiry-api.php`), que reutiliza el mismo
servicio que el formulario web de «Más información»: guarda primero y envía el correo después
por la cola transaccional de Mautic.

**Activar el registro real**

1. Desplegar el plugin con la ruta `POST /wp-json/flacso/v1/chatbot/consultas`. El puente se
   extendió para este asistente (canal `consola`, y los campos país, profesión y nivel
   académico): hasta desplegar esa versión, el sitio rechaza el canal `consola`.
2. Generar un secreto de al menos 32 caracteres (`openssl rand -hex 32`) y definirlo en
   `wp-config.php` como `FLACSO_METABOT_INQUIRY_TOKEN`.
3. Poner el mismo valor en `FLACSO_INQUIRIES_TOKEN` del asistente. Si tiene menos de 32
   caracteres, el arranque falla.
4. Probar con una consulta controlada y revisar el registro en el módulo Consultas de WordPress.

**Qué se envía** (`Authorization: Bearer <token>`, JSON):

| Campo | Contenido |
|---|---|
| `eventId` | `metabot-` + SHA-256 de canal, usuario, programa y correo. Estable: reintentar no duplica. |
| `channel` | `instagram`, `messenger` o `consola`. |
| `academic` | `{kind: offer\|seminar, id}` del programa. El servidor lo resuelve y lo valida (publicado y del tipo correcto). |
| `firstName`, `lastName`, `email` | Obligatorios; el correo se valida. |
| `country`, `profession`, `educationLevel` | El nivel debe ser uno de los cuatro del formulario web (`NivelAcademico`). Sin profesión se envía «No responde». |
| `message` | Texto fijo con el nombre del programa. |

**Qué no hace.** El puente fija `marketingConsentGranted = false`: registrar una consulta **no**
da consentimiento comercial. Respuestas: `200` con `ok` (y `duplicate` si ya existía), `422` por
datos inválidos, `401` por token incorrecto, `503` si el servicio o la base no están disponibles.
Un timeout (8 s) o un 5xx se informan a la persona como «no se pudo registrar» sin decir que se
envió.

## Cuotas y costos de Gemini

El plan gratuito de Google AI tiene topes bajos por modelo y por día (en las pruebas, 20 pedidos
por día en los modelos «flash» y 500 en «flash-lite»; los números cambian y se ven en AI Studio →
Límite de frecuencia). Cada mensaje gasta **un** pedido (cero si es un saludo), pero **en producción hace falta plan
pago**.

Qué ayuda a gastar menos:

- Una sola llamada a la IA por mensaje: elegir la respuesta (el texto lo arma el código).
- Los saludos, agradecimientos y despedidas no gastan ninguna.
- `GEMINI_THINKING_LEVEL=minimal` y un modelo «lite».
- `GEMINI_FALLBACK_MODEL` evita caer al mensaje de error cuando el principal se queda sin cuota.

## Pruebas

```bash
pytest -q        # sin red, sin clave de Gemini
```

El agente se prueba con un modelo guionado (`ScriptLLM`, en `tests/helpers.py`) que devuelve qué
respuesta elegir y qué interpretó; los repositorios de WordPress, con datos simulados; y el
registro de consultas, con un transporte HTTP simulado. Las pruebas verifican **textos exactos**.

| Archivo | Cubre |
|---|---|
| `test_agent.py` | El agente: elegir y ejecutar una respuesta, saludos sin IA, elecciones inválidas, fallos del proveedor y del sitio, bloqueo por conversación, utilidades de Gemini. |
| `test_respuestas.py` | Cada respuesta del catálogo: texto y opciones exactos con datos conocidos. |
| `test_informacion.py` | El proceso de pedir más información: datos, confirmación, cancelación, registro, textos finales, carta con UTM, serialización. |
| `test_convocatorias.py` | El caso de uso de fechas y su lectura desde el sitio. |
| `test_opciones.py` | Tocar una opción equivale a escribirla; dibujo de las opciones en consola. |
| `test_presentacion.py` | Estrategias por canal y sus límites. |
| `test_formato.py` | Texto plano y partición de mensajes. |
| `test_resiliencia.py` | Filtro de saludos, modelo de respaldo y lo que se le pide a Gemini. |
| `test_seleccion.py` | Elegir una opción escribiendo su número o posición; enmascarado de datos personales. |
| `test_faq.py` | Preguntas frecuentes: relevancia y umbral. |
| `test_wordpress_contrato.py` | Lectura de las fichas con el formato real de WordPress (correos en lista, banderas). |
| `test_wordpress_api.py` | Caché de WordPress y su antigüedad máxima. |
| `test_registro_wordpress.py` | El registro de la consulta en el puente del plugin. |
| `test_sql_store.py` | Almacén SQL con SQLite. |

Lo que las pruebas **no** cubren: conversaciones reales con Gemini, el sitio real y PostgreSQL
real. Para eso, probar a mano por consola.

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| «No pude completar la consulta ahora…» | Falló el proveedor. En la consola se ve la causa en una línea. Un `429 RESOURCE_EXHAUSTED` es cuota: esperar, cambiar `GEMINI_MODEL`, configurar `GEMINI_FALLBACK_MODEL` o activar facturación. |
| «[modo prueba…]» al iniciar | Falta `FLACSO_INQUIRIES_TOKEN`. Es lo esperado fuera de producción. |
| Falla el arranque con «Nivel de razonamiento inválido» | `GEMINI_THINKING_LEVEL` debe ser `minimal`, `low`, `medium` o `high`. |
| Falla el arranque con «FLACSO_INQUIRIES_TOKEN debe tener al menos 32 caracteres» | El token es más corto que el que exige el plugin. |
| Al confirmar dice que no se pudo registrar | El plugin no está desplegado o no tiene el token, o el sitio no respondió. Revisar `wp-config.php` y el log del sitio. |
| No aparecen botones | Se está simulando un medio sin botones (`--como texto`) o el canal no tiene presentador registrado. |
| Una búsqueda no encuentra un programa que existe | La búsqueda exige que estén todas las palabras en el nombre; no entiende siglas. Probar con otras palabras del título. |
| Responde «No pudimos entender su consulta» a algo razonable | El modelo no eligió una respuesta válida o completó mal un parámetro. En la consola se ve la respuesta elegida; si pasa seguido con un tipo de pregunta, ajustar la `description` de esa respuesta o sumar una. |

## Pendientes

En orden sugerido:

1. **Adaptador de Meta** (`interfaces/`): webhook con validación de `X-Hub-Signature-256`,
   respuesta 200 inmediata y procesamiento aparte, deduplicación de eventos, agrupar mensajes
   seguidos, ventana de 24 horas, traducción de los mensajes de presentación y de los botones
   tocados. Verificar los límites de Meta cargados en `Capacidades`.
2. **Límite por persona** contra el spam (mensajes por minuto) antes de abrir el canal.
3. **Retención:** definir cuánto se guardan las conversaciones y programar
   `SqlSessionStore.purge_older_than`.
4. **Bloqueo en la base** si se despliega más de un proceso (hoy `KeyedLock` es en memoria): o se
   corre con un solo worker, o se usa `SELECT … FOR UPDATE` en `SqlSessionStore`.
5. **Búsqueda** por siglas y tolerancia a errores de tipeo.
6. **Convención UTM** de la carta: confirmarla con quien lee las métricas.
7. **Cierre de recursos:** `GeminiClient.close()` existe pero nada lo llama al apagar.
8. **Interfaz para WordPress** (widget) con el mismo patrón que los demás canales.
9. **Migraciones** con Alembic si crece el esquema (hoy `create_all` crea la tabla `sesiones`).
