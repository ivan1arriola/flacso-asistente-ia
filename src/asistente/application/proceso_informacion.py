"""Proceso «pedir más información»: recopila los datos del formulario de «Más información» y registra la consulta.

La IA solo interpreta lo que escribe la persona (qué quiere hacer y qué datos dio). Todo lo que
se le responde es texto fijo: el código valida cada dato, lleva la etapa, arma el resumen, y es
el único que dispara el registro, solo después de una confirmación. El registro no es una
herramienta del modelo.
"""

import re
import unicodedata
from dataclasses import replace
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError

from asistente.application.llm import Message, ToolSpec
from asistente.application.messages import PREFIJO_CONFIRMACION, VALOR_LEGADO_CONFIRMACION
from asistente.application.ports import LLMClient
from asistente.application.respuesta import Opcion
from asistente.application.respuestas import vistas
from asistente.application.respuestas.base import Contexto, Salida
from asistente.application.respuestas.parametros import AYUDA_PROGRAMA, AYUDA_TIPO, Tipo, a_tipo
from asistente.application.use_cases.consultas import RegistrarConsultaInformacion
from asistente.application.use_cases.programas import ObtenerPrograma, ResolverPrograma
from asistente.domain.consulta_informacion import (
    CAMPOS,
    ETIQUETAS,
    NIVELES,
    OPCIONALES,
    DatosContacto,
    EtapaInformacion,
    NivelAcademico,
    ProcesoInformacion,
    aplicar,
    enlace_de_carta,
    extraer_correos,
    menciona_varias_personas,
)
from asistente.domain.conversacion import ConsultaRegistrada, ProgramaConsultado
from asistente.domain.programas import Categoria, Foco

AVISO_CONSENTIMIENTO = "Al confirmar, acepta recibir información de FLACSO Uruguay sobre este programa."

_HERRAMIENTA = "actualizar_consulta"

_OPCIONES_CORREGIR = (
    Opcion("Corregir un dato", "Quiero corregir un dato"),
    Opcion("Cancelar", "Cancelar, no quiero recibir más información"),
)
_OPCIONES_CORREGIR_DATO = (
    Opcion("Volver al resumen", "Volver al resumen sin cambios"),
    Opcion("Cancelar pedido", "Cancelar, no quiero recibir más información"),
)
_FRASES_CONFIRMAR = frozenset({
    "si", "confirmo", "confirmo el envio",
    "si, enviar", "si enviar", "si, confirmo", "si confirmo",
    "si, confirmo el envio", "si confirmo el envio",
})
_REFERENCIA_CONFIRMACION = re.compile(r"[a-záéíóúüñ0-9]+(?: [a-záéíóúüñ0-9]+)*\.?")
_CORTO_NIVEL = {
    NivelAcademico.UNIVERSITARIO: "Universitario",
    NivelAcademico.TERCIARIO: "Terciario",
    NivelAcademico.EN_CURSO: "Estudiante",
    NivelAcademico.SIN_FORMACION_TERCIARIA: "Sin terciaria",
}
_OPCIONES_PROGRAMA = (
    *vistas.MENU_INICIAL[:2],
    Opcion("Cancelar", "Cancelar, no quiero recibir más información"),
)
_OPCIONES_NIVEL = tuple(Opcion(n.value, n.value, corto=_CORTO_NIVEL[n]) for n in NivelAcademico)

# Cómo debe ser cada dato, para cuando no se pudo validar.
_PISTAS = {
    "nombre": "debe tener entre 2 y 50 caracteres",
    "apellido": "debe tener entre 2 y 50 caracteres",
    "correo": "debe tener un formato válido, por ejemplo nombre@dominio.com",
    "pais": "indique el país de residencia",
    "profesion": "debe tener entre 2 y 100 caracteres",
    "nivel_academico": "elija una de las opciones",
}

TEXTO_ELEGIR_PROGRAMA = (
    "¿De qué programa desea recibir más información (fechas, precios, etc.)? "
    "Indíquenos el nombre o el tema."
)
TEXTO_ELEGIR_PROGRAMA_DE_NUEVO = (
    "Todavía no pudimos identificar el programa. Puede ver las propuestas disponibles, "
    "cancelar el pedido o escribir a Inscripciones."
)
TEXTO_CANCELADO = (
    "Entendido. No se envió ni se guardó nada. Quedamos a su disposición para lo que necesite."
)
TEXTO_CORREO_AMBIGUO = (
    "¿Cuál de los correos corresponde a la persona interesada? Envíe solo ese correo."
)
TEXTO_VARIAS_PERSONAS = (
    "Cada consulta se registra por separado para una sola persona. "
    "Indique los datos de una persona interesada por vez (nombre, apellido, correo, país y nivel académico) "
    "y, una vez confirmada, podemos registrar la siguiente."
)


class _Interpretacion(BaseModel):
    accion: Literal["continuar", "cancelar", "cambiar_programa", "otra_consulta"]
    programa: str = Field(default="", description=AYUDA_PROGRAMA)
    tipo: Tipo = Field(default="cualquiera", description=AYUDA_TIPO)
    nombre: str = ""
    apellido: str = ""
    correo: str = ""
    pais: str = Field(
        default="",
        description="País de residencia: solo el país. Si nombró una ciudad, el país al que pertenece "
        "(Montevideo → Uruguay). Vacío si no lo dijo.",
    )
    profesion: str = ""
    # Solo estas opciones (las del formulario web); vacío si no lo dijo.
    nivel_academico: Literal["", *NIVELES] = ""


def _opciones_confirmar(id_resumen: str) -> tuple[Opcion, ...]:
    return (Opcion("Sí, enviar", f"{PREFIJO_CONFIRMACION}{id_resumen}"), *_OPCIONES_CORREGIR)


def _lista(campos: list[str]) -> str:
    return ", ".join(ETIQUETAS[c] + (" (opcional)" if c in OPCIONALES else "") for c in campos)


class ProcesoInformacionFlow:
    def __init__(
        self,
        llm: LLMClient,
        registrar: RegistrarConsultaInformacion,
        resolver: ResolverPrograma,
        obtener: ObtenerPrograma,
        contacto: str = "",
    ) -> None:
        self._llm = llm
        self._registrar = registrar
        self._resolver = resolver
        self._obtener = obtener
        self._contacto = contacto or "Inscripciones"  # a quién escribir si algo no llega
        self._spec = ToolSpec(
            name=_HERRAMIENTA,
            description="Registra qué quiere hacer la persona y los datos que aportó.",
            parameters=_Interpretacion.model_json_schema(),
        )

    # --- Entrada ---------------------------------------------------------------

    async def iniciar(
        self, ctx: Contexto, programa: str, tipo: str, nuevos: dict[str, str] | None = None
    ) -> Salida:
        """La persona pidió más información. Si no nombró un programa y hay uno en foco, se parte de ese.

        `nuevos` son los datos de contacto que ya escribió en ese primer mensaje (se validan igual).
        """
        previo = ctx.estado.informacion
        varias = menciona_varias_personas(ctx.texto_usuario, nuevos)
        correos = extraer_correos(ctx.texto_usuario)
        if varias:
            datos = previo.datos if previo else DatosContacto()
        else:
            datos, _ = aplicar(previo.datos if previo else DatosContacto(), nuevos or {})
            if len(correos) > 1 and not (previo and previo.datos.correo):
                datos = replace(datos, correo="")

        salida_resolucion = await self._resolver_programa(
            ctx.estado.foco,
            datos,
            programa.strip(),
            a_tipo(tipo),
            redactar=any((nuevos or {}).values()) or bool(correos) or varias,
            id_proceso=previo.id_proceso if previo else None,
            registro_incierto=previo.registro_incierto if previo else False,
        )

        proceso_actual = salida_resolucion.proceso
        assert proceso_actual is not None
        if varias:
            etapa = (
                EtapaInformacion.RECOPILANDO
                if proceso_actual.programa is not None
                else EtapaInformacion.ELIGIENDO_PROGRAMA
            )
            proceso_separado = replace(proceso_actual, etapa=etapa, id_resumen="")
            return self._salida(proceso_separado, TEXTO_VARIAS_PERSONAS, redactar=True)

        if len(correos) > 1 and not (previo and previo.datos.correo):
            proceso_ambiguo = replace(
                proceso_actual,
                datos=replace(proceso_actual.datos, correo=""),
                etapa=EtapaInformacion.RECOPILANDO,
                id_resumen="",
            )
            return self._salida(proceso_ambiguo, TEXTO_CORREO_AMBIGUO, redactar=True)

        return salida_resolucion

    async def confirmar(self, ctx: Contexto, texto: str, opcion: Opcion | None) -> Salida | None:
        """Valida el consentimiento en el mensaje original y en el estado del pedido."""
        proceso = ctx.estado.informacion
        assert proceso is not None
        if proceso.programa is None:
            return None
        valor_vigente = f"{PREFIJO_CONFIRMACION}{proceso.id_resumen}"
        if texto.startswith(PREFIJO_CONFIRMACION):
            consentimiento = texto == valor_vigente
        else:
            normalizado = unicodedata.normalize("NFC", " ".join(texto.casefold().split()))
            sin_tildes = "".join(
                c for c in unicodedata.normalize("NFD", normalizado) if unicodedata.category(c) != "Mn"
            )
            valor_elegido = (
                opcion.valor
                if opcion is not None and _REFERENCIA_CONFIRMACION.fullmatch(normalizado)
                else ""
            )
            es_frase = sin_tildes.removesuffix(".") in _FRASES_CONFIRMAR
            consentimiento = es_frase or valor_elegido == valor_vigente
            if not consentimiento and valor_elegido != VALOR_LEGADO_CONFIRMACION:
                return None
        if (
            consentimiento
            and proceso.id_resumen
            and proceso.etapa is EtapaInformacion.CONFIRMANDO
            and not proceso.confirmacion_expirada
            and not proceso.datos.faltantes()
        ):
            return await self._enviar(proceso, ctx.conversacion_id, ctx.usuario)
        return self._pedir_datos(proceso)

    async def continuar(self, ctx: Contexto, texto: str) -> Salida | None:
        """Atiende un mensaje con el pedido abierto. None = era otra consulta."""
        proceso = ctx.estado.informacion
        assert proceso is not None
        it = await self._interpretar(proceso, texto)

        if it.accion == "otra_consulta":
            return None
        if it.accion == "cancelar":
            return Salida(TEXTO_CANCELADO, redactar=True, actualiza_proceso=True)
        if it.accion == "cambiar_programa":
            return await self._resolver_programa(
                None,
                proceso.datos,
                it.programa.strip(),
                a_tipo(it.tipo),
                id_proceso=proceso.id_proceso,
                registro_incierto=proceso.registro_incierto,
            )

        nuevos = {c: getattr(it, c) for c in CAMPOS}

        if menciona_varias_personas(texto, nuevos):
            etapa = (
                EtapaInformacion.RECOPILANDO
                if proceso.programa is not None
                else EtapaInformacion.ELIGIENDO_PROGRAMA
            )
            proceso = replace(proceso, etapa=etapa, id_resumen="")
            return self._salida(proceso, TEXTO_VARIAS_PERSONAS, redactar=True)

        correos = extraer_correos(texto)
        if len(correos) > 1:
            datos, _ = aplicar(proceso.datos, {k: v for k, v in nuevos.items() if k != "correo"})
            proceso = replace(proceso, datos=replace(datos, correo=""), etapa=EtapaInformacion.RECOPILANDO, id_resumen="")
            return self._salida(
                proceso,
                TEXTO_CORREO_AMBIGUO,
                redactar=True,
            )

        if not proceso.datos.correo and correos and len(correos) == 1:
            nuevos["correo"] = correos[0]

        datos, rechazados = aplicar(proceso.datos, nuevos)
        if rechazados:
            datos = replace(
                datos, **{c: None if c == "nivel_academico" else "" for c in rechazados}
            )
        sin_cambios = datos == proceso.datos and not rechazados
        proceso = replace(proceso, datos=datos)

        if proceso.etapa is EtapaInformacion.ELIGIENDO_PROGRAMA:
            consulta = it.programa.strip() or proceso.consulta
            if consulta or it.tipo != "cualquiera":
                return await self._resolver_programa(
                    None,
                    datos,
                    consulta,
                    a_tipo(it.tipo),
                    redactar=any(nuevos.values()),
                    id_proceso=proceso.id_proceso,
                    registro_incierto=proceso.registro_incierto,
                )
            # Segunda vuelta seguida sin programa: no se repite la pregunta, se ofrece otra salida.
            return self._salida(
                proceso,
                TEXTO_ELEGIR_PROGRAMA_DE_NUEVO,
                (*_OPCIONES_PROGRAMA, vistas.ESCRIBIR_INSCRIPCIONES),
                redactar=any(nuevos.values()),
            )

        if proceso.etapa is EtapaInformacion.CONFIRMANDO and sin_cambios and not proceso.confirmacion_expirada:
            # Para volver a confirmar, primero tiene que ver el resumen actualizado.
            return self._salida(
                replace(proceso, etapa=EtapaInformacion.RECOPILANDO, id_resumen=""),
                "¿Qué dato desea corregir?",
                _OPCIONES_CORREGIR_DATO,
                redactar=True,
            )
        return self._pedir_datos(proceso, rechazados)

    def volver_al_resumen(self, proceso: ProcesoInformacion) -> Salida:
        """Abandona la corrección sin cambios: muestra un resumen nuevo, con otra confirmación vigente."""
        return self._pedir_datos(proceso)

    # --- Pasos -----------------------------------------------------------------

    @staticmethod
    def _salida(
        proceso: ProcesoInformacion | None,
        texto: str,
        opciones: tuple[Opcion, ...] = (),
        redactar: bool = False,
        eventos: tuple = (),
    ) -> Salida:
        return Salida(
            texto, opciones, eventos, redactar=redactar, proceso=proceso, actualiza_proceso=True
        )

    async def _resolver_programa(
        self,
        foco: Foco | None,
        datos: DatosContacto,
        consulta: str,
        tipo: str | None,
        redactar: bool = False,
        id_proceso: str | None = None,
        registro_incierto: bool = False,
    ) -> Salida:
        """Identifica el programa; si no alcanza el texto, pregunta (y recuerda qué buscaba)."""
        propio: dict = {"registro_incierto": registro_incierto}
        if id_proceso:
            propio["id_proceso"] = id_proceso  # sigue siendo el mismo pedido
        if consulta or tipo:
            resolucion = await self._resolver.ejecutar(consulta, tipo)
            if resolucion.estado == "unico":
                elegido = resolucion.programas[0]
                ficha = await self._obtener.ejecutar(elegido.categoria, elegido.id)
                if ficha is not None:
                    return self._fijar(ficha.foco, datos, id_proceso, registro_incierto)
            pendiente = ProcesoInformacion(
                EtapaInformacion.ELIGIENDO_PROGRAMA, datos, None, consulta, **propio
            )
            sal = (vistas.ficha_no_publicada(self._contacto) if resolucion.estado == "unico"
                   else vistas.salida_de_resolucion(resolucion, consulta, self._contacto))
            # Estas opciones eligen el programa del pedido en curso.
            opciones = tuple(
                replace(o, plantilla="pedir_informacion") if o.plantilla == "ficha_programa" else o
                for o in sal.opciones
            )
            return self._salida(pendiente, sal.texto, opciones, redactar, sal.eventos)
        if foco is not None:
            return self._fijar(foco, datos, id_proceso, registro_incierto)
        pendiente = ProcesoInformacion(EtapaInformacion.ELIGIENDO_PROGRAMA, datos, **propio)
        return self._salida(pendiente, TEXTO_ELEGIR_PROGRAMA, _OPCIONES_PROGRAMA, redactar=redactar)

    def _fijar(
        self,
        foco: Foco,
        datos: DatosContacto,
        id_proceso: str | None = None,
        registro_incierto: bool = False,
    ) -> Salida:
        propio: dict = {"registro_incierto": registro_incierto}
        if id_proceso:
            propio["id_proceso"] = id_proceso
        proceso = ProcesoInformacion(EtapaInformacion.RECOPILANDO, datos, foco, **propio)
        sal = self._pedir_datos(proceso, intro=True)
        return replace(sal, eventos=(ProgramaConsultado(foco),))

    def _pedir_datos(
        self, proceso: ProcesoInformacion, rechazados: list[str] | None = None, intro: bool = False
    ) -> Salida:
        programa = proceso.programa
        assert programa is not None
        faltantes = proceso.datos.faltantes()
        expirada = proceso.confirmacion_expirada

        if not faltantes and not rechazados:
            proceso = replace(
                proceso,
                datos=proceso.datos.con_profesion_por_defecto(),
                confirmacion_expirada=False,
                id_resumen=uuid4().hex,
            )
            resumen = "\n".join(
                f"- {ETIQUETAS[c].capitalize()}: {getattr(proceso.datos, c)}" for c in CAMPOS
            )
            aviso = "La confirmación anterior venció por inactividad. " if expirada else ""
            texto = (
                f"{aviso}Por favor, verifique sus datos:\n{resumen}\n\n"
                f"¿Confirma el envío de más información de «{programa.nombre}» a {proceso.datos.correo}?"
            )
            if programa.categoria is Categoria.OFERTA:
                # Debe coincidir con el texto que el plugin guarda como evidencia (versión 2026-11-07).
                texto += f"\n{AVISO_CONSENTIMIENTO}"
            return self._salida(
                replace(proceso, etapa=EtapaInformacion.CONFIRMANDO),
                texto,
                _opciones_confirmar(proceso.id_resumen),
                redactar=True,
            )

        pedidos = proceso.datos.sin_pedir()
        partes = []
        if expirada and not intro:
            partes.append("La confirmación anterior venció por inactividad.")
        if rechazados:
            detalle = "; ".join(f"{ETIQUETAS[c]} ({_PISTAS[c]})" for c in rechazados)
            partes.append(f"No pudimos validar: {detalle}.")
        if intro:
            partes.append(
                f"Para enviarle más información de «{programa.nombre}» por correo "
                f"(fechas, precios, etc.) necesitamos estos datos: {_lista(pedidos)}."
            )
        elif faltantes == ["nivel_academico"]:
            partes.append("¿Cuál es su nivel académico?")
            if "profesion" in pedidos:
                partes.append("Si quiere, indíquenos también su profesión.")
        else:
            partes.append(f"Todavía necesitamos: {_lista(pedidos)}.")
        if len(pedidos) > 1 and (intro or faltantes != ["nivel_academico"]):
            partes.append("Puede enviarlos todos juntos en un mismo mensaje.")
        opciones = _OPCIONES_NIVEL if faltantes == ["nivel_academico"] else ()
        return self._salida(
            replace(proceso, etapa=EtapaInformacion.RECOPILANDO, confirmacion_expirada=False, id_resumen=""),
            " ".join(partes),
            opciones,
            redactar=True,
        )

    async def _enviar(self, proceso: ProcesoInformacion, conversacion_id: str, usuario: str) -> Salida:
        """Registra la consulta y responde con un texto fijo sobre el correo y la carta."""
        resultado = await self._registrar.ejecutar(proceso, conversacion_id, usuario)
        nombre = proceso.programa.nombre if proceso.programa else ""
        correo = proceso.datos.correo
        contacto = self._contacto
        carta = enlace_de_carta(proceso.programa) if proceso.programa else ""

        match resultado.estado:
            case "registrada":
                texto = (
                    f"Su consulta por «{nombre}» quedó registrada. Le enviaremos más información "
                    f"(fechas, precios, etc.) por correo a {correo}. Si no la recibe, revise la "
                    f"carpeta de spam o escriba a {contacto}."
                )
            case "duplicada":
                texto = (
                    f"Ya teníamos registrada su consulta por «{nombre}», por lo que no se "
                    f"duplicó. La información se envía (o ya se envió) a {correo}; revise "
                    f"también la carpeta de spam. Si no la recibe, escriba a {contacto}."
                )
            case "simulada":
                texto = (
                    "MODO PRUEBA: no se registró ninguna consulta ni se envió ningún correo. "
                    f"En producción se enviaría más información de «{nombre}» a {correo}."
                )
            case "rechazada":
                return self._salida(
                    replace(proceso, confirmacion_expirada=False),
                    "El sitio no aceptó los datos y no se envió ningún correo. Revise el "
                    "correo electrónico y el resto de los datos y confirme nuevamente.",
                    _opciones_confirmar(proceso.id_resumen),
                    redactar=True,
                )
            case _:
                return self._salida(
                    replace(proceso, registro_incierto=True, confirmacion_expirada=False),
                    "No pudimos confirmar el registro de su consulta en este momento. Si no "
                    "recibe el correo en unos minutos, puede confirmar nuevamente o escribir "
                    f"a {contacto}.",
                    _opciones_confirmar(proceso.id_resumen),
                    redactar=True,
                )
        if carta:
            texto = f"{texto}\n\nCarta del programa: {carta}"
        opciones = (Opcion("Ver carta", url=carta),) if carta else ()
        # El recibo permite contestar un «Sí, enviar» repetido sin reabrir la captura de datos.
        return self._salida(
            None, texto, opciones, redactar=True,
            eventos=(ConsultaRegistrada(proceso.id_resumen, simulada=resultado.estado == "simulada"),),
        )

    # --- Interpretación con IA -----------------------------------------------------

    async def _interpretar(self, proceso: ProcesoInformacion, texto: str) -> _Interpretacion:
        faltantes = proceso.datos.faltantes()
        if proceso.etapa is EtapaInformacion.CONFIRMANDO:
            contexto = "Se le mostró el resumen de sus datos y se le pidió confirmar o corregir."
        elif proceso.etapa is EtapaInformacion.RECOPILANDO and not faltantes:
            contexto = "Se le preguntó qué dato quiere corregir."
        elif proceso.etapa is EtapaInformacion.RECOPILANDO:
            contexto = f"Se le pidieron estos datos: {_lista(proceso.datos.sin_pedir())}."
        else:
            contexto = "Se le preguntó de qué programa quiere recibir más información."
        system = (
            "Interpretás la respuesta de una persona que está pidiendo recibir por correo "
            f"más información (fechas, precios, etc.) de un programa de FLACSO Uruguay. {contexto}\n"
            "Elegí `accion`:\n"
            "- continuar: aporta datos, elige un programa o responde algo relacionado.\n"
            "- cancelar: ya no quiere recibir más información.\n"
            "- cambiar_programa: quiere información de otro programa.\n"
            "- otra_consulta: pregunta algo distinto, sin relación con este pedido.\n"
            "Completá solo lo que la persona escribió, tal cual; dejá vacío lo que no dijo. "
            "`programa` y `tipo` solo si nombra o elige un programa o un tipo. "
            "`nivel_academico` solo puede ser una de las opciones de la función. La profesión es "
            "opcional: si la persona no quiere informarla, dejala vacía. Si se le pidió el nivel y "
            "responde un oficio o profesión (docente, psicóloga), va en `profesion`, no en `nivel_academico`. "
            "Si dice «no» o «no está bien» sin cancelar, es `continuar` sin datos. "
            "Llamá a la función; no respondas con texto."
        )
        reply = await self._llm.generate(
            [Message(role="user", text=texto)], system, [self._spec], forzar_herramienta=_HERRAMIENTA
        )
        for call in reply.tool_calls:
            try:
                return _Interpretacion.model_validate(call.args)
            except ValidationError:
                break
        return _Interpretacion(accion="continuar")
