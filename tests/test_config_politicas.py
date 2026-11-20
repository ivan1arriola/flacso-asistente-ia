"""Contrato de configuración y activación explícita de las políticas propuestas."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from asistente.application.ports import Sesion
from asistente.application.retencion import PurgarSesionesVencidas
from asistente.config import Settings, con_ajustes
from asistente.container import build_limits, build_politica_retencion, build_store
from asistente.domain.consulta_informacion import DatosContacto, EtapaInformacion, ProcesoInformacion
from asistente.domain.conversacion import EstadoConversacion


def test_todas_las_variables_del_ejemplo_corresponden_a_settings():
    ejemplo = Path(__file__).parents[1] / '.env.example'
    nombres = {
        linea.split('=', 1)[0].strip().lower()
        for linea in ejemplo.read_text(encoding='utf-8').splitlines()
        if linea.strip() and not linea.lstrip().startswith('#') and '=' in linea
    }
    assert nombres <= set(Settings.model_fields), nombres - set(Settings.model_fields)


def test_variables_de_politicas_se_cargan_con_valores_no_predeterminados(tmp_path, monkeypatch):
    valores = {
        'RATE_LIMIT_ENABLED': True,
        'RATE_LIMIT_WINDOW_SECONDS': 91,
        'RATE_LIMIT_MAX_MESSAGES': 19,
        'RATE_LIMIT_ACTIVE_ORDER_MARGIN': 6,
        'RATE_LIMIT_GLOBAL_MAX_LLM_CALLS': 27,
        'RATE_LIMIT_MAX_QUEUED_PER_SESSION': 9,
        'RETENTION_EXPIRATION_ENABLED': True,
        'SESSION_OPTIONS_TTL_SECONDS': 81,
        'SESSION_CONFIRMATION_TTL_SECONDS': 82,
        'SESSION_PENDING_ORDER_TTL_SECONDS': 83,
        'SESSION_IDLE_TTL_SECONDS': 84,
        'SESSION_UNCERTAIN_RECONCILIATION_TTL_SECONDS': 85,
        'SESSION_RETENTION_DAYS': 86,
        'RETENTION_PURGE_ENABLED': True,
        'RETENTION_PURGE_INTERVAL_SECONDS': 87,
    }
    for nombre in valores:
        monkeypatch.delenv(nombre, raising=False)
    archivo = tmp_path / 'politicas.env'
    archivo.write_text('\n'.join(f'{k}={v}' for k, v in valores.items()), encoding='utf-8')
    settings = Settings(_env_file=archivo)
    for nombre, esperado in valores.items():
        assert getattr(settings, nombre.lower(), None) == esperado, nombre


def test_la_retencion_meta_se_puede_activar_desde_el_panel():
    base = Settings(_env_file=None, meta_review_retention_enabled=False)
    ajustada = con_ajustes(base, {'meta_review_retention_enabled': 'true'})
    assert ajustada.meta_review_retention_enabled is True


def test_limites_y_expiracion_requieren_activacion_explicita(monkeypatch):
    monkeypatch.delenv('RATE_LIMIT_ENABLED', raising=False)
    monkeypatch.delenv('RETENTION_EXPIRATION_ENABLED', raising=False)
    settings = Settings(_env_file=None)
    limites = build_limits(settings)
    assert limites.max_mensajes_por_ventana == 0
    assert limites.max_llamadas_ia_globales_por_ventana == 0
    assert limites.max_en_espera_por_sesion == 0
    assert not build_politica_retencion(settings).expiracion_habilitada


async def test_sin_activacion_una_carga_y_guardado_no_borran_un_pedido_incierto(tmp_path):
    for url in ('', f'sqlite+aiosqlite:///{tmp_path / "desactivada.db"}'):
        settings = Settings(_env_file=None, database_url=url, retention_expiration_enabled=False)
        store = build_store(settings)
        reloj = [datetime(2026, 1, 1, tzinfo=UTC)]
        store._ahora = lambda: reloj[0]
        proceso = ProcesoInformacion(
            etapa=EtapaInformacion.CONFIRMANDO, datos=DatosContacto(),
            id_proceso='proceso-ficticio', registro_incierto=True,
        )
        try:
            await store.save('prueba', Sesion(estado=EstadoConversacion(informacion=proceso)))
            reloj[0] += timedelta(days=200)
            cargada = await store.load('prueba')
            assert cargada.estado.informacion == proceso
            await store.save('prueba', cargada)
            assert (await store.load('prueba')).estado.informacion == proceso
        finally:
            await store.close()


async def test_typeerror_en_store_no_reintenta_purga_sin_proteger_inciertos():
    class StoreConError:
        llamadas = 0

        async def purge_older_than(self, cutoff, **kwargs):
            self.llamadas += 1
            raise TypeError('fallo interno simulado')

    store = StoreConError()
    with pytest.raises(TypeError, match='fallo interno simulado'):
        await PurgarSesionesVencidas(store).ejecutar()
    assert store.llamadas == 1


def test_activar_limites_respeta_las_cuotas_configuradas_y_conserva_tope_de_historial():
    settings = Settings(
        _env_file=None, rate_limit_enabled=True, rate_limit_max_messages=23,
        rate_limit_global_max_llm_calls=51, rate_limit_max_queued_per_session=7,
        history_max_messages=11,
    )
    limites = build_limits(settings)
    assert limites.max_mensajes_por_ventana == 23
    assert limites.max_llamadas_ia_globales_por_ventana == 51
    assert limites.max_en_espera_por_sesion == 7
    assert limites.history_max_messages == 11


def _produccion(**cambios):
    base = dict(
        _env_file=None, entorno="produccion", gemini_api_key="k",
        database_url="postgresql+asyncpg://u:p@db:5432/asistente",
    )
    return Settings(**{**base, **cambios})


def test_produccion_valida_no_tiene_problemas():
    assert _produccion().problemas_produccion() == []


def test_produccion_rechaza_configuracion_de_prueba():
    s = _produccion(gemini_api_key="", database_url="sqlite+aiosqlite:///x.db")
    assert len(s.problemas_produccion()) == 2


def test_produccion_con_envios_exige_token_y_limites():
    s = _produccion(meta_send_enabled=True)
    assert len(s.problemas_produccion()) == 2
    ok = _produccion(meta_send_enabled=True, flacso_inquiries_token="x" * 32, rate_limit_enabled=True)
    assert ok.problemas_produccion() == []


def test_meta_runtime_falla_al_arrancar_en_produccion_mal_configurada():
    from asistente.meta_container import build_meta_runtime

    with pytest.raises(ValueError, match="no apta para producción"):
        build_meta_runtime(_produccion(gemini_api_key=""))
