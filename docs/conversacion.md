# Conversación

Qué puede decir el asistente, cómo elige qué decir y cómo se arma cada respuesta.

## El catálogo de respuestas

En cada mensaje la IA elige una de estas respuestas y completa sus parámetros; el código hace el
resto. Están en `application/respuestas/` y se ensamblan en `container.ensamblar_catalogo`.

| Respuesta | Cuándo | Parámetros que completa la IA | Qué hace el código |
|---|---|---|---|
| `saludo` | Saludo, agradecimiento o despedida | `tipo` | Texto fijo; el primer saludo suma un menú de opciones. |
| `buscar_programas` | Explorar qué hay, por tema o tipo | `consulta`, `tipo` | Lista para elegir, o pregunta el tipo. |
| `proximas_convocatorias` | «Qué abre en noviembre», «qué empieza pronto» | `desde`, `hasta`, `tipo` | Lista lo que empieza en el período, o pregunta el tipo. |
| `ficha_programa` | Información de un programa concreto | `programa`, `tipo`, `aspecto` | Resuelve el programa y muestra el aspecto pedido. |
| `pedir_informacion` | Precios, costos, aranceles, «cuánto sale», o que le envíen información por correo | `programa`, `tipo` | Inicia el pedido de más información. |
| `eventos` | Charlas y actividades | `consulta` | Lista los próximos eventos. |
| `preguntas_frecuentes` | Dudas generales de la institución | `consulta` | Muestra la respuesta publicada que mejor coincide. |
| `convenios` | Convenios y descuentos por convenio | `institucion` | Lista convenios o muestra el de una institución. |
| `contacto` | Correo u hablar con una persona | `programa`, `tipo` | Da el correo del programa o el general. |
| `fuera_de_alcance` | Cualquier otra cosa | — | Explica qué se puede consultar y ofrece el menú. |

Las descripciones y los parámetros (con sus textos de ayuda) son lo que lee el modelo: están en las
clases de `application/respuestas/` y en `application/prompts.py` (reglas generales del selector).

**Elección sin IA.** Un mensaje formado solo por saludos, agradecimientos o despedidas
(`heuristicas.py`: «hola», «buen día», «muchas gracias», «hasta luego») responde `saludo` sin
consultar al modelo. «ok», «dale» y «sí» no cuentan: pueden ser la respuesta a una pregunta.

**Si el modelo elige mal.** Una respuesta que no existe o parámetros inválidos (por ejemplo, un
`tipo` inventado) terminan en «No pudimos entender su consulta. ¿Puede reformularla o elegir una de
estas opciones?», con el menú. Nunca se ejecuta algo fuera del catálogo.

**Qué se le muestra al modelo.** Los últimos mensajes de la conversación (solo texto), la fecha de
hoy y el programa en foco. Con eso resuelve «¿y los requisitos?», «ese programa», «noviembre» o
«me interesan los seminarios» (repitiendo el tema del mensaje anterior).

## Buscar programas: el tipo primero

El catálogo tiene cinco tipos (`TIPOS` en `domain/programas.py`): maestrías, diplomas,
diplomados, especializaciones y seminarios. Diploma y Diplomado son distintos, y los seminarios no
son posgrados. Por eso **no se mezclan tipos**, en `buscar_programas`, `proximas_convocatorias`,
`ficha_programa` y `pedir_informacion`:

- Si la persona no dijo cuál busca y hay resultados de más de uno, no se lista: se pregunta
  («Encontramos propuestas de más de un tipo. ¿Cuál le interesa?», o «¿Qué tipo de propuesta le
  interesa?» si no dio ningún tema) con un botón por tipo y su cantidad.
- Con un solo tipo, se lista hasta 10 elementos con su título y el tipo o la fecha de inicio. Si hay
  más, se aclara.
- Las listas **no llevan enlaces**: el enlace llega con la ficha del programa elegido.
- Un programa se identifica solo si es **uno**. Si la consulta trae el título completo y en orden
  (por ejemplo, al tocar una opción de la lista) es ese programa; las mismas palabras en otro orden
  son un tema, no un título. Nunca se elige por aproximación. (`contacto`, ante un programa ambiguo, da el correo general.)

La búsqueda exige que estén todas las palabras en el nombre o el tipo. No busca por sigla ni
tolera errores de tipeo.

## Elegir una opción escribiendo

Además de tocarla, la persona puede escribir el número o la posición de una opción de la última
respuesta: «2», «la segunda», «el tercero», «la última», «opción 1». Lo resuelve el código antes de
llamar a la IA (`application/seleccion.py`), con las opciones guardadas en la sesión
(`Sesion.opciones`); el mensaje se trata como si hubiera tocado esa opción. Solo cuentan las
opciones que se eligen (los enlaces no), en el orden en que se mostraron, y valen solo para el
mensaje siguiente. Un número fuera de rango, o con más palabras («2 maestrías»), no es una elección
y sigue el camino normal.

## Preguntas frecuentes

La respuesta es la pregunta publicada que mejor coincide, tal cual la escribió el sitio. Para evitar
respuestas equivocadas, la **pregunta** debe contener al menos la mitad de las palabras con
significado de la consulta (se ignoran artículos, preposiciones y verbos genéricos como «puedo» o
«quiero»); una respuesta larga que repite esas palabras no alcanza. Si ninguna supera el umbral, se
ofrece el correo de contacto en lugar de una respuesta que no corresponde.

## Buscar por fecha

`proximas_convocatorias` lista las cohortes y ediciones que **empiezan** en un período, ordenadas
por fecha. Excluye lo cancelado, lo finalizado, lo no publicado y lo que no figura en el catálogo.
Se alimenta de `/flacso/v1/ediciones` y `/flacso/v1/cohortes`. Como el modelo conoce la fecha de
hoy, él calcula el rango de «noviembre» o «pronto»; si escribe una fecha inválida, se pide aclarar
el período.

## Ficha de un programa

`ficha_programa` muestra el aspecto que se pidió: `general` (resumen), `requisitos`, `modalidad`,
`fechas`, `inscripcion`, `duracion` o `reconocimiento`. Usa las reglas de `domain/reglas.py`, que
reproducen las del plugin (cohorte publicada de mayor numeración para ofertas; edición vigente para
seminarios). Si el dato no está publicado, lo dice y da el contacto: no afirma que «no» sea algo.
Fija el programa «en foco» y ofrece **Ver programa**, **Preinscribirme** (solo si la preinscripción
está abierta) y **Pedir información**.

## Pedir más información (el único proceso)

Los precios **no se dicen en el chat**: se envían por correo. El proceso recopila los datos del
formulario web de «Más información» y registra la consulta en WordPress; el correo lo manda
Mautic desde el plugin.

```text
        pedir_informacion
              │
              ▼
 ELIGIENDO_PROGRAMA ──(un solo programa identificado)──▶ RECOPILANDO
  sin pedir datos                                           │ faltan datos
        ▲                                                   │ (se piden juntos)
        │ cambiar_programa                                  ▼
        └────────────────────────────────────────────  CONFIRMANDO
                                           resumen: «Sí, enviar / Corregir / Cancelar»
                                                            │ confirmar
                                                            ▼
                                                se registra la consulta
```

Si ya hay un programa en foco y no se nombra otro, se parte de ese (y se lo nombra para que la
persona lo corrija). Si se pidió un programa pero había varios, el proceso **recuerda qué buscaba**
mientras la persona elige el tipo o el programa.

**Datos que se piden** (mismos límites que el formulario web): nombre y apellido (2 a 50
caracteres), correo (formato válido, hasta 100), país de residencia (2 a 100; se normaliza a la
lista del formulario), profesión (2 a 100, **opcional**) y nivel académico.

- **Nivel académico: enum cerrado** (`NivelAcademico`, en `domain/consulta_informacion.py`) con los
  cuatro textos del formulario web: título universitario, título terciario no universitario,
  estudiante en curso (aún no egresado/a) y sin formación terciaria. A la IA se le ofrece como lista
  cerrada de la función, así que ella mapea lo que la persona dice («terminé una tecnicatura») a una
  de esas opciones; el código rechaza cualquier otro valor. Si solo falta el nivel, se ofrecen los
  cuatro como respuestas rápidas.
- **Profesión opcional.** Se pide marcada como «(opcional)» pero no frena el proceso: si la persona no
  la informa, se muestra y se registra como **«No responde»**. Puede darla después, en el resumen
  («corregir un dato»).

Se aceptan todos los datos juntos o de a partes; un dato inválido se vuelve a pedir explicando cómo
debe ser. **Si ya los escribió en el primer mensaje** («info de la maestría en género, soy Ana Pérez,
ana@mail.com, Uruguay»), la IA los completa en los parámetros de `pedir_informacion` y no se vuelven
a pedir: solo se piden los que faltan, o se pasa directo al resumen si estaba todo.

**Quién hace qué.** En cada mensaje, la IA interpreta qué quiso decir la persona (`continuar`,
`confirmar`, `cancelar`, `cambiar_programa`, `otra_consulta`), qué programa o tipo nombró y qué
datos escribió. El código valida cada dato, lleva la etapa y **solo registra después de un
`confirmar` en la etapa de confirmación** con los datos obligatorios completos y válidos, **sin
correcciones en ese mismo mensaje**. Si la persona confirma pero trae un dato distinto («sí, pero mi
correo es otro@…») o inválido, no se registra: se muestra de nuevo el resumen con lo que de verdad se
enviaría. Y si dice «no, está mal», el pedido sale de la confirmación (vuelve a recopilar): un «sí»
suelto a continuación muestra el resumen otra vez en lugar de enviar. Si la persona
hace otra pregunta en medio, se atiende normalmente y el proceso queda abierto.

**Datos personales.** El modelo recibe lo que la persona escribe para poder interpretarlo, pero en
el historial guardado esos mensajes y las respuestas que los contienen quedan redactados
(`(datos para el pedido de información)`). No se escriben en los logs (en modo prueba solo se
muestra qué programa se consultaría y que no se envía nada, sin datos personales).

**El registro.** `RegistrarConsultaInformacion` arma la consulta con un identificador estable
(`metabot-` + SHA-256 de canal, usuario, programa, correo y el **identificador del pedido**,
`ProcesoInformacion.id_proceso`). Reintentar la confirmación del mismo pedido (por un timeout) no
lo duplica; un pedido nuevo de la misma persona por el mismo programa, meses después, es otra
consulta y el sitio la procesa. Un timeout no prueba que no se haya registrado, por eso el texto
de `no_disponible` no afirma que no se envió.
La respuesta posterior es un **texto fijo** según el resultado (`ProcesoInformacionFlow._enviar`):

| Resultado | Texto (resumido) | Qué pasa después |
|---|---|---|
| `registrada` | «Su consulta por «X» quedó registrada. Le enviaremos más información (fechas, precios, etc.) por correo a …. Si no la recibe, revise la carpeta de spam o escriba a …» | Se cierra el proceso; se agrega la carta si corresponde. |
| `duplicada` | «Ya teníamos registrada su consulta por «X», por lo que no se duplicó…» | Se cierra el proceso; se agrega la carta si corresponde. |
| `simulada` | «MODO PRUEBA: no se registró ninguna consulta ni se envió ningún correo…» | Se cierra el proceso; se agrega la carta si corresponde. |
| `rechazada` | «El sitio no aceptó los datos y no se envió ningún correo. Revise…» | El proceso sigue abierto, con los botones de confirmar. |
| `no_disponible` | «No pudimos confirmar el registro de su consulta en este momento. Si no recibe el correo en unos minutos, puede confirmar nuevamente o escribir a …» | El proceso sigue abierto, con los botones de confirmar. |

El contacto que aparece en los textos es `INSCRIPCIONES_EMAIL` («Inscripciones» si no está
definido).

### La carta con UTM

Después de registrar (o simular), si el programa es una **oferta académica con inscripción
abierta**, el chat muestra además el enlace a su carta, como texto y como botón «Ver carta»:

```text
<url-del-programa>/carta?utm_source=<canal>&utm_medium=dm&utm_campaign=asistente_ia&utm_content=carta
```

- Lo arma el código (`carta_con_utm`, en `domain/consulta_informacion.py`) y se agrega al final del
  texto fijo. La ruta `/carta` es la que usa el plugin. Conserva los parámetros que la URL tuviera.
- No se muestra en seminarios, en ofertas cerradas ni si el registro falló.
- **Convención UTM propia del asistente**: fuente = canal (`instagram`, `messenger`, `consola`),
  medio = `dm`, campaña = `asistente_ia`, contenido = `carta`. El plugin no define una; conviene
  confirmarla con quien lee las métricas. Se cambia en una sola función.

## Lo que el asistente no hace

No informa precios en el chat, no calcula descuentos ni afirma que alguien califica para una beca o
convenio, no postula a nada, y no afirma haber reenviado, avisado ni derivado nada al equipo. Para
hablar con una persona entrega el correo de contacto; no hay transferencia a un operador.

**El costo del catálogo cerrado:** solo puede contestar lo que está previsto. Una pregunta
razonable pero fuera del catálogo («¿el título sirve para ejercer en Chile?») no recibe una
explicación a medida: se responde con lo publicado (por ejemplo, el reconocimiento de la ficha) o
con «fuera de alcance» y el contacto. Para cubrir un caso nuevo se agrega una respuesta.

## Tono y textos

Español uruguayo, trato de usted, institucional, respetuoso y breve. Todo está en
`application/respuestas/vistas.py` y `application/proceso_informacion.py`, escrito para mensajes
directos (texto plano, sin Markdown). Aun así, `a_texto_plano` limpia cualquier Markdown que llegara
desde el sitio. Para cambiar una redacción se edita ahí y se actualiza su prueba.

## Agregar una respuesta

1. Una clase en `application/respuestas/` que herede de `Plantilla`: `name`, `description` (guía al
   modelo), `Params` (Pydantic, con `Field(description=...)`) y `ejecutar(params, ctx) -> Salida`.
2. El texto en `vistas.py`, con datos reales y sin depender del modelo.
3. Registrarla en `container.ensamblar_catalogo`.
4. Un test en `tests/test_respuestas.py` con el texto exacto esperado.
