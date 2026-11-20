from datetime import date
from asistente.application.respuestas.programas import PlantillaBuscarProgramas, PlantillaFichaPrograma
from asistente.application.respuestas.base import Contexto
from asistente.application.use_cases.programas import BuscarProgramas, ObtenerPrograma, ResolverPrograma
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Convocatoria, ResumenPrograma


async def test_buscar_virtual_filtra_por_modalidad_de_la_convocatoria():
    class Repo:
        async def listar(self):
            return [ResumenPrograma(1, 'Maestría A', 'maestria', Categoria.OFERTA, ''),
                    ResumenPrograma(2, 'Maestría B', 'maestria', Categoria.OFERTA, '')]
        async def convocatorias(self):
            return [Convocatoria(Categoria.OFERTA, i, '', date(2027, 4, 1), None, 'planificada', modalidad, True, False, '')
                    for i, modalidad in ((1, 'Virtual'), (2, 'Presencial'))]
    hoy = date(2026, 11, 13)
    repo = Repo()
    buscar = BuscarProgramas(repo)
    ficha = PlantillaFichaPrograma(ResolverPrograma(buscar), ObtenerPrograma(repo, lambda: hoy), "")
    plantilla = PlantillaBuscarProgramas(buscar, ficha, "")
    contexto = Contexto(EstadoConversacion(), 'c', 'u', hoy)
    salida = await plantilla.ejecutar(plantilla.Params(modalidad='virtual'), contexto)
    assert [o.titulo for o in salida.opciones] == ['Maestría A']

