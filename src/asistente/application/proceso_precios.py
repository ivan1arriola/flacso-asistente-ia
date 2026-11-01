"""Proceso «pedir precios»: recopila los datos del formulario y registra la consulta.

El modelo interpreta lo que escribe la persona (extrae datos, entiende un «sí» o un
«mejor no») y redacta las respuestas. El código decide: valida cada dato, lleva la
etapa y es el único que dispara el registro, solo después de una confirmación.
El registro no es una herramienta del modelo.
"""

from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel, ValidationError

from asistente.application.intenciones import BUSQUEDA
from asistente.application.llm import Message, ToolSpec
from asistente.application.ports import LLMClient
from asistente.application.respuesta import Opcion
from asistente.application.use_cases.consultas import RegistrarConsultaPrecios
from asistente.domain.consulta_precios import (
    CAMPOS,
    ETIQUETAS,
    NIVELES,
    DatosContacto,
    EtapaPrecios,
    ProcesoPrecios,
    aplicar,
    enlace_de_carta,
)
from asistente.domain.conversacion import EstadoConversacion, EventoConversacion, ProgramaConsultado

_HERRAMIENTA = "actualizar_consulta"

_OPCIONES_CONFIRMAR = (
    Opcion("Sí, enviar", "Sí, confirmo el envío"),
    Opcion("Corregir un dato", "Quiero corregir un dato"),
    Opcion("Cancelar", "Cancelar, no quiero recibir los valores"),
)
_CORTOS_NIVEL = ("Universitario", "Terciario", "Estudiante", "Sin terciaria")
_OPCIONES_NIVEL = tuple(
    Opcion(nivel, nivel, corto=corto) for nivel, corto in zip(NIVELES, _CORTOS_NIVEL, strict=True)
)


class _Interpretacion(BaseModel):
    accion: Literal["continuar", "confirmar", "cancelar", "cambiar_programa", "otra_consulta"]
    nombre: str = ""
    apellido: str = ""
    correo: str = ""
    pais: str = ""
    profesion: str = ""
    nivel_academico: str = ""


@dataclass(frozen=True)
class Paso:
    """Qué le toca hacer al agente después de interpretar el mensaje."""

    proceso: ProcesoPrecios | None
    directiva: str = ""
    herramientas: frozenset[str] = frozenset()
    # El contenido de la persona y del resumen lleva datos personales: no va al historial.
    redactar: bool = False
    # La persona preguntó otra cosa: la atiende el enrutador normal y el proceso sigue abierto.
    delegar: bool = False
    opciones: tuple[Opcion, ...] = ()
    # Se agrega al final de la respuesta tal cual (el modelo no toca las URL).
    anexo: str = ""


def _lista(campos: list[str]) -> str:
    return ", ".join(ETIQUETAS[c] for c in campos)


class ProcesoPreciosFlow:
    def __init__(self, llm: LLMClient, registrar: RegistrarConsultaPrecios) -> None:
        self._llm = llm
        self._registrar = registrar
        self._spec = ToolSpec(
            name=_HERRAMIENTA,
            description="Registra qué quiere hacer la persona y los datos que aportó.",
            parameters=_Interpretacion.model_json_schema(),
        )

    # --- Entrada ---------------------------------------------------------------

    def iniciar(self, estado: EstadoConversacion) -> Paso:
        """La persona pidió precios. Si hay un programa en foco se parte de ese."""
        datos = estado.precios.datos if estado.precios else DatosContacto()
        if estado.foco:
            return self._pedir_datos(ProcesoPrecios(EtapaPrecios.RECOPILANDO, datos, estado.foco), intro=True)
        return self._elegir_programa(datos)

    async def continuar(
        self, estado: EstadoConversacion, texto: str, canal: str, usuario: str
    ) -> Paso:
        proceso = estado.precios
        assert proceso is not None
        interpretacion = await self._interpretar(proceso, texto)
        accion = interpretacion.accion

        if accion == "otra_consulta":
            return Paso(proceso, delegar=True)
        if accion == "cancelar":
            return Paso(
                None,
                "La persona decidió no recibir los valores. Confirmá que no se envió ni "
                "se guardó nada y ofrecé seguir ayudando.",
                redactar=True,
            )
        if accion == "cambiar_programa":
            return self._elegir_programa(proceso.datos)

        nuevos = {c: getattr(interpretacion, c) for c in CAMPOS}
        datos, rechazados = aplicar(proceso.datos, nuevos)
        sin_cambios = datos == proceso.datos and not rechazados
        proceso = replace(proceso, datos=datos)

        if proceso.etapa is EtapaPrecios.CONFIRMANDO and accion == "continuar" and sin_cambios:
            return Paso(
                proceso,
                "La persona no aceptó el resumen. Preguntale qué dato quiere corregir, sin "
                "repetir el resumen.",
                redactar=True,
            )

        if proceso.etapa is EtapaPrecios.ELIGIENDO_PROGRAMA:
            return self._elegir_programa(datos, redactar=any(nuevos.values()))
        if accion == "confirmar" and proceso.etapa is EtapaPrecios.CONFIRMANDO and not datos.faltantes():
            return await self._enviar(proceso, canal, usuario)
        return self._pedir_datos(proceso, rechazados=rechazados)

    def tras_herramientas(
        self, estado: EstadoConversacion, eventos: list[EventoConversacion]
    ) -> ProcesoPrecios | None:
        """Si se estaba eligiendo programa y el modelo lo fijó, pasa a recopilar datos."""
        proceso = estado.precios
        if proceso is None or proceso.etapa is not EtapaPrecios.ELIGIENDO_PROGRAMA:
            return proceso
        consultados = [e for e in eventos if isinstance(e, ProgramaConsultado)]
        if not consultados:
            return proceso
        return replace(proceso, etapa=EtapaPrecios.RECOPILANDO, programa=consultados[-1].foco)

    # --- Pasos -----------------------------------------------------------------

    def _elegir_programa(self, datos: DatosContacto, redactar: bool = False) -> Paso:
        proceso = ProcesoPrecios(EtapaPrecios.ELIGIENDO_PROGRAMA, datos)
        faltan = _lista(datos.faltantes() or ["nombre"])
        return Paso(
            proceso,
            "La persona quiere recibir por correo los valores de un programa; los valores "
            "NO se informan en el chat. En este turno SOLO hay que identificar el programa: "
            "no pidas datos personales todavía. Usá buscar_programas con lo que escribió "
            "(tema o nombre; si el mensaje trae un título entre «», usá ese título). Si la "
            "herramienta devuelve varias propuestas, se muestran como lista: escribí una línea "
            "pidiendo que elija, sin enumerarlas. Si queda UNA sola clara, llamá "
            "obtener_programa para fijarla y recién entonces, en el mismo mensaje, nombrala "
            f"(sin describirla) y pedí estos datos: {faltan}. Si no hay coincidencias, pedí "
            "otro nombre o tema.",
            BUSQUEDA,
            redactar=redactar,
        )

    def _pedir_datos(
        self, proceso: ProcesoPrecios, rechazados: list[str] | None = None, intro: bool = False
    ) -> Paso:
        programa = proceso.programa
        assert programa is not None
        faltantes = proceso.datos.faltantes()
        if not faltantes:
            resumen = "\n".join(
                f"- {ETIQUETAS[c].capitalize()}: {getattr(proceso.datos, c)}" for c in CAMPOS
            )
            proceso = replace(proceso, etapa=EtapaPrecios.CONFIRMANDO)
            return Paso(
                proceso,
                f"Mostrá este resumen para el envío de los valores de «{programa.nombre}» y "
                "pedí que confirmen con un «sí» o que digan qué corregir. Copiá los datos "
                f"exactamente como están:\n{resumen}",
                redactar=True,
                opciones=_OPCIONES_CONFIRMAR,
            )
        proceso = replace(proceso, etapa=EtapaPrecios.RECOPILANDO)
        partes = [
            f"Se están pidiendo los valores de «{programa.nombre}», que se envían por correo "
            "(no los des en el chat).",
            f"Faltan estos datos: {_lista(faltantes)}. Pedilos juntos, en una lista corta.",
        ]
        if "nivel_academico" in faltantes:
            partes.append("Opciones de nivel académico: " + "; ".join(NIVELES) + ".")
        if intro:
            partes.append(
                f"Empezá nombrando el programa («{programa.nombre}») para que pueda corregirlo "
                "si no es ese."
            )
        if rechazados:
            partes.append(
                f"No sirvieron estos datos, explicá brevemente cómo deben ser: {_lista(rechazados)}."
            )
        opciones = _OPCIONES_NIVEL if faltantes == ["nivel_academico"] else ()
        return Paso(proceso, " ".join(partes), redactar=True, opciones=opciones)

    async def _enviar(self, proceso: ProcesoPrecios, canal: str, usuario: str) -> Paso:
        resultado = await self._registrar.ejecutar(proceso, canal, usuario)
        nombre = proceso.programa.nombre if proceso.programa else ""
        carta = enlace_de_carta(proceso.programa, canal) if proceso.programa else ""
        sobre_la_carta = (
            " Debajo se agrega el enlace a la carta del programa: no escribas ni inventes enlaces."
            if carta
            else ""
        )
        anexo = f"Carta del programa: {carta}" if carta else ""
        enlace = (Opcion("Ver carta", url=carta),) if carta else ()
        correo = proceso.datos.correo
        match resultado.estado:
            case "registrada":
                return Paso(
                    None,
                    f"La consulta por «{nombre}» quedó registrada. Decile que va a recibir los "
                    f"valores por correo en {correo}, que revise también la carpeta de spam y "
                    "que, si no llega, escriba a Inscripciones. No prometas un horario."
                    + sobre_la_carta,
                    redactar=True,
                    opciones=enlace,
                    anexo=anexo,
                )
            case "duplicada":
                return Paso(
                    None,
                    f"Ya existía una consulta con estos datos por «{nombre}», así que no se "
                    f"duplicó. Los valores llegan (o llegaron) a {correo}; que revise el spam."
                    + sobre_la_carta,
                    redactar=True,
                    opciones=enlace,
                    anexo=anexo,
                )
            case "simulada":
                return Paso(
                    None,
                    "MODO PRUEBA: no se registró ninguna consulta ni se envió ningún correo. "
                    "Decilo con claridad, y que en producción se enviaría a "
                    f"{correo} por «{nombre}»." + sobre_la_carta,
                    redactar=True,
                    opciones=enlace,
                    anexo=anexo,
                )
            case "rechazada":
                return Paso(
                    proceso,
                    "El sitio no aceptó los datos. No digas que se envió. Pedí que revise el "
                    "correo y el resto de los datos y que vuelva a confirmar.",
                    redactar=True,
                )
            case _:
                return Paso(
                    proceso,
                    "No se pudo registrar la consulta en este momento. No digas que se envió. "
                    "Ofrecé reintentar diciendo «sí» de nuevo en un rato, o escribir a "
                    "Inscripciones.",
                    redactar=True,
                )

    # --- Interpretación con IA -----------------------------------------------------

    async def _interpretar(self, proceso: ProcesoPrecios, texto: str) -> _Interpretacion:
        faltantes = proceso.datos.faltantes()
        if proceso.etapa is EtapaPrecios.CONFIRMANDO:
            contexto = "Se le mostró el resumen de sus datos y se le pidió confirmar o corregir."
        elif proceso.etapa is EtapaPrecios.RECOPILANDO:
            contexto = f"Se le pidieron estos datos: {_lista(faltantes)}."
        else:
            contexto = "Se le preguntó de qué programa quiere recibir los valores."
        system = (
            "Interpretás la respuesta de una persona que está pidiendo recibir por correo "
            f"los valores de un programa de FLACSO Uruguay. {contexto}\n"
            "Elegí `accion`:\n"
            "- continuar: aporta datos, elige un programa o responde algo relacionado.\n"
            "- confirmar: acepta enviar (solo si se le mostró el resumen).\n"
            "- cancelar: ya no quiere recibir los valores.\n"
            "- cambiar_programa: quiere los valores de otro programa.\n"
            "- otra_consulta: pregunta algo distinto, sin relación con este pedido.\n"
            "Completá solo los datos que la persona escribió, tal cual; dejá vacío lo que no "
            "dijo. `nivel_academico` debe ser exactamente una de: " + "; ".join(NIVELES) + ". "
            "Si dice «no» o «no está bien» sin cancelar, es `continuar` sin datos. "
            "Llamá a la herramienta; no respondas con texto."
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
