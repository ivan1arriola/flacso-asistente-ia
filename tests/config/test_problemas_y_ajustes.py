import pytest

from asistente.config import Settings, con_ajustes, valor_visible


def _s(**kw):
    return Settings(_env_file=None, **kw)


def test_problemas_moderacion_apagada_no_pide_nada():
    assert _s().problemas_moderacion() == []


def test_problemas_moderacion_encendida_sin_configurar_lista_cuatro_faltantes_sin_valores():
    problemas = _s(meta_moderacion_enabled=True).problemas_moderacion()
    assert len(problemas) == 4 and problemas[0].startswith("Para moderar hay que activar")


def test_problemas_moderacion_con_todo_configurado_no_pide_nada():
    s = _s(
        meta_moderacion_enabled=True,
        meta_comentarios_enabled=True,
        meta_instagram_enabled=True,
        meta_instagram_access_token="t",
        telegram_bot_token="b",
        telegram_chat_id="1",
        public_base_url="https://asistente.example.org",
    )
    assert s.problemas_moderacion() == []


def test_problemas_publicaciones_apagadas_no_pide_nada():
    assert _s().problemas_publicaciones() == []


def test_problemas_publicaciones_encendidas_sin_configurar_lista_tres_faltantes():
    assert len(_s(meta_publicaciones_enabled=True).problemas_publicaciones()) == 3


def test_problemas_publicaciones_con_todo_configurado_no_pide_nada():
    s = _s(
        meta_publicaciones_enabled=True,
        meta_instagram_enabled=True,
        meta_instagram_access_token="t",
        telegram_bot_token="b",
        telegram_chat_id="1",
        public_base_url="https://asistente.example.org",
    )
    assert s.problemas_publicaciones() == []


def test_valor_visible_de_secreto_solo_dice_si_esta_configurado():
    assert valor_visible(_s(gemini_api_key="x"), "gemini_api_key") == "configurada"
    assert valor_visible(_s(gemini_api_key=""), "gemini_api_key") == "vacía"


def test_valor_visible_de_editable_secreto_en_texto_plano_tambien_se_oculta():
    assert valor_visible(_s(flacso_inquiries_token="tok"), "flacso_inquiries_token") == "configurada"


def test_valor_visible_de_booleano_y_texto():
    assert valor_visible(_s(rate_limit_enabled=True), "rate_limit_enabled") == "true"
    assert valor_visible(_s(gemini_model="m"), "gemini_model") == "m"


def test_con_ajustes_aplica_valores_validados():
    assert con_ajustes(_s(), {"gemini_model": "otro"}).gemini_model == "otro"


def test_con_ajustes_rechaza_variables_no_editables():
    with pytest.raises(ValueError, match="no editables"):
        con_ajustes(_s(), {"database_url": "x"})
