"""Contrato real de WordPress para correos y booleanos en ofertas y seminarios."""

import pytest

from asistente.infrastructure.wordpress import texto
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository


class Api:
    def __init__(self, respuestas: dict[str, object]) -> None:
        self._respuestas = respuestas

    async def get_json(self, path: str, params: dict | None = None) -> object:
        return self._respuestas.get(path)


def test_normaliza_correo():
    assert texto.correo(["davia@flacso.edu.uy"]) == "davia@flacso.edu.uy"
    assert texto.correo(["a@flacso.edu.uy", "b@flacso.edu.uy", "a@flacso.edu.uy"]) == (
        "a@flacso.edu.uy, b@flacso.edu.uy"
    )
    assert texto.correo("a@flacso.edu.uy; b@flacso.edu.uy,  a@flacso.edu.uy ") == (
        "a@flacso.edu.uy, b@flacso.edu.uy"
    )
    assert texto.correo(["", "  "]) == ""
    assert texto.correo(None) == ""
    assert texto.correo("") == ""


@pytest.mark.parametrize(
    "valor",
    [True, 1, "1", "true", "TRUE", " True ", "si", "sí", "SÍ", "yes", "on"],
)
def test_booleano_verdadero(valor):
    assert texto.booleano(valor) is True


@pytest.mark.parametrize(
    "valor",
    [False, None, "", "   ", 0, "0", "false", "FALSE", "no", "off", "2", "otro", []],
)
def test_booleano_falso(valor):
    assert texto.booleano(valor) is False


async def test_oferta_normaliza_correo_en_lista_y_booleanos():
    api = Api(
        {
            "/wp-json/flacso/v1/catalogo": {"items": []},
            "/wp-json/flacso/v1/ofertas/10": {
                "id": 10,
                "nombre": "Maestría en Educación",
                "tipo": "maestria",
                "estado_publicacion": "publish",
                "correo_oferta": ["davia@flacso.edu.uy"],
                "reconocido_mec": "",
            },
            "/wp-json/flacso/v1/cohortes": [
                {
                    "id": 100,
                    "numero": "1",
                    "estado": "planificada",
                    "estado_publicacion": "publish",
                    "preinscripcion": {"abierta": "0", "url": "https://flacso.edu.uy/pre"},
                },
                {
                    "id": 101,
                    "numero": "2",
                    "estado": "planificada",
                    "estado_publicacion": "publish",
                    "preinscripcion": {"abierta": "true", "url": "https://flacso.edu.uy/pre2"},
                },
            ],
        }
    )
    oferta = await WordPressProgramasRepository(api).obtener_oferta(10)  # type: ignore[arg-type]
    assert oferta is not None
    assert oferta.correo == "davia@flacso.edu.uy"
    assert "[" not in oferta.correo and "'" not in oferta.correo
    assert oferta.reconocido_mec is False
    assert oferta.cohortes[0].preinscripcion_abierta is False
    assert oferta.cohortes[1].preinscripcion_abierta is True


async def test_seminario_normaliza_varios_correos_sin_correo_y_booleanos():
    api = Api(
        {
            "/wp-json/flacso/v1/seminarios/20": {
                "id": 20,
                "nombre": "Seminario de Género",
                "estado_publicacion": "publish",
                "correo_seminario": ["uno@flacso.edu.uy", "dos@flacso.edu.uy"],
                "acredita_maestria": "1",
                "acredita_doctorado": "false",
            },
            "/wp-json/flacso/v1/seminarios/21": {
                "id": 21,
                "nombre": "Seminario sin correo",
                "estado_publicacion": "publish",
                "correo_seminario": [],
                "acredita_maestria": "",
                "acredita_doctorado": True,
            },
            "/wp-json/flacso/v1/ediciones": [
                {
                    "id": 200,
                    "nombre": "Edición 1",
                    "estado": "planificada",
                    "estado_publicacion": "publish",
                    "preinscripcion": {"abierta": "false", "url": ""},
                }
            ],
        }
    )
    repo = WordPressProgramasRepository(api)  # type: ignore[arg-type]

    sem_con = await repo.obtener_seminario(20)
    assert sem_con is not None
    assert sem_con.correo == "uno@flacso.edu.uy, dos@flacso.edu.uy"
    assert sem_con.acredita_maestria is True
    assert sem_con.acredita_doctorado is False
    assert sem_con.ediciones[0].preinscripcion_abierta is False

    sem_sin = await repo.obtener_seminario(21)
    assert sem_sin is not None
    assert sem_sin.correo == ""
    assert sem_sin.acredita_maestria is False
    assert sem_sin.acredita_doctorado is True
