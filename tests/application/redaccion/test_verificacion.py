from datetime import date

import pytest

from asistente.application.verificacion import LARGO_MAXIMO, motivo_rechazo

HOY = date(2026, 11, 1)
DATOS = (
    "Diploma en Género. Inicio: 7 de abril de 2027. Duración: 120 horas. "
    "Más información: https://flacso.edu.uy/diploma-genero/ o inscripciones@flacso.edu.uy."
)


@pytest.mark.parametrize(
    "texto",
    [
        "El diploma empieza el 7 de abril de 2027 y dura 120 horas.",
        "Puede ver más en https://flacso.edu.uy/diploma-genero/.",
        "Escriba a Inscripciones@flacso.edu.uy y le responden.",
        "Hoy, 01/11/2026, la inscripción sigue abierta.",
        "Puede pedir información sobre los aranceles por correo.",
        "Las formas de pago se explican en https://flacso.edu.uy/formas-de-pago/",  # fija, aunque no esté en los datos
    ],
)
def test_acepta_lo_que_sale_de_los_datos(texto):
    assert motivo_rechazo(texto, DATOS, HOY) is None


@pytest.mark.parametrize(
    ("texto", "motivo"),
    [
        ("", "vacia"),
        ("   ", "vacia"),
        ("x" * (LARGO_MAXIMO + 1), "largo"),
        ("Cuesta $ 12.000.", "monto"),
        ("Son 500 dólares.", "monto"),
        ("La matrícula es de 120 por mes.", "monto"),
        ("Vea https://otro-sitio.com/diploma", "enlace"),
        ("Vea https://flacso.edu.uy/otra-pagina/", "enlace"),
        ("Escriba a secretaria@flacso.edu.uy.", "correo"),
        ("Empieza el 8 de abril.", "cifra"),
        ("Son 3 módulos.", "cifra"),
        ("Llame al 2401 2345.", "cifra"),
    ],
)
def test_rechaza_lo_que_no_esta_en_los_datos(texto, motivo):
    assert motivo_rechazo(texto, DATOS, HOY) == motivo
