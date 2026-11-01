# Diseño: comando de configuración (`asistente-config`)

> Reemplaza al [diseño de la pantalla web](2026-11-01-ui-configuracion-design.md), que no se implementó.
> Estado: **implementado** en `src/asistente/operacion/` (probado con `tests/test_operacion_config.py`).

## Intención

Dar a quien opera el asistente una forma segura de **ver el estado y cambiar la configuración de
Gemini** (clave, modelo, respaldo, razonamiento) sin editar el `.env` a mano. Se usa por SSH, con los
permisos del propio operador. El chat sigue recibiendo una configuración ya resuelta: `domain/` y
`application/` no conocen esta herramienta.

## Por qué un comando y no una pantalla

La revisión del diseño de la pantalla encontró riesgos que el comando evita por construcción:

| Riesgo de la pantalla | En el comando |
|---|---|
| Un sitio web abierto en el navegador mientras el túnel está activo podía enviar un POST a `localhost` y dejar preparada una clave ajena (CSRF), sin que la vista previa —que ocultaba los valores— permitiera notarlo. | No hay servidor web: no hay CSRF, ni autenticación que inventar. La vista previa muestra los últimos 4 caracteres de la clave. |
| El panel no podía leer el `.env` (aislamiento), pero debía mostrar el estado efectivo. | Corre con los permisos del operador y lee el archivo; los secretos se enmascaran. |
| La comprobación de salud no verificaba lo que se cambiaba (un modelo mal escrito pasa `/health`). | Antes de aplicar se prueba Gemini con la configuración nueva. |
| Podía aplicarse algo distinto de lo revisado. | `apply` exige la huella de lo que mostró `show`. |

## Alcance

**Variables** (lista cerrada, `operacion/variables.py`): `GEMINI_API_KEY`, `GEMINI_MODEL`,
`GEMINI_FALLBACK_MODEL` (vacío = sin respaldo), `GEMINI_THINKING_LEVEL`.

**Fuera de alcance:** Meta, envíos reales, el token de consultas a WordPress, `DATABASE_URL`, límites,
retención, variables de Compose. Cualquier otra variable se rechaza.

## Comandos

```text
asistente-config [--env RUTA] status [--url URL]      estado efectivo, sin secretos
asistente-config set [--modelo M] [--respaldo M | --sin-respaldo] [--razonamiento N]
                     [--clave | --clave-stdin]        prepara cambios (no toca nada activo)
asistente-config show                                 qué cambiaría + huella
asistente-config apply HUELLA [--omitir-sonda] [--sin-reinicio] [--servicio S] [--perfil P]
                              [--directorio D] [--url URL] [--espera SEG]
asistente-config descartar                            borra lo pendiente
```

- La clave **nunca** es un argumento (quedaría en el historial de la terminal): se pide por entrada
  oculta (`--clave`) o por entrada estándar (`--clave-stdin`).
- `--env` (o `ASISTENTE_ENV_FILE`), `--servicio`/`ASISTENTE_SERVICIO` (por defecto `meta`),
  `--perfil`/`ASISTENTE_PERFIL` (`meta`), `--directorio`/`ASISTENTE_COMPOSE_DIR` y `--url`/`ASISTENTE_URL`
  (`http://127.0.0.1:8000`) se configuran para no depender de cómo esté armado el servidor.

## Archivos (junto al `.env`, todos modo `0600`)

| Archivo | Para qué |
|---|---|
| `.env.pendiente` | Lo preparado con `set`. Solo variables de la lista; se vuelve a validar al leerlo. |
| `.env.bak.<fecha>` | Copia **exacta** (bytes) del `.env` antes de aplicar. Se conservan los últimos 5. |
| `.env.cambios.log` | Quién, cuándo, qué **variables** (nunca valores) y el resultado. |
| `.env.lock` | Impide dos aplicaciones a la vez. |

## Cómo aplica `apply`

```text
huella ─▶ Settings ─▶ sonda a Gemini ─▶ respaldo ─▶ escribe ─▶ recrea SOLO la API ─▶ salud
  │          │              │                                                          │
  ✗ no es lo ✗ el servicio   ✗ Gemini rechaza                                          ✗ no responde:
    revisado   no la aceptaría  la clave o el modelo                                      restaura el .env
  (no cambia nada en ninguno de estos tres casos)                                         y recrea otra vez
```

1. La huella debe coincidir con la de `show` (si el pendiente cambió, no aplica).
2. Se valida el resultado con el **mismo `Settings`** que usa el servicio.
3. Se prueba cada modelo (principal y respaldo) con una llamada mínima a Gemini: la salud del servicio
   (`/health`) no lo verifica. `--omitir-sonda` la salta (por ejemplo, sin red).
4. Se respalda y se escribe de forma atómica.
5. Se recrea **solo** el servicio (`docker compose --profile P up -d --no-deps --force-recreate S`), sin
   tocar la base ni otros servicios. `--sin-reinicio` solo escribe el archivo.
6. Se espera `/health`. Si falla, se restaura el `.env` original y se recrea de nuevo; el pendiente
   queda guardado para reintentar. Si ni la reversión levanta el servicio, se avisa y se indica el
   respaldo.

## Seguridad

- **Lista cerrada** y formato estricto de cada valor (solo caracteres seguros): ningún valor puede
  traer un salto de línea, comillas o `=` que se cuele como otra variable (por ejemplo,
  `META_SEND_ENABLED=true`).
- Ningún mensaje, error, bitácora ni vista previa repite un valor. Una clave solo muestra sus últimos
  4 caracteres. La sonda informa solo el tipo de error y el código HTTP.
- `GEMINI_API_KEY` es `SecretStr` en `Settings`: no aparece en `repr()`, errores ni logs.
- El `.env` con una variable permitida repetida se rechaza (es ambiguo); un `.env` que no esté en
  UTF-8 da un error claro.
- Los archivos se escriben en un temporal creado con modo `0600` y se mueven al destino.
- El comando usa lista de argumentos para Docker (sin shell) y no necesita `sudo` si el operador ya
  puede usar Docker.

## Qué NO hace

No cambia Meta ni habilita envíos. No hace recarga en caliente: el servicio toma la configuración al
recrearse. No expone ni lee el `.env` de forma remota. El estado que muestra `status` es el del
**archivo** (lo que tomará el servicio al recrearse), no el de variables ya cargadas en un contenedor
en ejecución.

## Límites conocidos

- Aplicar con Meta activo recrea la API: los trabajos en curso pasan a «revisión» (ver
  `docs/meta-mensajes-privados.md`). Conviene aplicar cuando no haya actividad. Hoy Meta está apagado.
- La reversión asume que Docker Compose sigue funcionando; si no, el comando lo informa y deja el
  respaldo.
- La sonda a Gemini consume una llamada por modelo.

## Una pantalla, más adelante

Si algún día hace falta, la lista cerrada, la validación, el enmascarado y la escritura atómica ya
están separados de la entrada de línea de comandos y se pueden reutilizar. Para ese caso valen los
requisitos de la revisión: autenticación aunque se acceda por túnel, protección CSRF, validación de
`Origin`/`Host` y huella de la clave nueva en la vista previa.
