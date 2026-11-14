from asistente.application.clasificacion_publicaciones import clasificar_publicacion
from asistente.domain.programas import Categoria, ResumenPrograma
from asistente.application.comentarios import AtenderComentario, Comentario
from asistente.application.respuesta import Respuesta


def test_reconoce_titulos_y_siglas_sin_inferir_por_temas():
    programas = [
        ResumenPrograma(1, 'Maestría en Educación, Sociedad y Política', 'maestria', Categoria.OFERTA, '', 'MESYP'),
        ResumenPrograma(2, 'Maestría en Género', 'maestria', Categoria.OFERTA, '', 'MG'),
    ]
    assert [p.id for p in clasificar_publicacion('Conocé MESYP y la Maestría en Género', programas)] == [1, 2]
    assert clasificar_publicacion('Estudiar educación y género', programas) == []
    assert clasificar_publicacion('imaginemos el futuro', programas) == []


async def test_comentario_generico_usa_programa_clasificado():
    class Agente:
        llamada = None
        async def abrir(self, mensaje, nombre, args):
            self.llamada = (nombre, args)
            return Respuesta('Información oficial')
    class Disparadores:
        async def activos(self): return []
    async def clasificar(publicacion_id): return ['Maestría en Género']
    agente = Agente()
    atender = AtenderComentario(agente, Disparadores(), clasificar)
    respuesta = await atender.ejecutar(Comentario('c', '123', 'ig:u', 'u', 'info'))
    assert agente.llamada == ('ficha_programa', {'programa': 'Maestría en Género'})
    assert 'Información oficial' in respuesta.privado.texto

