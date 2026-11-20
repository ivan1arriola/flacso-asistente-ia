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


def test_reconoce_el_titulo_de_un_seminario():
    seminario = ResumenPrograma(3, 'Políticas de inclusión educativa', 'seminario', Categoria.SEMINARIO, '')
    assert clasificar_publicacion('Inscripciones: Políticas de inclusión educativa', [seminario]) == [seminario]


async def test_comentario_generico_usa_programa_clasificado():
    class Agente:
        llamada = None
        async def abrir(self, mensaje, nombre, args, *, preparar=None):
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


async def test_ambiguedad_de_palabras_no_se_resuelve_por_el_epigrafe():
    from asistente.domain.comentarios import Disparador

    class Agente:
        async def registrar_apertura(self, mensaje, respuesta, *, preparar=None):
            self.respuesta = respuesta
        async def abrir(self, *args):
            raise AssertionError('No debe elegir un programa ante dos destinos explícitos')

    class Disparadores:
        async def activos(self):
            return [Disparador('a', ('género',), 'ficha_programa', {'programa': 'A'}),
                    Disparador('b', ('infancias',), 'ficha_programa', {'programa': 'B'})]

    async def clasificar(publicacion_id):
        return ['Maestría en Género']

    atencion = await AtenderComentario(Agente(), Disparadores(), clasificar).ejecutar(
        Comentario('c', '123', 'ig:u', 'u', 'género infancias'))
    assert 'cuál' in atencion.privado.texto.lower() or 'qué' in atencion.privado.texto.lower()
