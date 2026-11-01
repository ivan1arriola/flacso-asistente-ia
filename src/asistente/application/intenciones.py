"""Detección de intención con IA entre un conjunto cerrado, y qué puede hacer cada una."""

from dataclasses import dataclass

from asistente.application.heuristicas import es_trivial
from asistente.application.llm import Message, ToolSpec
from asistente.application.ports import LLMClient
from asistente.application.respuesta import Opcion
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.intenciones import Intencion

BUSQUEDA = frozenset({"buscar_programas", "obtener_programa"})

# Menú del primer contacto: respuestas rápidas que equivalen a escribir la consulta.
MENU_INICIAL = (
    Opcion("Ver posgrados", "Quiero ver los posgrados disponibles", corto="Ver posgrados"),
    Opcion("Qué abre pronto", "¿Qué posgrados y seminarios abren pronto?", corto="Qué abre pronto"),
    Opcion("Eventos", "¿Qué eventos hay?"),
    Opcion("Recibir valores", "Quiero recibir los valores de un programa", corto="Recibir valores"),
)


@dataclass(frozen=True)
class Ruta:
    """Qué herramientas puede usar el modelo y qué debe hacer en ese turno."""

    herramientas: frozenset[str]
    directiva: str


RUTAS: dict[Intencion, Ruta] = {
    Intencion.SALUDO: Ruta(
        frozenset(),
        "Respondé en una o dos oraciones cortas, sin listas. Si es un saludo, saludá y "
        "preguntá en qué podés ayudar (podés nombrar de pasada posgrados, eventos o costos). "
        "Si es un agradecimiento o una despedida, respondé en una línea.",
    ),
    Intencion.BUSCAR_PROGRAMAS: Ruta(
        frozenset({"buscar_programas", "buscar_convocatorias"}),
        "Si pregunta por un tema o nombre, usá buscar_programas; si pregunta por fechas, "
        "meses o «qué abre/empieza», usá buscar_convocatorias con el rango de fechas "
        "(calculalo con la fecha de hoy). Antes de listar hay que saber si busca maestrías, "
        "diplomas, diplomados, especializaciones o seminarios: si no lo dijo, pasá tipo "
        "'cualquiera' y la herramienta se lo pregunta. Las coincidencias se muestran como "
        "lista debajo: escribí solo una línea introductoria, sin enumerarlas ni poner enlaces.",
    ),
    Intencion.DETALLE_PROGRAMA: Ruta(
        BUSQUEDA,
        "Identificá el programa (buscar_programas) y pedí su ficha (obtener_programa). "
        "Si hay varias coincidencias, preguntá cuál. Respondé solo lo que preguntó.",
    ),
    Intencion.EVENTOS: Ruta(
        frozenset({"listar_eventos"}),
        "Consultá los eventos con listar_eventos y contá los que correspondan.",
    ),
    Intencion.PREGUNTAS_FRECUENTES: Ruta(
        frozenset({"buscar_preguntas_frecuentes"}),
        "Buscá la respuesta en las preguntas frecuentes y respondé con ella.",
    ),
    Intencion.CONVENIOS: Ruta(
        frozenset({"listar_convenios"}),
        "Consultá los convenios con listar_convenios. Informá que existen; no calcules "
        "descuentos ni digas que la persona califica.",
    ),
    Intencion.CONTACTO: Ruta(
        frozenset({"datos_de_contacto"}),
        "Dale el correo de contacto con datos_de_contacto (el del programa si hay uno "
        "en foco). No afirmes que avisaste ni reenviaste nada al equipo.",
    ),
    Intencion.FUERA_DE_ALCANCE: Ruta(
        frozenset(),
        "Explicá con amabilidad que solo podés ayudar con consultas de FLACSO Uruguay "
        "y ofrecé lo que sí podés hacer.",
    ),
}

_DESCRIPCIONES = {
    Intencion.SALUDO: "saludo, agradecimiento, despedida o mensaje sin pedido concreto",
    Intencion.BUSCAR_PROGRAMAS: (
        "explorar qué posgrados o seminarios hay, por tema, tipo o fecha "
        "(«qué abre en noviembre», «qué empieza pronto»)"
    ),
    Intencion.DETALLE_PROGRAMA: (
        "datos de un programa concreto: requisitos, modalidad, duración, fechas, "
        "inscripción, contenidos, reconocimiento"
    ),
    Intencion.EVENTOS: "charlas, eventos, actividades abiertas",
    Intencion.PREGUNTAS_FRECUENTES: "dudas generales de la institución (trámites, funcionamiento)",
    Intencion.CONVENIOS: "convenios, descuentos, becas por convenio",
    Intencion.CONTACTO: "pide un correo o hablar con una persona del equipo",
    Intencion.PRECIOS: (
        "costos, aranceles, valores, cuotas, matrícula o «cuánto sale» de un programa"
    ),
    Intencion.FUERA_DE_ALCANCE: "nada de lo anterior (otro tema, o no se entiende)",
}

_HERRAMIENTA = "clasificar_intencion"


class ClasificadorIntencion:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm
        self._spec = ToolSpec(
            name=_HERRAMIENTA,
            description="Registra la intención detectada en el último mensaje de la persona.",
            parameters={
                "type": "object",
                "properties": {"intencion": {"type": "string", "enum": [i.value for i in Intencion]}},
                "required": ["intencion"],
            },
        )

    async def clasificar(self, history: list[Message], estado: EstadoConversacion) -> Intencion:
        """Puede lanzar si el proveedor falla; el agente lo traduce a la respuesta alternativa."""
        if history and history[-1].role == "user" and es_trivial(history[-1].text):
            return Intencion.SALUDO  # sin gastar un pedido al modelo
        lista = "\n".join(f"- {i.value}: {d}" for i, d in _DESCRIPCIONES.items())
        foco = f"Programa en foco: «{estado.foco.nombre}»." if estado.foco else ""
        system = (
            "Clasificás el ÚLTIMO mensaje de la persona en exactamente una intención, "
            "teniendo en cuenta los mensajes anteriores. Intenciones posibles:\n"
            f"{lista}\n{foco}\n"
            "Si pregunta por costos o valores de cualquier programa, es «precios» aunque "
            "también pida otra cosa. Llamá a la herramienta; no respondas con texto."
        )
        reply = await self._llm.generate(
            _solo_texto(history), system, [self._spec], forzar_herramienta=_HERRAMIENTA
        )
        for call in reply.tool_calls:
            try:
                return Intencion(call.args.get("intencion"))
            except ValueError:
                break
        return Intencion.FUERA_DE_ALCANCE


def _solo_texto(history: list[Message], ultimos: int = 6) -> list[Message]:
    """Los últimos turnos con texto, sin herramientas: alcanza para entender el contexto."""
    turnos = [Message(role=m.role, text=m.text) for m in history if m.text and m.role != "tool"]
    turnos = turnos[-ultimos:]
    while turnos and turnos[0].role != "user":
        turnos = turnos[1:]
    return turnos
