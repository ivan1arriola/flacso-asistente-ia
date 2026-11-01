from pydantic import BaseModel, Field

from asistente.application.tools.base import Resultado, Tool
from asistente.application.use_cases.eventos import ListarEventos


class ListarEventosTool(Tool):
    name = "listar_eventos"
    description = (
        "Lista charlas y eventos de FLACSO Uruguay con fecha, modalidad, lugar y enlace. "
        "Por defecto solo los próximos, ordenados por fecha."
    )

    class Input(BaseModel):
        consulta: str = Field(default="", description="Tema o título a buscar (opcional).")
        solo_proximos: bool = Field(default=True, description="False incluye eventos pasados.")

    def __init__(self, caso_de_uso: ListarEventos) -> None:
        self._listar = caso_de_uso

    async def run(self, args: Input) -> Resultado:
        eventos = await self._listar.ejecutar(args.consulta, args.solo_proximos)
        return Resultado(
            {
                "total": len(eventos),
                "eventos": [
                    {
                        "titulo": e.titulo,
                        "inicio": e.inicio.isoformat() if e.inicio else None,
                        "modalidad": e.modalidad,
                        "duracion_minutos": e.duracion_minutos,
                        "lugar": e.lugar or None,
                        "direccion": e.direccion or None,
                        "enlace": e.url or None,
                    }
                    for e in eventos
                ],
            }
        )
