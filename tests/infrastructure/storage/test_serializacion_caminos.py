"""Caminos de serialización de la sesión: pedido de información, foco e historiales viejos."""

from asistente.application.ports import Sesion
from asistente.domain.consulta_informacion import (
    DatosContacto,
    EtapaInformacion,
    ProcesoInformacion,
)
from asistente.domain.conversacion import EstadoConversacion, Etapa, Foco
from asistente.domain.programas import Categoria
from asistente.infrastructure.storage.serialization import a_dict, desde_dict


def _con_pedido(datos: DatosContacto) -> Sesion:
    pedido = ProcesoInformacion(
        EtapaInformacion.CONFIRMANDO, datos, Foco(Categoria.OFERTA, 7, "Maestría X"), "género",
        registro_incierto=True, confirmacion_expirada=True, id_resumen="resumen-de-prueba",
    )
    return Sesion(estado=EstadoConversacion(Etapa.EN_PROGRAMA, informacion=pedido))


def test_pedido_de_informacion_vuelve_igual():
    sesion = _con_pedido(DatosContacto("Lucía", "Pérez", "l@x.org"))
    assert desde_dict(a_dict(sesion)).estado.informacion == sesion.estado.informacion


def test_pedido_guardado_con_pais_profesion_y_nivel_los_descarta():
    data = a_dict(_con_pedido(DatosContacto("Lucía", "Pérez", "l@x.org")))
    data["estado"]["informacion"]["datos"].update(
        pais="Chile", profesion="Psicóloga", nivel_academico="Título universitario"
    )
    assert desde_dict(data).estado.informacion.datos == DatosContacto("Lucía", "Pérez", "l@x.org")


def test_foco_de_formato_anterior_sin_url_ni_inscripcion_usa_valores_por_defecto():
    data = a_dict(Sesion(estado=EstadoConversacion(Etapa.EN_PROGRAMA, Foco(Categoria.OFERTA, 1, "X"))))
    del data["estado"]["foco"]["url"], data["estado"]["foco"]["inscripcion_abierta"]
    foco = desde_dict(data).estado.foco
    assert (foco.url, foco.inscripcion_abierta) == ("", False)


def test_pedido_guardado_bajo_la_clave_anterior_precios_se_recupera():
    data = a_dict(_con_pedido(DatosContacto(nombre="Lucía")))
    data["estado"]["precios"] = data["estado"].pop("informacion")
    assert desde_dict(data).estado.informacion.datos.nombre == "Lucía"


def test_registro_reciente_vuelve_igual_y_una_sesion_vieja_sin_la_clave_se_lee():
    sesion = Sesion(estado=EstadoConversacion(registro_reciente="abc123", registro_simulado=True))
    datos = a_dict(sesion)
    assert desde_dict(datos).estado.registro_reciente == "abc123"
    assert desde_dict(datos).estado.registro_simulado
    del datos["estado"]["registro_simulado"]
    assert not desde_dict(datos).estado.registro_simulado
    del datos["estado"]["registro_reciente"]
    assert desde_dict(datos).estado.registro_reciente == ""
