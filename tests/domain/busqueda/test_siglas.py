"""Búsqueda y resolución por abreviaciones oficiales, alias verificados y siglas derivadas."""

import pytest
from helpers import (
    CORREO,
    RepoProgramas,
    ScriptLLM,
    armar,
    con_foco,
    elegir,
    mensaje,
    oferta,
    resumen,
    seminario,
)

from asistente.application.messages import IncomingMessage
from asistente.application.use_cases.programas import BuscarProgramas, ResolverPrograma
from asistente.domain.ports import FuenteNoDisponible
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository


def _repo_medutic() -> RepoProgramas:
    return RepoProgramas(
        catalogo=[
            resumen(
                24160,
                "Maestría en Educación, Innovación y Tecnologías",
                "maestria",
                url="https://flacso.edu.uy/formacion/maestrias/maestria-educacion-innovacion-tecnologias/",
                abreviacion="MEDUTIC",
            ),
            resumen(
                24161,
                "Maestría en Educación, Sociedad y Política",
                "maestria",
                abreviacion="MESYP",
            ),
            resumen(
                24171,
                "Diploma en Género",
                "diploma",
                abreviacion="DG",
            ),
        ],
        ofertas=[
            oferta(
                24160,
                "Maestría en Educación, Innovación y Tecnologías",
                "maestria",
                abreviacion="MEDUTIC",
                correo="medutic@flacso.edu.uy",
            ),
            oferta(
                24161,
                "Maestría en Educación, Sociedad y Política",
                "maestria",
                abreviacion="MESYP",
            ),
            oferta(24171, "Diploma en Género", "diploma", abreviacion="DG"),
        ],
    )


async def test_medutic_y_titulo_completo_identifican_el_mismo_id_canonico():
    repo = _repo_medutic()
    resolver = ResolverPrograma(BuscarProgramas(repo))

    por_titulo = await resolver.ejecutar("Maestría en Educación, Innovación y Tecnologías")
    por_mayusculas = await resolver.ejecutar("MEDUTIC")
    por_minusculas = await resolver.ejecutar("medutic")
    por_mixto = await resolver.ejecutar("  Medutic ")
    por_tipo_y_sigla = await resolver.ejecutar("maestría medutic")

    assert por_titulo.estado == "unico"
    assert por_titulo.programas[0].id == 24160
    for res in (por_mayusculas, por_minusculas, por_mixto, por_tipo_y_sigla):
        assert res.estado == "unico"
        assert res.programas[0].id == 24160
        assert res.programas[0].nombre == "Maestría en Educación, Innovación y Tecnologías"


async def test_sigla_derivada_meit_identifica_la_oferta_24160_sin_presentarse_como_oficial():
    repo = _repo_medutic()
    resolver = ResolverPrograma(BuscarProgramas(repo))

    res = await resolver.ejecutar("MEIT")
    assert res.estado == "unico"
    assert res.programas[0].id == 24160
    assert res.programas[0].abreviacion == "MEDUTIC"


async def test_ficha_contacto_y_pedir_informacion_resuelven_por_abreviacion_oficial():
    repo = _repo_medutic()
    llm = ScriptLLM(
        elegir("ficha_programa", programa="MEDUTIC"),
        elegir("contacto", programa="medutic"),
        elegir("pedir_informacion", programa="MEDUTIC"),
    )
    agente, store, _ = armar(llm, repo, correo=CORREO)

    ficha = await agente.responder(mensaje("quiero ver MEDUTIC"))
    assert ficha.texto.startswith("Maestría en Educación, Innovación y Tecnologías\nMaestría")
    assert (await store.load("consola:u1")).estado.foco.id == 24160

    contacto = await agente.responder(mensaje("correo de medutic"))
    assert contacto.texto == (
        "Para consultas sobre «Maestría en Educación, Innovación y Tecnologías» "
        "puede escribir a medutic@flacso.edu.uy."
    )

    info = await agente.responder(mensaje("precio de MEDUTIC"))
    assert "Para enviarle por correo la carta de «Maestría en Educación, Innovación y Tecnologías»" in info.texto


async def test_abreviacion_oficial_tiene_prioridad_sobre_sigla_derivada():
    repo = RepoProgramas(
        catalogo=[
            resumen(1, "Maestría en Educación, Innovación y Tecnologías", "maestria", abreviacion="MEDUTIC"),
            resumen(2, "Maestría Especial Internacional de Tecnología", "maestria", abreviacion="MEIT"),
        ]
    )
    resolver = ResolverPrograma(BuscarProgramas(repo))
    res = await resolver.ejecutar("MEIT")
    assert res.estado == "unico"
    assert res.programas[0].id == 2


async def test_alias_verificado_resuelve_al_id_canonico():
    repo = RepoProgramas(
        catalogo=[
            resumen(
                24160,
                "Maestría en Educación, Innovación y Tecnologías",
                "maestria",
                abreviacion="MEDUTIC",
                alias=("Maestría EDUTIC",),
            )
        ]
    )
    resolver = ResolverPrograma(BuscarProgramas(repo))
    res = await resolver.ejecutar("Maestría EDUTIC")
    assert res.estado == "unico" and res.programas[0].id == 24160


async def test_no_fusiona_diploma_y_diplomado_ante_sigla_o_alias_compartido():
    repo = RepoProgramas(
        catalogo=[
            resumen(
                101,
                "Diploma en Educación, Innovación y Tecnologías",
                "diploma",
                alias=("DEIT",),
            ),
            resumen(
                27681,
                "Diplomado de Especialización en Educación, Innovación y Tecnologías",
                "diplomado",
                abreviacion="DEIT",
            ),
        ],
        ofertas=[
            oferta(101, "Diploma en Educación, Innovación y Tecnologías", "diploma"),
            oferta(
                27681,
                "Diplomado de Especialización en Educación, Innovación y Tecnologías",
                "diplomado",
                abreviacion="DEIT",
            ),
        ],
    )
    # Si comparten la misma sigla derivada o alias entre un Diploma y un Diplomado:
    repo_derivada = RepoProgramas(
        catalogo=[
            resumen(101, "Diploma en Educación, Innovación y Tecnologías", "diploma"),
            resumen(102, "Diplomado en Educación, Innovación y Tecnologías", "diplomado"),
        ]
    )
    resolver = ResolverPrograma(BuscarProgramas(repo_derivada))

    sin_tipo = await resolver.ejecutar("DEIT")
    assert sin_tipo.estado == "varios_tipos"
    assert sin_tipo.cantidad_por_tipo == {"diploma": 1, "diplomado": 1}

    solo_diploma = await resolver.ejecutar("DEIT", tipo="diploma")
    assert solo_diploma.estado == "unico" and solo_diploma.programas[0].id == 101

    solo_diplomado = await resolver.ejecutar("DEIT", tipo="diplomado")
    assert solo_diplomado.estado == "unico" and solo_diplomado.programas[0].id == 102

    # También cuando el tipo viene escrito en la consulta: «diploma DEIT» vs «diplomado DEIT».
    assert (await resolver.ejecutar("diploma DEIT")).programas[0].id == 101
    assert (await resolver.ejecutar("diplomado DEIT")).programas[0].id == 102

    # Y «diploma DEIT» no coincide con una propuesta que solo existe como diplomado.
    solo_diplomado_repo = RepoProgramas(
        catalogo=[
            resumen(
                27681,
                "Diplomado de Especialización en Educación, Innovación y Tecnologías",
                "diplomado",
                abreviacion="DEIT",
            )
        ]
    )
    assert (await ResolverPrograma(BuscarProgramas(solo_diplomado_repo)).ejecutar("diploma DEIT")).estado == "ninguno"
    assert (await ResolverPrograma(BuscarProgramas(solo_diplomado_repo)).ejecutar("diplomado DEIT")).programas[0].id == 27681


async def test_diplomado_exacto_no_se_mezcla_con_diploma_aunque_compartan_tema():
    resolver = ResolverPrograma(BuscarProgramas(RepoProgramas([
        resumen(1, "Diploma en Mediación", "diploma"),
        resumen(2, "Diplomado en Mediación", "diplomado"),
    ])))
    for consulta, tipo in [("Diplomado en Mediación", None), ("Diplomado Mediación", "diplomado")]:
        resolucion = await resolver.ejecutar(consulta, tipo)
        assert resolucion.estado == "unico"
        assert [p.id for p in resolucion.programas] == [2]


async def test_busqueda_estricta_ignora_vacias_y_reintenta_sin_tipo_si_no_hay_resultados():
    buscar = BuscarProgramas(RepoProgramas([
        resumen(22, "Diploma en IA y Prácticas de Enseñanza", "diploma"),
    ]))
    estricta = await buscar.coincidencias("IA en la enseñanza", tipo="diploma", aproximar=False)
    assert [p.id for p in estricta.programas] == [22]
    sin_filtro = await buscar.coincidencias("IA en la enseñanza", tipo="diplomado")
    assert sin_filtro.aproximadas
    assert sin_filtro.programas == estricta.programas


@pytest.mark.parametrize("consulta,tema", [("posgrados de género", "Género"), ("cursos de educación", "Educación")])
async def test_consulta_de_catalogo_con_tema_encuentra_todos_los_tipos_sin_aproximar(consulta, tema):
    repo = RepoProgramas([
        resumen(1, f"Diploma en {tema} y Política", "diploma"),
        resumen(2, f"Maestría en {tema} y Salud", "maestria"),
        resumen(3, f"Diploma en {tema} y Trabajo", "diploma"),
        resumen(4, f"Maestría en {tema} y Sociedad", "maestria"),
    ])
    resolucion = await ResolverPrograma(BuscarProgramas(repo)).ejecutar(consulta, aproximar=False)
    assert resolucion.estado == "varios_tipos"
    assert [p.id for p in resolucion.programas] == [1, 2, 3, 4]


async def test_el_respaldo_prioriza_mas_coincidencias_y_reconoce_el_plural_en_es():
    resolver = ResolverPrograma(BuscarProgramas(RepoProgramas([
        resumen(1, "Diploma en Gestión Pública", "diploma"),
        resumen(2, "Diploma en Gestión Cultural", "diploma"),
    ])))
    resultado = await resolver.ejecutar("diplomatura en gestión y temas culturales")
    assert resultado.estado == "varios" and resultado.aproximadas
    assert [p.id for p in resultado.programas] == [2]


async def test_alias_ambiguo_del_mismo_tipo_pide_aclaracion_listando_opciones():
    repo = RepoProgramas(
        catalogo=[
            resumen(1, "Maestría en Gestión Educativa", "maestria", alias=("MGE",)),
            resumen(2, "Maestría en Gobierno y Estado", "maestria", alias=("MGE",)),
        ]
    )
    agente, _, _ = armar(ScriptLLM(elegir("ficha_programa", programa="MGE")), repo)
    r = await agente.responder(mensaje("info de MGE"))
    assert r.texto == "Encontramos 2 maestrías sobre «MGE». Elija una opción para ver su información:"
    assert [o.titulo for o in r.opciones] == [
        "Maestría en Gestión Educativa",
        "Maestría en Gobierno y Estado",
    ]


async def test_pedir_informacion_con_sigla_ambigua_entre_diploma_y_diplomado_pregunta_tipo_y_resuelve():
    repo = RepoProgramas(
        catalogo=[
            resumen(101, "Diploma en Educación, Innovación y Tecnologías", "diploma"),
            resumen(102, "Diplomado en Educación, Innovación y Tecnologías", "diplomado"),
        ],
        ofertas=[
            oferta(101, "Diploma en Educación, Innovación y Tecnologías", "diploma"),
            oferta(102, "Diplomado en Educación, Innovación y Tecnologías", "diplomado"),
        ],
    )
    llm = ScriptLLM(elegir("pedir_informacion", programa="DEIT"))
    agente, store, _ = armar(llm, repo)

    r1 = await agente.responder(mensaje("quiero costos de DEIT"))
    assert r1.texto == "Encontramos propuestas de más de un tipo. ¿Cuál le interesa?"
    assert [o.corto for o in r1.opciones] == ["Diplomas", "Diplomados"]

    r2 = await agente.responder(mensaje(r1.opciones[1].texto_al_elegir))
    assert "Para enviarle por correo la carta de «Diplomado en Educación, Innovación y Tecnologías»" in r2.texto
    assert (await store.load("consola:u1")).estado.foco.id == 102
    assert llm.cantidad == 1


async def test_sigla_historica_o_ausente_en_catalogo_no_genera_programa_ficticio():
    # DAVIA no está en este catálogo publicado: no debe inventarse ni resolverse.
    repo = _repo_medutic()
    agente, _, _ = armar(ScriptLLM(elegir("ficha_programa", programa="DAVIA")), repo)
    r = await agente.responder(mensaje("quiero info de DAVIA"))
    assert r.texto.startswith("No encontramos propuestas sobre «DAVIA».")
    assert [o.titulo for o in r.opciones] == ["Escribir a Inscripciones"]


async def test_wordpress_programas_repository_enriquece_abreviaciones_solo_de_ofertas_publicadas():
    class ApiFalsa:
        async def get_json_paginado(self, path, params=None, max_paginas=10):
            return await self.get_json(path, params)

        async def get_json(self, path, params=None):
            if path == "/wp-json/flacso/v1/chatbot/catalogo":
                return {
                    "items": [
                        {
                            "id": 24160,
                            "title": "Maestría en Educación, Innovación y Tecnologías",
                            "kind": "offer",
                            "type": "maestria",
                            "url": "https://flacso.edu.uy/formacion/maestrias/medutic/",
                        },
                        {
                            "id": 24170,
                            "title": "Propuesta con borrador en ofertas",
                            "kind": "offer",
                            "type": "diploma",
                            "url": "https://flacso.edu.uy/formacion/diplomas/x/",
                        },
                    ]
                }
            if path == "/wp-json/flacso/v1/ofertas":
                return [
                    {"id": 24160, "abreviacion": "MEDUTIC", "estado_publicacion": "publish"},
                    {"id": 24170, "abreviacion": "BORRADOR", "estado_publicacion": "draft"},
                    {"id": 99999, "abreviacion": "FANTASMA", "estado_publicacion": "publish"},
                ]
            return None

    repo = WordPressProgramasRepository(ApiFalsa())  # type: ignore[arg-type]
    programas = await repo.listar()
    por_id = {p.id: p for p in programas}
    assert set(por_id) == {24160, 24170}  # 99999 no estaba en el catálogo
    assert por_id[24160].abreviacion == "MEDUTIC"
    assert por_id[24170].abreviacion == ""  # draft no se toma como abreviación publicada

    resolver = ResolverPrograma(BuscarProgramas(repo))
    assert (await resolver.ejecutar("MEDUTIC")).programas[0].id == 24160
    assert (await resolver.ejecutar("FANTASMA")).estado == "ninguno"


async def test_wordpress_programas_repository_tolera_fallo_en_endpoint_secundario_de_ofertas():
    class ApiParcial:
        async def get_json_paginado(self, path, params=None, max_paginas=10):
            return await self.get_json(path, params)

        async def get_json(self, path, params=None):
            if path == "/wp-json/flacso/v1/chatbot/catalogo":
                return {
                    "items": [
                        {
                            "id": 24160,
                            "title": "Maestría en Educación, Innovación y Tecnologías",
                            "kind": "offer",
                            "type": "maestria",
                            "url": "https://flacso.edu.uy/m/",
                        }
                    ]
                }
            raise FuenteNoDisponible(path)

    repo = WordPressProgramasRepository(ApiParcial())  # type: ignore[arg-type]
    programas = await repo.listar()
    assert len(programas) == 1 and programas[0].id == 24160


async def test_control_devbg_sin_foco_resuelve_al_diploma():
    repo = RepoProgramas(
        catalogo=[
            resumen(101, "Diploma en Evaluación de Violencias Basadas en Género", "diploma", abreviacion="DEVBG"),
            resumen(202, "Seminario de Feminismos y Perspectiva de Género", "seminario"),
        ],
        ofertas=[
            oferta(101, "Diploma en Evaluación de Violencias Basadas en Género", "diploma", abreviacion="DEVBG"),
        ],
        seminarios=[
            seminario(202, "Seminario de Feminismos y Perspectiva de Género"),
        ],
    )
    llm = ScriptLLM(elegir("ficha_programa", programa="DEVBG"))
    agente, store, _ = armar(llm, repo, correo=CORREO)

    respuesta = await agente.responder(IncomingMessage("consola:u1", "u1", "DEVBG"))
    assert respuesta.texto.startswith("Diploma en Evaluación de Violencias Basadas en Género")
    sesion = await store.load("consola:u1")
    assert sesion.estado.foco.id == 101


async def test_sigla_inequivoca_en_conflicto_con_foco_o_publicacion_prevalece_sobre_programa_previo():
    # Incidente observado: «DEVBG» respondido con otro programa/seminario por foco o publicación previa.
    # Se simula un seminario previo en foco (ej. feminismo/género).
    # Ante la entrada de la sigla inequívoca «DEVBG», si el selector se inclina temáticamente por
    # el programa en foco o por una búsqueda genérica, el código o la resolución debe garantizar que
    # la sigla inequívoca resuelva canónicamente a su oferta y no al foco previo.
    repo = RepoProgramas(
        catalogo=[
            resumen(101, "Diploma en Evaluación de Violencias Basadas en Género", "diploma", abreviacion="DEVBG"),
            resumen(202, "Seminario de Feminismos y Perspectiva de Género", "seminario"),
        ],
        ofertas=[
            oferta(101, "Diploma en Evaluación de Violencias Basadas en Género", "diploma", abreviacion="DEVBG"),
        ],
        seminarios=[
            seminario(202, "Seminario de Feminismos y Perspectiva de Género"),
        ],
    )
    # El modelo arrastrado por el foco responde refiriéndose al foco previo o a la temática de feminismo:
    llm = ScriptLLM(elegir("ficha_programa", programa="Seminario de Feminismos y Perspectiva de Género"))
    agente, store, _ = armar(llm, repo, correo=CORREO)

    # Establecemos foco previo en el seminario
    await con_foco(store, Foco(Categoria.SEMINARIO, 202, "Seminario de Feminismos y Perspectiva de Género"))

    # El usuario envía la sigla inequívoca «DEVBG»
    respuesta = await agente.responder(IncomingMessage("consola:u1", "u1", "DEVBG"))

    assert respuesta.texto.startswith("Diploma en Evaluación de Violencias Basadas en Género")
    assert "Seminario de Feminismos" not in respuesta.texto
    sesion = await store.load("consola:u1")
    assert sesion.estado.foco.id == 101
    assert sesion.estado.foco.categoria is Categoria.OFERTA


async def test_desempate_sigla_respeta_tipo_y_maneja_fuente_no_disponible():
    repo = RepoProgramas(
        catalogo=[
            resumen(101, "Diploma en Evaluación de Violencias Basadas en Género", "diploma", abreviacion="DEVBG"),
            resumen(202, "Seminario de Feminismos y Perspectiva de Género", "seminario"),
        ],
        ofertas=[
            oferta(101, "Diploma en Evaluación de Violencias Basadas en Género", "diploma", abreviacion="DEVBG"),
        ],
        seminarios=[
            seminario(202, "Seminario de Feminismos y Perspectiva de Género"),
        ],
    )
    # 1. Si el tipo explícito es incompatible (ej. maestria), no debe forzar el diploma DEVBG
    llm1 = ScriptLLM(
        elegir(
            "ficha_programa",
            programa="Seminario de Feminismos y Perspectiva de Género",
            tipo="maestria",
        )
    )
    agente1, store1, _ = armar(llm1, repo, correo=CORREO)
    await con_foco(store1, Foco(Categoria.SEMINARIO, 202, "Seminario de Feminismos y Perspectiva de Género"))
    r1 = await agente1.responder(IncomingMessage("consola:u1", "u1", "DEVBG"))
    assert "Diploma en Evaluación de Violencias" not in r1.texto

    # 2. Si la fuente de catálogo lanza FuenteNoDisponible, Catalogo.ejecutar lo categoriza como sin_fuente
    class RepoConFallo(RepoProgramas):
        async def listar(self):
            raise FuenteNoDisponible("wp-json/flacso/v1/chatbot/catalogo")

    repo_fallo = RepoConFallo()
    llm2 = ScriptLLM(elegir("ficha_programa", programa="Seminario de Feminismos y Perspectiva de Género"))
    agente2, store2, _ = armar(llm2, repo_fallo, correo=CORREO)
    await con_foco(store2, Foco(Categoria.SEMINARIO, 202, "Seminario de Feminismos y Perspectiva de Género"))
    r2 = await agente2.responder(IncomingMessage("consola:u1", "u1", "DEVBG"))
    assert "No pudimos consultar el sitio de FLACSO Uruguay en este momento" in r2.texto

