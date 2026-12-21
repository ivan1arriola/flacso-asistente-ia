"""Los textos del asistente. Todo lo que se le dice a la persona sale de acá, armado con
datos reales y siempre igual para los mismos datos. Trato de usted, tono institucional.
"""

import re
from datetime import date, datetime

from asistente.application.formato import enmascarar_datos_personales
from asistente.application.respuestas.base import Salida
from asistente.application.respuesta import Opcion
from asistente.application.use_cases.programas import FichaPrograma, Resolucion
from asistente.domain.conversacion import BusquedaRealizada, DerivacionOfrecida
from asistente.domain.institucional import PreguntaFrecuente
from asistente.domain.programas import (
    TIPOS,
    TIPOS_SINGULAR,
    Cohorte,
    Oferta,
    ResumenPrograma,
    Seminario,
)
from asistente.domain.reglas import EstadoInscripcion

MAX_LISTA = 10

PEDIR_INFORMACION = Opcion(
    "Pedir información", "Quiero pedir más información de un programa", plantilla="pedir_informacion"
)
ESCRIBIR_INSCRIPCIONES = Opcion(
    "Escribir a Inscripciones", "Quiero el correo de Inscripciones",
    plantilla="contacto", parametros={"institucional": True},
)

MENU_INICIAL = (
    Opcion("Ver posgrados", "Quiero ver los posgrados disponibles", plantilla="buscar_programas"),
    Opcion("Qué abre pronto", "¿Qué posgrados abren pronto?", plantilla="proximas_convocatorias"),
    Opcion("Eventos", "¿Qué eventos hay?", plantilla="eventos"),
    PEDIR_INFORMACION,
)

TEXTO_NO_ENTENDI = (
    "No pudimos entender su consulta. ¿Puede reformularla o elegir una de estas opciones?"
)
TEXTO_VOLVER_AL_MENU = "Elija una opción del menú para continuar."
TEXTO_FUERA_DE_ALCANCE = (
    "Solo podemos ayudarle con consultas sobre FLACSO Uruguay: posgrados, eventos, "
    "convenios y preguntas frecuentes. ¿Sobre qué le gustaría consultar?"
)
TEXTO_SIN_FUENTE = (
    "No pudimos consultar el sitio de FLACSO Uruguay en este momento. "
    "Intente nuevamente en unos minutos."
)
TEXTO_FALLO = "No pudimos completar su consulta en este momento. Intente nuevamente en unos minutos."

TEXTO_LIMITE_FRECUENCIA = (
    "Recibimos muchos mensajes seguidos. Por favor, aguarde unos segundos e intente nuevamente."
)
TEXTO_LIMITE_FRECUENCIA_PEDIDO_ACTIVO = (
    "Recibimos muchos mensajes seguidos. Su pedido de más información sigue guardado; "
    "por favor, aguarde unos segundos para confirmar, corregir o cancelar."
)
TEXTO_PEDIDO_EXPIRADO = (
    "Su pedido de más información anterior venció por inactividad y los datos temporales fueron "
    "eliminados. Si desea recibir más información de un programa, indíquenos nuevamente cuál "
    "le interesa."
)
TEXTO_YA_REGISTRADA = (
    "Su pedido de más información ya quedó registrado; no hace falta confirmarlo de nuevo. "
    "Si quiere información de otro programa, indíquenos cuál."
)
TEXTO_YA_SIMULADA = "MODO PRUEBA: no se registró ningún pedido ni se envió ningún correo."


def texto_limite_frecuencia(pedido_activo: bool = False) -> str:
    return TEXTO_LIMITE_FRECUENCIA_PEDIDO_ACTIVO if pedido_activo else TEXTO_LIMITE_FRECUENCIA


def fecha(valor: date | datetime | None) -> str:
    return valor.strftime("%d/%m/%Y") if valor else ""


def escribir_a(correo: str) -> str:
    """Cierre estándar cuando algo se resuelve por correo."""
    return f"escriba a {correo}" if correo else "escriba a Inscripciones"


def recortar(texto: str, limite: int) -> str:
    texto = " ".join(texto.split())
    return texto if len(texto) <= limite else texto[:limite].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def resumen_historial(texto: str, limite: int = 200) -> str:
    limpio = " ".join(texto.split())
    if len(limpio) + 2 <= limite:
        return f"({limpio})"
    return f"({recortar(limpio, limite - 3)})"


def plural(tipo: str) -> str:
    return TIPOS.get(tipo, "propuestas").lower()


def singular(tipo: str) -> str:
    return TIPOS_SINGULAR.get(tipo, "Propuesta")


_FEMENINOS = {"maestria", "especializacion"}


def los(tipo: str) -> str:
    """«los seminarios», «las maestrías»: el artículo según el género del tipo."""
    return f"{'las' if tipo in _FEMENINOS else 'los'} {plural(tipo)}"


def ver_info(nombre: str) -> str:
    return f"Quiero ver la información de «{nombre}»"


def opcion_programa(programa: ResumenPrograma, detalle: str) -> Opcion:
    return Opcion(
        programa.nombre, ver_info(programa.nombre), detalle=detalle, plantilla="ficha_programa",
        parametros={"programa": programa.nombre, "tipo": programa.tipo if programa.tipo in TIPOS else "cualquiera"},
    )


# --- Listas de programas -----------------------------------------------------------


def preguntar_tipo(
    conteo: dict[str, int], acotada: bool, plantilla: str, parametros: dict[str, str],
    abiertos: dict[str, int] | None = None,
) -> Salida:
    """Hay más de un tipo: no se listan programas, se pregunta cuál le interesa.

    `abiertos`: para los tipos que se listan primero por inscripción abierta (seminarios), el botón cuenta esos."""
    ordenados = {t: conteo[t] for t in TIPOS if t in conteo}
    abiertos = abiertos or {}
    parametros = {k: enmascarar_datos_personales(v) for k, v in parametros.items()}

    def cantidad(t: str, n: int) -> str:
        if t not in abiertos:
            return str(n)
        return f"{abiertos[t]} {'abierto' if abiertos[t] == 1 else 'abiertos'}"

    opciones = tuple(
        Opcion(
            f"{TIPOS[t]} ({cantidad(t, n)})", f"Me interesan {los(t)}", corto=TIPOS[t],
            plantilla=plantilla,
            parametros={**parametros, "tipo": t},
        )
        for t, n in ordenados.items()
    )
    texto = (
        "Encontramos propuestas de más de un tipo. ¿Cuál le interesa?"
        if acotada
        else "¿Qué tipo de propuesta le interesa?"
    )
    return Salida(texto, opciones, (BusquedaRealizada(sum(ordenados.values())),))


def intro_de_lista(programas, consulta: str) -> str:
    """«Encontramos 2 seminarios sobre «x»…»: el mismo texto para toda lista de un solo tipo."""
    tipo = programas[0].tipo
    n = len(programas)
    etiqueta = singular(tipo).lower() if n == 1 else plural(tipo)
    sobre = f" sobre «{consulta.strip()}»" if consulta.strip() else ""
    disponibles = "" if sobre else " disponible" if n == 1 else " disponibles"
    return f"Encontramos {n} {etiqueta}{sobre}{disponibles}. Elija una opción para ver su información:"


def intro_de_modalidad(modalidad: str) -> str:
    return (
        f"Encontramos propuestas con modalidad {modalidad} en sus convocatorias publicadas. "
        "Elija una opción para ver su información:"
    )


def lista_de_programas(programas: list[ResumenPrograma] | tuple[ResumenPrograma, ...], intro: str) -> Salida:
    mostrados = programas[:MAX_LISTA]
    nota = f" Mostramos los primeros {MAX_LISTA}." if len(programas) > MAX_LISTA else ""
    opciones = tuple(
        opcion_programa(p, singular(p.tipo)) for p in mostrados
    )
    titulos = ", ".join(p.nombre for p in mostrados)
    return Salida(
        f"{intro}{nota}", opciones, (BusquedaRealizada(len(programas)),),
        resumen_historial=resumen_historial(f"propuestas mostradas ({len(programas)}): {titulos}"),
    )


_TEXTO_NIVEL = {
    "grado": "FLACSO Uruguay ofrece solo posgrados: maestrías, especializaciones, diplomas, diplomados y "
             "seminarios. No dictamos licenciaturas ni otras carreras de grado.",
    "doctorado": "FLACSO Uruguay actualmente no ofrece doctorados. Sí ofrecemos maestrías, especializaciones, "
                 "diplomas, diplomados y seminarios.",
}


def nivel_no_ofrecido(nivel: str, relacionados: tuple[ResumenPrograma, ...]) -> Salida:
    """Pidió licenciaturas o doctorados: se dice que no hay y se ofrecen los posgrados (o los del mismo tema)."""
    if relacionados:
        texto = f"{_TEXTO_NIVEL[nivel]} Estos posgrados tratan el tema que busca:"
        opciones = tuple(opcion_programa(p, singular(p.tipo)) for p in relacionados[:3])
    else:
        texto = f"{_TEXTO_NIVEL[nivel]} ¿Quiere ver los posgrados disponibles?"
        opciones = (MENU_INICIAL[0],)
    return Salida(texto, opciones, (BusquedaRealizada(len(relacionados)),))


def sin_coincidencias(
    consulta: str, parciales: tuple[ResumenPrograma, ...], correo: str, *, modalidad: str | None = None,
) -> Salida:
    sobre = f" sobre «{consulta.strip()}»" if consulta.strip() else ""
    modo = f" con modalidad {modalidad} en las convocatorias publicadas" if modalidad else ""
    sugerencia = " Puede consultar estas propuestas relacionadas." if parciales else ""
    opciones = tuple(opcion_programa(p, singular(p.tipo)) for p in parciales[:3])
    return Salida(
        f"No encontramos propuestas{sobre}{modo}.{sugerencia} Si lo desea, {escribir_a(correo)}.",
        (*opciones, ESCRIBIR_INSCRIPCIONES),
        (BusquedaRealizada(0),),
    )


def aclarar_programa(programas: tuple[ResumenPrograma, ...], *, otro_tipo: bool = False) -> Salida:
    aviso = "La búsqueda encontró propuestas de otro tipo. " if otro_tipo else ""
    return lista_de_programas(programas[:3], f"{aviso}¿Se refiere a alguna de estas propuestas?")


def salida_de_resolucion(res: Resolucion, consulta: str, correo: str, *, aspecto: str = "general") -> Salida:
    """Qué decir cuando el texto no alcanzó para identificar UN programa."""
    if res.estado == "varios_tipos":
        return preguntar_tipo(
            res.cantidad_por_tipo, True, "ficha_programa", {"programa": consulta, "aspecto": aspecto}
        )
    if res.estado == "varios":
        if res.aproximadas:
            return aclarar_programa(res.programas)
        return lista_de_programas(res.programas, intro_de_lista(res.programas, consulta))
    return sin_coincidencias(consulta, res.parciales, correo)


def sin_pregunta_frecuente(correo: str, consulta: str = "") -> Salida:
    if _MENCIONA_PAGO.search(consulta):
        return Salida(
            f"{TEXTO_FORMAS_DE_PAGO}\n\nPara otras consultas, {escribir_a(correo)}.",
            (PEDIR_INFORMACION,),
            (DerivacionOfrecida(),),
        )
    return Salida(
        "No encontramos una respuesta a esa consulta en las preguntas frecuentes. "
        f"Para consultar al equipo, {escribir_a(correo)}.",
        (PEDIR_INFORMACION,),
        (DerivacionOfrecida(),),
    )


# Los precios solo están en la carta del posgrado, que se recibe al pedir información.
_TEXTO_ARANCELES = (
    "Los precios figuran en la carta del posgrado, que le enviamos por correo al pedir información."
)
URL_FORMAS_DE_PAGO = "https://flacso.edu.uy/formas-de-pago/"
TEXTO_MONEDAS = (
    "En Uruguay se abona en pesos uruguayos y desde el exterior solo en dólares estadounidenses; "
    "no se aceptan otras monedas."
)
TEXTO_FORMAS_DE_PAGO = f"{TEXTO_MONEDAS} Las formas de pago se explican en {URL_FORMAS_DE_PAGO}"
_MENCIONA_PAGO = re.compile(r"\b(?:pagos?|pagar|cuotas?|financiaci[oó]n)\b", re.IGNORECASE)
_MONEDA_O_ARANCEL = re.compile(
    r"\$|\b(?:usd|uyu|pesos?|d[oó]lar(?:es)?|arancel(?:es)?|matr[ií]culas?|cuotas?|precios?|costos?|importes?)\b",
    re.IGNORECASE,
)
_SOLO_NUMERAL = re.compile(r"\d{1,2}\.")
_PREFIJO_LISTA = re.compile(r"^\s*\d{1,2}[.)\-]\s+")
_FECHA_NUMERICA = re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b")
_ANIO = re.compile(r"\b(?:19|20)\d{2}\b")
_MONEDA_EXPLICITA = re.compile(
    r"(?:\$|u\$s|\b(?:usd|uyu))\s*\d+(?:[.,]\d+)*|\d+(?:[.,]\d+)*\s*(?:pesos?|d[oó]lar(?:es)?|usd|uyu)\b",
    re.IGNORECASE,
)
_IMPORTE_NUMERICO = re.compile(r"\d+(?:[.,]\d+)*")


def _separar_oraciones(linea: str) -> list[str]:
    partes = re.split(r"(?<=[.!?])\s+", linea.strip())
    oraciones: list[str] = []
    for parte in partes:
        if oraciones and _SOLO_NUMERAL.fullmatch(oraciones[-1]):
            oraciones[-1] = f"{oraciones[-1]} {parte}"
        elif parte:
            oraciones.append(parte)
    return oraciones


def _tiene_importe(texto: str) -> bool:
    if _MONEDA_EXPLICITA.search(texto):
        return True
    sin_fechas = _FECHA_NUMERICA.sub("", texto)
    sin_anios = _ANIO.sub("", sin_fechas)
    return bool(_IMPORTE_NUMERICO.search(sin_anios))


def _oracion_con_arancel(oracion: str) -> bool:
    if not _MONEDA_O_ARANCEL.search(oracion):
        return False
    return _tiene_importe(_PREFIJO_LISTA.sub("", oracion))


def _parrafos(texto: str) -> list[list[str]]:
    parrafos: list[list[str]] = []
    actual: list[str] = []
    for linea in texto.splitlines():
        if linea.strip():
            actual.append(linea)
        elif actual:
            parrafos.append(actual)
            actual = []
    if actual:
        parrafos.append(actual)
    return parrafos


def _parrafo_con_arancel(lineas: list[str]) -> bool:
    if len(lineas) == 1:
        return any(_oracion_con_arancel(o) for o in _separar_oraciones(lineas[0]))
    texto = "\n".join(_PREFIJO_LISTA.sub("", linea) for linea in lineas)
    return bool(_MONEDA_O_ARANCEL.search(texto)) and _tiene_importe(texto)


def contiene_arancel(texto: str) -> bool:
    return any(_parrafo_con_arancel(parrafo) for parrafo in _parrafos(texto))


def _contenido_publicado(texto: str) -> str:
    if not contiene_arancel(texto):
        return texto
    bloques_limpios: list[str] = []
    for parrafo in _parrafos(texto):
        if not _parrafo_con_arancel(parrafo):
            bloques_limpios.append("\n".join(parrafo))
        elif len(parrafo) == 1:
            conservadas = [o for o in _separar_oraciones(parrafo[0]) if not _oracion_con_arancel(o)]
            if conservadas:
                bloques_limpios.append(" ".join(conservadas))
    limpio = "\n\n".join(bloques_limpios).strip()
    if not limpio:
        return _TEXTO_ARANCELES
    separador = "\n" if "\n" in limpio else " "
    return f"{limpio}{separador}{_TEXTO_ARANCELES}"


def pregunta_frecuente(mejor: PreguntaFrecuente, otras: list[PreguntaFrecuente]) -> Salida:
    if contiene_arancel(mejor.pregunta):
        return Salida(f"{_TEXTO_ARANCELES}\n\n{TEXTO_FORMAS_DE_PAGO}", (PEDIR_INFORMACION,))
    censurada = contiene_arancel(mejor.respuesta)
    respuesta = _contenido_publicado(mejor.respuesta)
    if censurada and respuesta == _TEXTO_ARANCELES:
        return Salida(f"{_TEXTO_ARANCELES}\n\n{TEXTO_FORMAS_DE_PAGO}", (PEDIR_INFORMACION,))
    contenido = f"{mejor.pregunta}\n\n{respuesta}"
    if _MENCIONA_PAGO.search(contenido):
        contenido = f"{contenido}\n\n{TEXTO_FORMAS_DE_PAGO}"
    opciones_otras = tuple(
        Opcion(p.pregunta, p.pregunta, detalle="Pregunta frecuente",
               plantilla="preguntas_frecuentes", parametros={"consulta": p.pregunta})
        for p in otras if not contiene_arancel(p.pregunta)
    )
    opciones = (PEDIR_INFORMACION, *opciones_otras) if censurada else opciones_otras
    return Salida(
        contenido, opciones,
        resumen_historial=resumen_historial(f"pregunta frecuente: {mejor.pregunta}"),
    )


# --- Ficha de un programa ------------------------------------------------------------

_ESTADO_INSCRIPCION = {
    EstadoInscripcion.ABIERTA: "La preinscripción está abierta.",
    EstadoInscripcion.CERRADA: "La preinscripción está cerrada.",
    EstadoInscripcion.SIN_CONVOCATORIA: "Por el momento no hay una convocatoria publicada.",
}

_RESUMEN_INSCRIPCION = {
    EstadoInscripcion.ABIERTA: "inscripción abierta",
    EstadoInscripcion.CERRADA: "inscripción cerrada",
    EstadoInscripcion.SIN_CONVOCATORIA: "sin convocatoria publicada",
}


def resumen_ficha(f: FichaPrograma, aspecto: str) -> str:
    return resumen_historial(
        f"ficha de «{recortar(f.foco.nombre, 100)}»: {aspecto}; {_RESUMEN_INSCRIPCION[f.inscripcion]}"
    )


def _datos_de_cursada(p: Oferta | Seminario) -> str:
    partes = []
    if isinstance(p, Oferta) and p.duracion_meses:
        partes.append(f"Duración: {p.duracion_meses} meses")
    if p.carga_horaria:
        partes.append(f"Carga horaria: {p.carga_horaria} horas")
    if p.creditos:
        partes.append(f"Créditos: {p.creditos}")
    return " · ".join(partes)


def _convocatoria(f: FichaPrograma) -> str:
    c = f.convocatoria
    if c is None:
        return ""
    nombre = _contenido_publicado(c.nombre)  # Cohorte.nombre ya numera en romanos
    partes = [nombre]
    if c.fecha_inicio:
        partes.append(f"inicio el {fecha(c.fecha_inicio)}")
    if c.fecha_fin:
        partes.append(f"fin el {fecha(c.fecha_fin)}")
    return ", ".join(partes)


def _sin_dato(f: FichaPrograma, que: str, correo: str) -> str:
    return (
        f"No hay información publicada sobre {que} de «{_contenido_publicado(f.programa.nombre)}». "
        f"Para consultarlo, {escribir_a(correo)}."
    )


def ficha(f: FichaPrograma, aspecto: str, correo_general: str) -> str:
    """Texto de la ficha. `aspecto` elige qué parte (o «general» para un resumen)."""
    p, c = f.programa, f.convocatoria
    correo = p.correo or correo_general
    encabezado = _contenido_publicado(p.nombre)
    tipo = singular(getattr(p, "tipo", "seminario") or "seminario")

    if aspecto == "requisitos":
        if isinstance(p, Oferta) and (p.requisitos_ingreso or p.perfil_ingreso):
            partes = []
            if p.requisitos_ingreso:
                partes.append(f"Requisitos de ingreso:\n{recortar(_contenido_publicado(p.requisitos_ingreso), 900)}")
            if p.perfil_ingreso:
                partes.append(f"Perfil de ingreso:\n{recortar(_contenido_publicado(p.perfil_ingreso), 600)}")
            return f"{encabezado}\n\n" + "\n\n".join(partes)
        return _sin_dato(f, "los requisitos", correo)

    if aspecto == "modalidad":
        if c is not None and c.modalidad:
            return f"{encabezado}\n\nModalidad: {_contenido_publicado(c.modalidad)}"
        return _sin_dato(f, "la modalidad", correo)

    if aspecto == "fechas":
        detalle = _convocatoria(f)
        if detalle:
            return f"{encabezado}\n\n{detalle}.\n{_ESTADO_INSCRIPCION[f.inscripcion]}"
        return _sin_dato(f, "las fechas", correo)

    if aspecto == "inscripcion":
        extra = f" ({_convocatoria(f)})" if _convocatoria(f) else ""
        return f"{encabezado}\n\n{_ESTADO_INSCRIPCION[f.inscripcion]}{extra}"

    if aspecto == "duracion":
        datos = _datos_de_cursada(p)
        return f"{encabezado}\n\n{datos}" if datos else _sin_dato(f, "la duración", correo)

    if aspecto == "reconocimiento":
        if isinstance(p, Oferta) and p.reconocido_mec:
            return f"{encabezado}\n\nEs una propuesta reconocida por el MEC."
        if isinstance(p, Seminario) and (p.acredita_maestria or p.acredita_doctorado):
            destinos = [d for d, ok in (("una maestría", p.acredita_maestria), ("un doctorado", p.acredita_doctorado)) if ok]
            return (
                f"{encabezado}\n\nSegún sus datos, puede acreditarse a {' o '.join(destinos)}. "
                "Que se reconozca depende de la maestría o el doctorado de destino."
            )
        return _sin_dato(f, "el reconocimiento", correo)

    # general
    partes = [f"{encabezado}\n{tipo}"]
    if p.presentacion:
        partes.append(recortar(_contenido_publicado(p.presentacion), 500))
    linea = _datos_de_cursada(p)
    if linea:
        partes.append(linea)
    if c is not None and c.modalidad:
        partes.append(f"Modalidad: {_contenido_publicado(c.modalidad)}")
    detalle = _convocatoria(f)
    if detalle:
        partes.append(detalle)
    partes.append(_ESTADO_INSCRIPCION[f.inscripcion])
    return "\n\n".join(partes)


def opciones_de_ficha(f: FichaPrograma) -> tuple[Opcion, ...]:
    c = f.convocatoria
    opciones = []
    if f.programa.url:
        opciones.append(Opcion("Ver web del posgrado", url=f.programa.url))
    if c is not None and c.preinscripcion_abierta and c.preinscripcion_url:
        opciones.append(Opcion("Preinscribirme", url=c.preinscripcion_url))
    opciones.append(
        Opcion(
            "Pedir información", "Quiero pedir más información de este programa por correo",
            plantilla="pedir_informacion",
        )
    )
    return tuple(opciones)


def pedir_programa_para_ficha() -> Salida:
    return Salida("¿De qué programa desea información? Indíquenos el nombre o el tema.")


def ficha_no_publicada(correo: str) -> Salida:
    return Salida(
        f"No encontramos ese programa publicado. Indíquenos otro nombre o tema, o {escribir_a(correo)}.",
        (ESCRIBIR_INSCRIPCIONES,),
    )


# --- Comentarios públicos: el mensaje privado y la respuesta en el comentario ---

TEXTO_COMENTARIO_SALUDO = "Hola, vimos su comentario en nuestra publicación."
TEXTO_COMENTARIO_APERTURA = f"{TEXTO_COMENTARIO_SALUDO} Esto es lo que encontramos:"
TEXTO_COMENTARIO_ACLARAR = (
    "Hola, vimos su comentario en nuestra publicación. ¿Sobre qué le gustaría consultar?"
)
TEXTO_ELEGIR_PROGRAMA = (
    "Esa publicación presenta estas propuestas. ¿Sobre cuál le gustaría recibir información?"
)
TEXTO_RESPONDER_CON_NUMERO = "Responda con el número de la opción."
TEXTO_COMENTARIO_PUBLICO = "Le enviamos un mensaje privado con la información."
# Queda en el historial de la conversación en lugar del comentario de la persona.
TEXTO_COMENTARIO_ORIGEN = "(comentario en una publicación)"


TEXTO_REFERENCIA_ACLARAR = "¿Sobre qué programa o tema le gustaría consultar?"
TEXTO_ADJUNTO_SIN_TEXTO = (
    "No podemos ver imágenes ni archivos por este medio. Cuéntenos por escrito en qué podemos "
    "ayudarle o elija una de estas opciones."
)
# Queda en el historial en lugar del adjunto.
TEXTO_ADJUNTO_ORIGEN = "(adjunto sin texto)"


def texto_fallo_proveedor(correo: str) -> str:
    return (
        "No pudimos completar su consulta en este momento. Intente nuevamente en unos minutos, "
        f"elija una de estas opciones o {escribir_a(correo)}."
    )


_ORIGEN_REFERENCIA = {
    "historia": "respondió a la historia",
    "mencion_historia": "mencionó a FLACSO en una historia",
    "publicacion": "compartió la publicación",
    "reel": "compartió el reel",
    "anuncio": "llegó desde el anuncio",
}


def origen_referencia(tipo: str, titulo: str) -> str:
    origen = _ORIGEN_REFERENCIA[tipo]
    if not titulo:
        return f"({origen})"
    nexo = " " if tipo == "anuncio" else " de "
    return f"({origen}{nexo}«{titulo}»)"


# --- Eventos -------------------------------------------------------------------------------------------

TEXTO_EVENTOS_ENCABEZADO = "Próximos eventos:"
TEXTO_EVENTO_GRATUITO = "Gratuito."
TEXTO_EVENTO_FECHA_A_CONFIRMAR = "Fecha a confirmar"
TEXTO_EVENTO_CIERRE = "Para inscribirse, ingrese a la página del evento y use el botón «Inscribirme»."
ETIQUETA_INSCRIBIRME = "Inscribirme"


def sin_eventos(consulta: str = "") -> str:
    sobre = f" sobre «{consulta.strip()}»" if consulta.strip() else ""
    return f"No hay eventos próximos publicados{sobre}."


def bloque_evento(e) -> str:
    cuando = f"{e.inicio:%d/%m/%Y %H:%M}" if e.inicio else TEXTO_EVENTO_FECHA_A_CONFIRMAR
    donde = " · ".join(x for x in (e.modalidad.capitalize() if e.modalidad else "", e.lugar) if x)
    lineas = [f"- {e.titulo}", f"  {cuando}" + (f" · {donde}" if donde else "")]
    if e.gratuito:
        lineas.append(f"  {TEXTO_EVENTO_GRATUITO}")
    if e.inscripcion_url and e.inscripcion_abierta:
        lineas.append(f"  Inscripción: {e.inscripcion_url}")
    elif e.url:
        lineas.append(f"  {e.url}")
    return "\n".join(lineas)
