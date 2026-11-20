"""Vistas HTML, hoja de estilos y cliente JS del panel de administración.

Funciones puras que devuelven `str` con HTML, CSS o JS completo. No importan FastAPI ni la base
de datos. Todos los valores dinámicos se escapan con `html.escape`. Compatible con
`Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'`
(sin estilos ni scripts inline).
"""

from dataclasses import dataclass
from datetime import timedelta
from html import escape

from asistente.application.comentarios import RESPUESTAS_PERMITIDAS
from asistente.application.respuestas import vistas
from asistente.domain.comentarios import Disparador, resolver

_TIPOS = ("cualquiera", "maestria", "diploma", "diplomado", "especializacion", "seminario")

_ETIQUETAS_RESPUESTA = {
    "ficha_programa": "Ficha de un programa (ficha_programa)",
    "buscar_programas": "Búsqueda de programas (buscar_programas)",
    "proximas_convocatorias": "Próximas convocatorias (proximas_convocatorias)",
    "eventos": "Eventos y charlas (eventos)",
    "preguntas_frecuentes": "Preguntas frecuentes (preguntas_frecuentes)",
    "convenios": "Convenios y descuentos (convenios)",
    "contacto": "Datos de contacto (contacto)",
    "elegir_programa": "Lista de propuestas de la publicación (elegir_programa)",
}

_ETIQUETAS_ESTADO = {
    "pending": "Pendiente",
    "processing": "En proceso",
    "prepared": "Preparado",
    "sending": "Enviando",
    "sent": "Enviado",
    "done": "Completado",
    "simulated": "Simulado",
    "review": "En revisión",
    "resolved": "Resuelto",
    "rejected": "Rechazado",
    "uncertain": "Incierto",
    "ignored": "Ignorado",
}


@dataclass(frozen=True)
class SesionVista:
    usuario: str
    rol: str          # "admin" | "editor"
    csrf: str         # va en un <input type="hidden" name="csrf"> de CADA formulario POST


def _esc(valor: object) -> str:
    return escape(str(valor if valor is not None else ""), quote=True)


def css() -> str:
    """Hoja de estilos servida en `/admin/static/admin.css`."""
    return """\
:root {
  color-scheme: light dark;
  --bg: #f5f7fa;
  --surface: #ffffff;
  --surface-alt: #eef2f6;
  --border: #d0d7de;
  --border-subtle: #e2e8f0;
  --text: #1b2430;
  --text-muted: #52606d;
  --primary: #163a5f;
  --primary-hover: #0f2942;
  --primary-contrast: #ffffff;
  --accent: #1d5b96;
  --ok-bg: #e6f4ea;
  --ok-border: #1e7e34;
  --ok-text: #0d5520;
  --error-bg: #fce8e6;
  --error-border: #c5221f;
  --error-text: #8c1816;
  --warn-bg: #fef7e0;
  --warn-border: #b06000;
  --warn-text: #5f370e;
  --danger: #a61b1b;
  --danger-hover: #7d1212;
  --focus: #1d5b96;
  --shadow: 0 1px 3px rgba(15, 23, 42, 0.08);
  --radius: 8px;
  --radius-lg: 12px;
}

@media (prefers-color-scheme: dark) {
  :root {
    --bg: #070d18;
    --surface: #0e1828;
    --surface-alt: #132238;
    --border: rgba(255, 255, 255, 0.09);
    --border-subtle: rgba(255, 255, 255, 0.05);
    --text: #f1f5f9;
    --text-muted: #94a3b8;
    --primary: #2563eb;
    --primary-hover: #1d4ed8;
    --primary-contrast: #ffffff;
    --accent: #3b82f6;
    --ok-bg: #0f2d1e;
    --ok-border: #15803d;
    --ok-text: #86efac;
    --error-bg: #2a1114;
    --error-border: #991b1b;
    --error-text: #fca5a5;
    --warn-bg: #271f0c;
    --warn-border: #854d0e;
    --warn-text: #fef08a;
    --danger: #ef4444;
    --danger-hover: #dc2626;
    --focus: #3b82f6;
    --shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
    --radius: 8px;
    --radius-lg: 12px;
  }
}

*, *::before, *::after {
  box-sizing: border-box;
}

body {
  margin: 0;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  font-size: 16px;
  line-height: 1.5;
  background: var(--bg);
  color: var(--text);
}

a {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 2px;
}

a:hover {
  text-decoration-thickness: 2px;
}

:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 2px;
}

.skip-link {
  position: absolute;
  left: -9999px;
  top: 8px;
  background: var(--primary);
  color: var(--primary-contrast);
  padding: 8px 14px;
  border-radius: var(--radius);
  z-index: 1000;
}

.skip-link:focus {
  left: 12px;
}

.encabezado {
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  box-shadow: var(--shadow);
  position: sticky;
  top: 0;
  z-index: 50;
}

.encabezado-interior {
  max-width: 1120px;
  margin: 0 auto;
  padding: 12px 16px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.marca {
  display: flex;
  align-items: center;
  gap: 10px;
}

.marca-escudo {
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--primary);
  flex-shrink: 0;
}

.marca-textos {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.marca-institucion {
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
  line-height: 1.1;
}

.marca-titulo {
  font-size: 1.12rem;
  font-weight: 700;
  color: var(--text);
  text-decoration: none;
  line-height: 1.2;
}

.navegacion {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.nav-enlace {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: var(--radius);
  text-decoration: none;
  color: var(--text-muted);
  font-weight: 500;
  font-size: 0.88rem;
  border: 1px solid transparent;
  transition: all 0.15s ease;
}

.nav-enlace:hover {
  background: var(--surface-alt);
  color: var(--text);
}

.nav-enlace svg {
  opacity: 0.75;
}

.nav-enlace:hover svg {
  opacity: 1;
}

.nav-enlace-activo {
  background: #1e3a5f;
  color: #60a5fa;
  border-color: rgba(96, 165, 250, 0.25);
  font-weight: 600;
}

.nav-enlace-activo svg {
  opacity: 1;
}

.barra-usuario {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  font-size: 0.86rem;
  color: var(--text-muted);
}

.insignia-usuario {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.insignia-usuario strong {
  color: var(--text);
}

.insignia-rol {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 600;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  color: var(--text);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.btn-salir {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.contenedor {
  max-width: 1120px;
  margin: 0 auto;
  padding: 20px 16px 48px;
}

.contenedor-angosto {
  max-width: 440px;
  margin: 48px auto;
  padding: 0 16px;
}

h1 {
  font-size: 1.5rem;
  margin: 0 0 8px;
}

h2 {
  font-size: 1.18rem;
  margin: 0 0 10px;
}

h3 {
  font-size: 1.02rem;
  margin: 0 0 8px;
}

.subtitulo {
  margin: 0 0 18px;
  color: var(--text-muted);
}

.panel, fieldset {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px;
  margin: 0 0 20px;
  box-shadow: var(--shadow);
}

legend {
  font-weight: 700;
  padding: 0 6px;
}

.grilla-dos {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 16px;
  margin-bottom: 20px;
}

.alerta, .ok, .error, .aviso-info {
  padding: 10px 14px;
  border-radius: var(--radius);
  margin: 0 0 16px;
  border-left: 4px solid transparent;
  font-weight: 500;
}

.ok {
  background: var(--ok-bg);
  border-left-color: var(--ok-border);
  color: var(--ok-text);
}

.error {
  background: var(--error-bg);
  border-left-color: var(--error-border);
  color: var(--error-text);
}

.aviso-info {
  background: var(--warn-bg);
  border-left-color: var(--warn-border);
  color: var(--warn-text);
}

label {
  display: block;
  font-weight: 600;
  margin-top: 12px;
  margin-bottom: 4px;
}

label:first-child {
  margin-top: 0;
}

.ayuda-campo {
  display: block;
  font-weight: 400;
  font-size: 0.86rem;
  color: var(--text-muted);
  margin-top: 2px;
}

input[type="text"],
input[type="password"],
input[type="search"],
input:not([type]),
select,
textarea {
  width: 100%;
  max-width: 100%;
  padding: 8px 10px;
  font: inherit;
  color: var(--text);
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

button, .btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 14px;
  font: inherit;
  font-weight: 600;
  border-radius: var(--radius);
  border: 1px solid transparent;
  background: var(--primary);
  color: var(--primary-contrast);
  cursor: pointer;
  text-decoration: none;
}

button:hover, .btn:hover {
  background: var(--primary-hover);
}

.btn-secundario {
  background: var(--surface-alt);
  color: var(--text);
  border-color: var(--border);
}

.btn-secundario:hover {
  background: var(--border);
}

.btn-peligro {
  background: var(--danger);
  color: #ffffff;
}

.btn-peligro:hover {
  background: var(--danger-hover);
}

.btn-chico {
  padding: 5px 10px;
  font-size: 0.88rem;
}

.acciones-formulario {
  margin-top: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.form-inline {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin: 2px 4px 2px 0;
}

.input-inline {
  width: auto;
  min-width: 160px;
  padding: 5px 8px;
  font-size: 0.88rem;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.95rem;
}

th, td {
  padding: 10px 8px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}

th {
  font-weight: 700;
  color: var(--text-muted);
  background: var(--surface-alt);
}

code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.9em;
  background: var(--surface-alt);
  padding: 2px 5px;
  border-radius: 4px;
}

.estado-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.82rem;
  font-weight: 600;
  background: var(--surface-alt);
  border: 1px solid var(--border);
}

.estado-activo {
  background: var(--ok-bg);
  color: var(--ok-text);
  border-color: var(--ok-border);
}

.estado-inactivo {
  background: var(--error-bg);
  color: var(--error-text);
  border-color: var(--error-border);
}

.texto-suave {
  color: var(--text-muted);
  font-size: 0.9rem;
}

.contenedor-autocompletado {
  position: relative;
}

.sugerencias {
  list-style: none;
  margin: 4px 0 0;
  padding: 4px 0;
  position: absolute;
  left: 0;
  right: 0;
  z-index: 20;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  max-height: 240px;
  overflow-y: auto;
}

.sugerencia-item {
  padding: 8px 12px;
  cursor: pointer;
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.sugerencia-item:hover,
.sugerencia-item[aria-selected="true"] {
  background: var(--surface-alt);
}

.caja-vista-previa {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 12px 14px;
  margin-top: 14px;
  white-space: pre-wrap;
}

.burbuja-chat {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 10px 12px;
  margin-top: 8px;
}

@media (max-width: 720px) {
  .encabezado-interior {
    flex-direction: column;
    align-items: stretch;
  }

  .tabla-responsiva thead {
    display: none;
  }

  .tabla-responsiva,
  .tabla-responsiva tbody,
  .tabla-responsiva tr,
  .tabla-responsiva td {
    display: block;
    width: 100%;
  }

  .tabla-responsiva tr {
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 8px 10px;
    margin-bottom: 12px;
    background: var(--surface);
  }

  .tabla-responsiva td {
    border-bottom: 1px solid var(--surface-alt);
    padding: 6px 0;
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 12px;
    text-align: right;
  }

  .tabla-responsiva td:last-child {
    border-bottom: none;
  }

  .tabla-responsiva td::before {
    content: attr(data-label);
    font-weight: 700;
    color: var(--text-muted);
    text-align: left;
  }
}

.encabezado-seccion-pagina {
  display: flex;
  align-items: center;
  gap: 16px;
  margin: 0 0 24px;
}

.icono-titulo-pagina {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  border-radius: 12px;
  background: rgba(59, 130, 246, 0.12);
  color: #60a5fa;
  border: 1px solid rgba(59, 130, 246, 0.22);
  flex-shrink: 0;
}

.icono-titulo-pagina svg {
  width: 26px;
  height: 26px;
}

.textos-titulo-pagina {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.textos-titulo-pagina h1 {
  margin: 0;
  font-size: 1.55rem;
  font-weight: 700;
  color: var(--text);
  line-height: 1.2;
}

.textos-titulo-pagina .subtitulo {
  margin: 0;
  font-size: 0.92rem;
  color: var(--text-muted);
}

.panel-config, fieldset {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 22px 24px;
  margin: 0 0 22px;
  box-shadow: var(--shadow);
}

fieldset.panel-config > legend {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
}

.seccion-cabecera {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-bottom: 20px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-subtle);
}

.config-desplegable > summary {
  cursor: pointer;
  list-style: none;
  margin: 0;
  padding: 0;
  border: 0;
}
.config-desplegable > summary::-webkit-details-marker { display: none; }
.config-desplegable > summary::after {
  content: "+";
  margin-left: auto;
  color: #60a5fa;
  font-size: 1.5rem;
}
.config-desplegable[open] > summary {
  margin-bottom: 20px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-subtle);
}
.config-desplegable[open] > summary::after { content: "−"; }
.config-desplegable > summary:focus-visible {
  outline: 2px solid #60a5fa;
  outline-offset: 5px;
}

.seccion-icono {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 8px;
  background: rgba(59, 130, 246, 0.12);
  color: #60a5fa;
  border: 1px solid rgba(59, 130, 246, 0.2);
  flex-shrink: 0;
}

.seccion-icono svg {
  width: 20px;
  height: 20px;
}

.seccion-textos {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.seccion-titulo {
  margin: 0;
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--text);
  line-height: 1.25;
}

.seccion-subtitulo {
  margin: 0;
  font-size: 0.83rem;
  color: var(--text-muted);
  line-height: 1.3;
}

.canal-en-proceso {
  opacity: 0.95;
}

.caja-en-proceso {
  display: flex;
  align-items: center;
  gap: 12px;
  background: rgba(56, 189, 248, 0.08);
  border: 1px dashed rgba(56, 189, 248, 0.35);
  border-radius: 8px;
  padding: 14px 18px;
}

.badge-proceso {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 600;
  background: #0284c7;
  color: #ffffff;
  flex-shrink: 0;
}

.texto-en-proceso {
  color: var(--text-muted);
  font-size: 0.88rem;
}

.campos-config {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px 20px;
}

@media (max-width: 960px) {
  .campos-config {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .campos-config {
    grid-template-columns: 1fr;
  }
}

.campo-config {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0;
}

.campo-config label {
  margin: 0;
  cursor: pointer;
}

.campo-etiqueta-fila {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.etiqueta-nombre {
  font-size: 0.88rem;
  font-weight: 600;
  color: var(--text);
}

.campo-config .ayuda-campo {
  display: block;
  margin-top: 1px;
}

.campo-config .ayuda-campo code {
  font-size: 0.76rem;
  color: #64748b;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.campo-config input[type="text"],
.campo-config input[type="password"],
.campo-config select {
  width: 100%;
  padding: 8px 12px;
  font-size: 0.9rem;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--text);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.campo-config input:focus,
.campo-config select:focus {
  border-color: #3b82f6;
  box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.25);
  outline: none;
}

.campo-opciones {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

label.casilla {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.82rem;
  font-weight: 400;
  color: var(--text-muted);
  cursor: pointer;
  margin-top: 3px;
}

label.casilla input[type="checkbox"] {
  accent-color: #3b82f6;
  cursor: pointer;
}

label.casilla.casilla-peligro {
  color: #f87171;
  font-weight: 500;
  margin-top: 5px;
}

.visualmente-oculto {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}

.btn-guardar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: #2563eb;
  color: #ffffff;
  font-size: 0.95rem;
  font-weight: 600;
  padding: 10px 22px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  cursor: pointer;
  box-shadow: 0 2px 8px rgba(37, 99, 235, 0.35);
  transition: all 0.15s ease;
}

.btn-guardar:hover {
  background: #1d4ed8;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.45);
  transform: translateY(-1px);
}

.btn-guardar:active {
  transform: translateY(0);
}

.alerta-envios {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--error-bg);
  border: 1px solid var(--error-border);
  color: var(--error-text);
  padding: 12px 16px;
  border-radius: 10px;
  margin: 0 0 18px;
  box-shadow: var(--shadow);
}

.alerta-envios .alerta-icono {
  display: flex;
  align-items: center;
  color: #f87171;
  flex-shrink: 0;
}

.alerta-envios .alerta-contenido {
  flex: 1;
  font-size: 0.92rem;
}

.btn-cerrar-alerta {
  background: none;
  border: none;
  color: inherit;
  font-size: 1.4rem;
  line-height: 1;
  padding: 0 4px;
  cursor: pointer;
  opacity: 0.65;
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.btn-cerrar-alerta:hover {
  opacity: 1;
  background: rgba(255, 255, 255, 0.08);
}

.aviso-info {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  background: var(--warn-bg);
  border: 1px solid var(--warn-border);
  color: var(--warn-text);
  padding: 14px 16px;
  border-radius: 10px;
  margin: 0 0 22px;
  box-shadow: var(--shadow);
}

.aviso-info .alerta-icono {
  display: flex;
  align-items: center;
  color: #facc15;
  flex-shrink: 0;
  margin-top: 2px;
}

.aviso-info .alerta-contenido {
  flex: 1;
  font-size: 0.88rem;
  line-height: 1.45;
}
"""


def js() -> str:
    """Script cliente servido en `/admin/static/admin.js`."""
    return """\
(function () {
  "use strict";

  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    if (!form || form.tagName !== "FORM") {
      return;
    }
    var boton = ev.submitter;
    var mensaje = (boton && boton.getAttribute("data-confirmar")) || form.getAttribute("data-confirmar");
    if (mensaje && !window.confirm(mensaje)) {
      ev.preventDefault();
    }
  });

  document.addEventListener("click", function (ev) {
    var btn = ev.target.closest(".btn-cerrar-alerta");
    if (btn) {
      var alerta = btn.closest(".alerta, .alerta-envios, .aviso-info");
      if (alerta) {
        alerta.remove();
      }
    }
  });

  function inicializarPalabras() {
    var form = document.getElementById("form-disparador");
    if (!form) {
      return;
    }
    var campoId = form.elements.namedItem("id");
    var campoPalabras = form.elements.namedItem("palabras");
    var campoRespuesta = form.elements.namedItem("respuesta");
    var campoObjetivo = form.elements.namedItem("objetivo");
    var campoTipo = form.elements.namedItem("tipo");
    var campoPublicacion = form.elements.namedItem("publicacion");
    var datalist = document.getElementById("sugerencias-programas");
    var lista = document.getElementById("lista-sugerencias-programas");
    var previaPrivado = document.getElementById("previa-mensaje-privado");
    var previaCondicion = document.getElementById("previa-condicion");
    var contenedorPrevia = document.getElementById("vista-previa-comentario");

    var descripciones = {
      ficha_programa: "Ficha completa del programa con fechas, modalidad y estado de preinscripción.",
      buscar_programas: "Listado de propuestas que coinciden con la búsqueda para elegir una opción.",
      proximas_convocatorias: "Propuestas académicas con inscripción abierta o próxima a abrir.",
      eventos: "Próximos eventos y actividades abiertas de FLACSO Uruguay.",
      preguntas_frecuentes: "Respuesta oficial publicada en Preguntas Frecuentes del sitio.",
      convenios: "Información sobre convenios e instituciones con beneficios vigentes.",
      contacto: "Correo y canales de contacto del programa o de Inscripciones."
    };

    function actualizarVistaPrevia() {
      if (!contenedorPrevia || !previaPrivado || !previaCondicion) {
        return;
      }
      var apertura = contenedorPrevia.getAttribute("data-apertura") || "";
      var palabras = campoPalabras ? campoPalabras.value.trim() : "";
      var respuesta = campoRespuesta ? campoRespuesta.value : "ficha_programa";
      var objetivo = campoObjetivo ? campoObjetivo.value.trim() : "";
      var tipo = campoTipo ? campoTipo.value : "cualquiera";
      var publicacion = campoPublicacion ? campoPublicacion.value.trim() : "";

      var ambito = publicacion ? ("la publicación " + publicacion) : "cualquier publicación";
      if (palabras) {
        previaCondicion.textContent = "Cuando comenten «" + palabras + "» en " + ambito + ":";
      } else if (publicacion) {
        previaCondicion.textContent = "Cuando hagan un pedido genérico («info», «costos», «inscripción») en la publicación " + publicacion + ":";
      } else {
        previaCondicion.textContent = "Indicá al menos una palabra clave o el ID de una publicación para activar la regla.";
      }

      var detalle = descripciones[respuesta] || ("Respuesta del catálogo: " + respuesta);
      var parametros = [];
      if (objetivo && respuesta !== "proximas_convocatorias") {
        parametros.push("«" + objetivo + "»");
      }
      if (tipo && tipo !== "cualquiera") {
        parametros.push("tipo: " + tipo);
      }
      var sufijo = parametros.length ? (" (" + parametros.join(", ") + ")") : "";
      previaPrivado.textContent = apertura + "\\n\\n[" + detalle + sufijo + "]";
    }

    ["input", "change"].forEach(function (evento) {
      form.addEventListener(evento, actualizarVistaPrevia);
    });
    actualizarVistaPrevia();

    var botonesCargar = document.querySelectorAll("[data-cargar-disparador]");
    botonesCargar.forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (campoId) campoId.value = btn.getAttribute("data-id") || "";
        if (campoPalabras) campoPalabras.value = btn.getAttribute("data-palabras") || "";
        if (campoRespuesta) campoRespuesta.value = btn.getAttribute("data-respuesta") || "ficha_programa";
        if (campoObjetivo) campoObjetivo.value = btn.getAttribute("data-objetivo") || "";
        if (campoTipo) campoTipo.value = btn.getAttribute("data-tipo") || "cualquiera";
        if (campoPublicacion) campoPublicacion.value = btn.getAttribute("data-publicacion") || "";
        actualizarVistaPrevia();
        if (campoId) campoId.focus();
      });
    });

    if (!campoObjetivo) {
      return;
    }

    var temporizador = null;
    var ultimoPedido = 0;

    function cerrarSugerencias() {
      if (lista) {
        lista.hidden = true;
        lista.innerHTML = "";
      }
    }

    function elegirPrograma(item) {
      campoObjetivo.value = item.nombre || "";
      if (campoTipo && item.tipo) {
        var opciones = Array.prototype.slice.call(campoTipo.options);
        var coincide = opciones.some(function (opt) { return opt.value === item.tipo; });
        if (coincide) {
          campoTipo.value = item.tipo;
        }
      }
      cerrarSugerencias();
      actualizarVistaPrevia();
    }

    campoObjetivo.addEventListener("input", function () {
      var q = campoObjetivo.value.trim();
      if (temporizador) {
        window.clearTimeout(temporizador);
      }
      if (q.length < 2) {
        cerrarSugerencias();
        return;
      }
      temporizador = window.setTimeout(function () {
        var pedidoActual = ++ultimoPedido;
        fetch("/admin/api/programas?q=" + encodeURIComponent(q), {
          headers: { "Accept": "application/json" },
          credentials: "same-origin"
        })
          .then(function (r) { return r.ok ? r.json() : []; })
          .then(function (items) {
            if (pedidoActual !== ultimoPedido || !Array.isArray(items)) {
              return;
            }
            if (datalist) {
              datalist.innerHTML = "";
              items.slice(0, 8).forEach(function (it) {
                if (it && it.nombre) {
                  var opt = document.createElement("option");
                  opt.value = it.nombre;
                  datalist.appendChild(opt);
                }
              });
            }
            if (!lista) {
              return;
            }
            lista.innerHTML = "";
            var mostrados = items.slice(0, 8);
            if (!mostrados.length) {
              lista.hidden = true;
              return;
            }
            mostrados.forEach(function (it) {
              if (!it || !it.nombre) {
                return;
              }
              var li = document.createElement("li");
              li.className = "sugerencia-item";
              li.setAttribute("role", "option");
              var spanNombre = document.createElement("span");
              spanNombre.textContent = it.nombre;
              var spanTipo = document.createElement("small");
              spanTipo.className = "texto-suave";
              spanTipo.textContent = it.tipo || "";
              li.appendChild(spanNombre);
              li.appendChild(spanTipo);
              li.addEventListener("mousedown", function (ev) {
                ev.preventDefault();
                elegirPrograma(it);
              });
              lista.appendChild(li);
            });
            lista.hidden = false;
          })
          .catch(function () {
            cerrarSugerencias();
          });
      }, 180);
    });

    campoObjetivo.addEventListener("blur", function () {
      window.setTimeout(cerrarSugerencias, 150);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", inicializarPalabras);
  } else {
    inicializarPalabras();
  }
  // Elegir publicación: busca entre las de la cuenta (la API de Instagram) en vez de pegar un ID.
  var buscarPub = document.getElementById("buscar-publicacion");
  if (buscarPub) {
    var listaPub = document.getElementById("lista-publicaciones");
    var campoPub = document.getElementById("campo-publicacion");
    var elegidaPub = document.getElementById("publicacion-elegida");
    var errorPub = document.getElementById("publicacion-error");
    var esperaPub = null;
    var pedirPub = function () {
      window.fetch("/admin/api/publicaciones?q=" + encodeURIComponent(buscarPub.value), { credentials: "same-origin" })
        .then(function (r) { return r.json(); })
        .then(function (datos) {
          listaPub.innerHTML = "";
          errorPub.hidden = !datos.error;
          errorPub.textContent = datos.error || "";
          var items = datos.publicaciones || [];
          listaPub.hidden = !items.length;
          items.forEach(function (p) {
            var li = document.createElement("li");
            li.className = "sugerencia-item";
            li.setAttribute("role", "option");
            li.tabIndex = 0;
            var resumen = p.titulo || "(sin epígrafe)";
            if (resumen.length > 90) { resumen = resumen.slice(0, 90) + "…"; }
            li.textContent = (p.fecha ? p.fecha + " · " : "") + resumen;
            var elegir = function () {
              campoPub.value = p.id;
              elegidaPub.hidden = false;
              elegidaPub.textContent = "Elegida: " + (p.fecha ? p.fecha + " · " : "") + resumen + " (ID " + p.id + ")";
              listaPub.hidden = true;
              buscarPub.value = "";
            };
            li.addEventListener("click", elegir);
            li.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { elegir(); } });
            listaPub.appendChild(li);
          });
        })
        .catch(function () { errorPub.hidden = false; errorPub.textContent = "No se pudo consultar Instagram."; });
    };
    buscarPub.addEventListener("focus", pedirPub);
    buscarPub.addEventListener("input", function () {
      window.clearTimeout(esperaPub);
      esperaPub = window.setTimeout(pedirPub, 250);
    });
  }

  // Probar chat: manda el mensaje al bot en modo prueba y dibuja la respuesta.
  var chat = document.getElementById("chat-ventana");
  if (chat) {
    var formChat = document.getElementById("chat-envio");
    var campoChat = document.getElementById("chat-texto");
    var campoCsrf = formChat.querySelector('input[name="csrf"]');
    var conversacion = chat.getAttribute("data-conversacion");

    var nueva = function () {
      var bytes = new Uint8Array(6);
      window.crypto.getRandomValues(bytes);
      return Array.prototype.map.call(bytes, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
    };
    var burbuja = function (clase, texto) {
      var d = document.createElement("div");
      d.className = "chat-burbuja " + clase;
      d.textContent = texto;
      chat.appendChild(d);
      chat.scrollTop = chat.scrollHeight;
      return d;
    };
    var nota = function (texto) {
      var d = document.createElement("div");
      d.className = "chat-nota";
      d.textContent = texto;
      chat.appendChild(d);
      chat.scrollTop = chat.scrollHeight;
    };
    var limpiarOpciones = function () {
      var viejas = chat.querySelectorAll(".chat-opciones");
      for (var i = 0; i < viejas.length; i++) { viejas[i].remove(); }
    };
    var enviar = function (texto) {
      texto = texto.trim();
      if (!texto) { return; }
      limpiarOpciones();
      burbuja("chat-burbuja-persona", texto);
      var espera = burbuja("chat-burbuja-bot", "…");
      var boton = formChat.querySelector('button[type="submit"]');
      boton.disabled = true;
      var cuerpo = new URLSearchParams({ csrf: campoCsrf.value, conversacion: conversacion, texto: texto });
      window.fetch("/admin/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: cuerpo.toString(),
        credentials: "same-origin"
      }).then(function (r) {
        return r.json().catch(function () { return { error: "Respuesta inválida (" + r.status + ")." }; });
      }).then(function (datos) {
        if (datos.error) {
          espera.textContent = datos.error;
          return;
        }
        espera.textContent = datos.texto;
        if (datos.opciones && datos.opciones.length) {
          var caja = document.createElement("div");
          caja.className = "chat-opciones";
          datos.opciones.forEach(function (o) {
            var b = document.createElement(o.url ? "a" : "button");
            b.className = "btn btn-secundario btn-chico";
            b.textContent = o.titulo;
            if (o.url) {
              b.href = o.url; b.target = "_blank"; b.rel = "noopener noreferrer";
            } else {
              b.type = "button";
              b.addEventListener("click", function () { enviar(o.valor || o.titulo); });
            }
            caja.appendChild(b);
          });
          chat.appendChild(caja);
        }
        chat.scrollTop = chat.scrollHeight;
      }).catch(function () {
        espera.textContent = "No se pudo conectar con el servidor.";
      }).then(function () {
        boton.disabled = false;
        campoChat.focus();
      });
    };
    formChat.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var texto = campoChat.value;
      campoChat.value = "";
      enviar(texto);
    });
    document.getElementById("chat-reiniciar").addEventListener("click", function () {
      conversacion = nueva();
      chat.innerHTML = "";
      nota("Conversación nueva: el bot no recuerda lo anterior.");
      campoChat.focus();
    });
    nota("Probás el bot real, en modo prueba: no se registran consultas ni se envían correos.");
  }

  document.querySelectorAll("input[data-filtrar]").forEach(function (campo) {
    campo.addEventListener("input", function () {
      var aguja = campo.value.toLowerCase();
      document.querySelectorAll("#" + campo.getAttribute("data-filtrar") + " label").forEach(function (casilla) {
        casilla.hidden = aguja !== "" && casilla.textContent.toLowerCase().indexOf(aguja) === -1;
      });
    });
  });
})();
"""


def _svg_escudo_flacso() -> str:
    return (
        '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>'
        '</svg>'
    )


def _svg_usuario() -> str:
    return (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>'
        '</svg>'
    )


def _svg_clave() -> str:
    return (
        '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>'
        '</svg>'
    )


def _svg_salir() -> str:
    return (
        '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>'
        '</svg>'
    )


def _svg_icono_nav(clave: str, tamano: int = 16) -> str:
    t = str(tamano)
    base = f'<svg width="{t}" height="{t}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    if clave == "palabras":
        return base + '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>'
    if clave == "chat":
        return base + '<path d="M14 9a2 2 0 0 1-2 2H6l-4 4V4c0-1.1.9-2 2-2h8a2 2 0 0 1 2 2v5Z"/><path d="M18 9h2a2 2 0 0 1 2 2v11l-4-4h-6a2 2 0 0 1-2-2v-1"/></svg>'
    if clave == "estado":
        return base + '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>'
    if clave == "configuracion":
        return (
            base
            + '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>'
            + '</svg>'
        )
    if clave == "usuarios":
        return base + '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>'
    if clave == "clave":
        return _svg_clave()
    return base + '<circle cx="12" cy="12" r="9"/></svg>'


def _svg_icono_seccion(grupo: str) -> str:
    base = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    if grupo == "Gemini":
        return base + '<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/><path d="M5 3v4"/><path d="M3 5h4"/></svg>'
    if grupo == "Meta: datos comunes":
        return base + '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/></svg>'
    if grupo == "Instagram":
        return base + '<rect width="20" height="20" x="2" y="2" rx="5" ry="5"/><path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"/><line x1="17.5" y1="6.5" x2="17.51" y2="6.5"/></svg>'
    if grupo in ("Facebook (Messenger)", "Messenger"):
        return base + '<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/></svg>'
    if grupo == "WhatsApp":
        return base + '<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>'
    if grupo in ("Envíos y límites", "Telegram"):
        return base + '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></svg>'
    if grupo == "Límites y retención":
        return base + '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>'
    if grupo == "Registro de consultas":
        return base + '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/><path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3"/></svg>'
    if grupo == "Solo por SSH":
        return base + '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>'
    if grupo in ("Últimos cambios", "Historial"):
        return base + '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><polyline points="12 7 12 12 15 15"/></svg>'
    return base + '<circle cx="12" cy="12" r="9"/></svg>'


def _svg_alerta_peligro() -> str:
    return (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>'
        '</svg>'
    )


def _svg_info() -> str:
    return (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>'
        '</svg>'
    )


def _svg_ok() -> str:
    return (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>'
        '</svg>'
    )


def _svg_guardar() -> str:
    return (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<polyline points="20 6 9 17 4 12"/>'
        '</svg>'
    )


def _alertas(aviso: str = "", error: str = "") -> str:
    partes: list[str] = []
    if aviso:
        partes.append(
            '<div class="alerta ok" role="status">'
            f'<span class="alerta-icono">{_svg_ok()}</span>'
            f'<span class="alerta-contenido">{_esc(aviso)}</span>'
            '<button type="button" class="btn-cerrar-alerta" aria-label="Cerrar aviso">&times;</button>'
            '</div>'
        )
    if error:
        partes.append(
            '<div class="alerta error" role="alert">'
            f'<span class="alerta-icono">{_svg_alerta_peligro()}</span>'
            f'<span class="alerta-contenido">{_esc(error)}</span>'
            '<button type="button" class="btn-cerrar-alerta" aria-label="Cerrar aviso">&times;</button>'
            '</div>'
        )
    return "".join(partes)


def _banner_ia(ia) -> str:
    """Cartel fijo (sin botón para cerrarlo) mientras Gemini esté rechazando las llamadas del asistente."""
    if ia is None or ia.ok is not False:
        return ""
    desde = ia.desde.strftime("%d/%m/%Y %H:%M UTC") if ia.desde else "?"
    return (
        '<div class="alerta error" role="alert">'
        f'<span class="alerta-icono">{_svg_alerta_peligro()}</span>'
        '<span class="alerta-contenido">'
        "<strong>El asistente no puede responder.</strong> "
        f"{_esc(ia.mensaje)} Falla desde {_esc(desde)} ({int(ia.fallos_seguidos)} llamadas seguidas). "
        "Las personas reciben «No pudimos completar su consulta»."
        "</span></div>"
    )


def _documento(titulo: str, cuerpo: str) -> str:
    return (
        "<!doctype html>"
        '<html lang="es">'
        "<head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex">'
        f"<title>{_esc(titulo)} — FLACSO Uruguay</title>"
        '<link rel="stylesheet" href="/admin/static/admin.css">'
        '<script src="/admin/static/admin.js" defer></script>'
        "</head>"
        f"<body>{cuerpo}</body>"
        "</html>"
    )


def _marco(
    sesion: SesionVista,
    seccion_activa: str,
    titulo: str,
    contenido: str,
    aviso: str = "",
    error: str = "",
    subtitulo: str = "",
) -> str:
    items_nav = [
        ("palabras", "/admin/palabras", "Palabras clave"),
        ("chat", "/admin/chat", "Probar chat"),
        ("estado", "/admin/estado", "Estado"),
        ("moderacion", "/admin/moderacion", "Moderación"),
        ("publicaciones", "/admin/publicaciones", "Publicaciones"),
        ("configuracion", "/admin/configuracion", "Configuración"),
    ]
    if sesion.rol == "admin":
        items_nav.append(("usuarios", "/admin/usuarios", "Usuarios"))

    enlaces_nav = []
    for clave, ruta, etiqueta in items_nav:
        clase = "nav-enlace nav-enlace-activo" if clave == seccion_activa else "nav-enlace"
        aria = ' aria-current="page"' if clave == seccion_activa else ""
        icono = _svg_icono_nav(clave, 16)
        enlaces_nav.append(f'<a href="{ruta}" class="{clase}"{aria}>{icono}<span>{_esc(etiqueta)}</span></a>')

    clase_clave = "nav-enlace nav-enlace-activo" if seccion_activa == "clave" else "nav-enlace"
    aria_clave = ' aria-current="page"' if seccion_activa == "clave" else ""

    cuerpo = (
        '<a class="skip-link" href="#contenido-principal">Saltar al contenido</a>'
        '<header class="encabezado">'
        '<div class="encabezado-interior">'
        '<div class="marca">'
        f'<span class="marca-escudo">{_svg_escudo_flacso()}</span>'
        '<div class="marca-textos">'
        '<span class="marca-institucion">FLACSO Uruguay</span>'
        '<a href="/admin/palabras" class="marca-titulo">Panel del Asistente IA</a>'
        "</div>"
        "</div>"
        '<nav class="navegacion" aria-label="Navegación principal">'
        + " ".join(enlaces_nav)
        + "</nav>"
        '<div class="barra-usuario">'
        f'<span class="insignia-usuario">{_svg_usuario()}<span>Conectado como <strong>{_esc(sesion.usuario)}</strong></span></span>'
        f'<span class="insignia-rol">{_esc(sesion.rol)}</span>'
        f'<a href="/admin/clave" class="{clase_clave}"{aria_clave}>{_svg_clave()}<span>Cambiar clave</span></a>'
        '<form method="post" action="/admin/salir" class="form-inline">'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        f'<button type="submit" class="btn-secundario btn-chico btn-salir" title="Cerrar sesión">{_svg_salir()}<span>Salir</span></button>'
        "</form>"
        "</div>"
        "</div>"
        "</header>"
        '<main id="contenido-principal" class="contenedor">'
        '<div class="encabezado-seccion-pagina">'
        f'<div class="icono-titulo-pagina">{_svg_icono_nav(seccion_activa, 26)}</div>'
        '<div class="textos-titulo-pagina">'
        f"<h1>{_esc(titulo)}</h1>"
        + (f'<p class="subtitulo">{_esc(subtitulo)}</p>' if subtitulo else "")
        + "</div>"
        "</div>"
        + _alertas(aviso=aviso, error=error)
        + contenido
        + "</main>"
    )
    return _documento(titulo, cuerpo)


def vista_login(error: str = "", aviso: str = "") -> str:
    """Pantalla de ingreso con usuario y contraseña."""
    cuerpo = (
        '<main id="contenido-principal" class="contenedor-angosto">'
        '<section class="panel">'
        '<div class="marca">'
        '<span class="marca-institucion">FLACSO Uruguay</span>'
        "<h1>Administración del Asistente IA</h1>"
        "</div>"
        '<p class="subtitulo">Ingresá con tu usuario y contraseña para gestionar el asistente.</p>'
        + _alertas(aviso=aviso, error=error)
        + '<form method="post" action="/admin/entrar">'
        '<label for="login-usuario">Usuario'
        '<input id="login-usuario" type="text" name="usuario" autocomplete="username" required autofocus>'
        "</label>"
        '<label for="login-clave">Contraseña'
        '<input id="login-clave" type="password" name="clave" autocomplete="current-password" required>'
        "</label>"
        '<div class="acciones-formulario">'
        '<button type="submit">Entrar</button>'
        "</div>"
        "</form>"
        "</section>"
        "</main>"
    )
    return _documento("Ingresar al panel", cuerpo)


def _objetivo_y_tipo(d: Disparador) -> tuple[str, str]:
    parametros = d.parametros or {}
    objetivo = (
        parametros.get("programa")
        or parametros.get("consulta")
        or parametros.get("institucion")
        or "; ".join(parametros.get("programas") or [])
    )
    tipo = parametros.get("tipo", "cualquiera") or "cualquiera"
    return str(objetivo), str(tipo)


def _celda_publicacion(publicacion: str, nombres: dict[str, str]) -> str:
    if not publicacion:
        return "todas"
    nombre = nombres.get(publicacion)
    if nombre:
        return f"{_esc(nombre)}<br><small class=\"texto-suave\">ID {_esc(publicacion)}</small>"
    return _esc(publicacion)


def _fila_disparador(d: Disparador, csrf: str, nombres: dict[str, str] | None = None) -> str:
    destino = ", ".join(f"{k}: {v}" for k, v in d.parametros.items()) or "—"
    palabras_txt = ", ".join(d.palabras)
    objetivo, tipo = _objetivo_y_tipo(d)
    confirmacion_quitar = f"¿Seguro que querés quitar la palabra clave «{d.id}»?"
    estado_txt = "Sí" if d.activo else "No"
    estado_clase = "estado-tag estado-activo" if d.activo else "estado-tag estado-inactivo"

    return (
        "<tr>"
        f'<td data-label="Id"><code>{_esc(d.id)}</code></td>'
        f'<td data-label="Palabras">{_esc(palabras_txt or "(por defecto)")}</td>'
        f'<td data-label="Responde"><strong>{_esc(d.respuesta)}</strong><br><small class="texto-suave">{_esc(destino)}</small></td>'
        f'<td data-label="Publicación">{_celda_publicacion(d.publicacion, nombres or {})}</td>'
        f'<td data-label="Activa"><span class="{estado_clase}">{estado_txt}</span></td>'
        '<td data-label="Acciones">'
        '<button type="button" class="btn-secundario btn-chico" '
        f'data-cargar-disparador="1" data-id="{_esc(d.id)}" data-palabras="{_esc(palabras_txt)}" '
        f'data-respuesta="{_esc(d.respuesta)}" data-objetivo="{_esc(objetivo)}" '
        f'data-tipo="{_esc(tipo)}" data-publicacion="{_esc(d.publicacion)}">'
        "Editar</button> "
        '<form method="post" action="/admin/palabras/alternar" class="form-inline">'
        f'<input type="hidden" name="csrf" value="{_esc(csrf)}">'
        f'<input type="hidden" name="id" value="{_esc(d.id)}">'
        f'<button type="submit" class="btn-secundario btn-chico">{"Desactivar" if d.activo else "Activar"}</button>'
        "</form>"
        f'<form method="post" action="/admin/palabras/quitar" class="form-inline" data-confirmar="{_esc(confirmacion_quitar)}">'
        f'<input type="hidden" name="csrf" value="{_esc(csrf)}">'
        f'<input type="hidden" name="id" value="{_esc(d.id)}">'
        f'<button type="submit" class="btn-peligro btn-chico" data-confirmar="{_esc(confirmacion_quitar)}">Quitar</button>'
        "</form>"
        "</td>"
        "</tr>"
    )


def vista_palabras(
    sesion: SesionVista,
    disparadores: list[Disparador],
    probar: str = "",
    publicacion: str = "",
    resultado: str = "",
    aviso: str = "",
    error: str = "",
    nombres_publicaciones: dict[str, str] | None = None,
) -> str:
    """Pantalla de gestión de palabras clave de comentarios públicos."""
    filas = "".join(_fila_disparador(d, sesion.csrf, nombres_publicaciones) for d in disparadores)
    if not filas:
        filas = '<tr><td colspan="6" data-label="Estado">Todavía no hay palabras clave configuradas.</td></tr>'

    opciones_respuesta = "".join(
        f'<option value="{_esc(r)}">{_esc(_ETIQUETAS_RESPUESTA.get(r, r))}</option>'
        for r in RESPUESTAS_PERMITIDAS
    )
    opciones_tipo = "".join(f'<option value="{_esc(t)}">{_esc(t)}</option>' for t in _TIPOS)

    texto_resultado = resultado
    if not texto_resultado and probar.strip():
        decision = resolver(probar, publicacion, disparadores)
        texto_resultado = decision.accion + (
            f" → {decision.disparador.id}" if decision.disparador else ""
        )

    bloque_resultado = (
        f'<div class="caja-vista-previa" role="status"><strong>Resultado:</strong> {_esc(texto_resultado)}</div>'
        if texto_resultado
        else ""
    )

    contenido = (
        '<p class="subtitulo">'
        "Definí qué palabras comentadas en publicaciones de Instagram abren una respuesta automática por mensaje privado."
        "</p>"
        '<section class="panel">'
        "<h2>Palabras clave configuradas</h2>"
        '<table class="tabla-responsiva">'
        "<thead><tr>"
        "<th>Id</th><th>Palabras</th><th>Responde</th><th>Publicación</th><th>Activa</th><th>Acciones</th>"
        "</tr></thead>"
        f"<tbody>{filas}</tbody>"
        "</table>"
        "</section>"
        '<div class="grilla-dos">'
        '<fieldset>'
        "<legend>Agregar o reemplazar palabra clave</legend>"
        '<form id="form-disparador" method="post" action="/admin/palabras/guardar">'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        '<label for="campo-id">Identificador'
        '<span class="ayuda-campo">Solo minúsculas, números, guion o guion bajo (p. ej. <code>maestria-genero</code>).</span>'
        '<input id="campo-id" type="text" name="id" required maxlength="64" pattern="[a-z0-9_-]+">'
        "</label>"
        '<label for="campo-palabras">Palabras clave'
        '<span class="ayuda-campo">Separadas por coma. Dejalo vacío solo si asignás un programa por defecto a una publicación específica.</span>'
        '<input id="campo-palabras" type="text" name="palabras">'
        "</label>"
        '<label for="campo-respuesta">Respuesta del catálogo'
        f'<select id="campo-respuesta" name="respuesta">{opciones_respuesta}</select>'
        "</label>"
        '<label for="campo-objetivo">Programa o tema'
        '<span class="ayuda-campo">Escribí al menos 2 letras para autocompletar con el catálogo de WordPress. Para «lista de propuestas» escribí los títulos separados por punto y coma (;).</span>'
        '<div class="contenedor-autocompletado">'
        '<input id="campo-objetivo" type="text" name="objetivo" list="sugerencias-programas" autocomplete="off">'
        '<datalist id="sugerencias-programas"></datalist>'
        '<ul id="lista-sugerencias-programas" class="sugerencias" role="listbox" hidden></ul>'
        "</div>"
        "</label>"
        '<label for="campo-tipo">Tipo de propuesta'
        f'<select id="campo-tipo" name="tipo">{opciones_tipo}</select>'
        "</label>"
        '<div class="selector-publicacion">'
        '<label for="buscar-publicacion">Publicación (opcional)'
        '<span class="ayuda-campo">Buscá por epígrafe entre las publicaciones de la cuenta de Instagram. '
        "Vacío = vale para todas.</span>"
        '<input id="buscar-publicacion" type="search" autocomplete="off" placeholder="Escribí parte del epígrafe">'
        "</label>"
        '<p id="publicacion-elegida" class="texto-suave" hidden></p>'
        '<p id="publicacion-error" class="alerta error" role="alert" hidden></p>'
        '<ul id="lista-publicaciones" class="sugerencias" role="listbox" hidden></ul>'
        "</div>"
        '<label for="campo-publicacion">ID de publicación, historia o anuncio, o enlace de publicación'
        '<span class="ayuda-campo">Se completa solo al elegir una; también podés pegar el enlace '
        "(instagram.com/p/…) o el ID numérico.</span>"
        '<span class="ayuda-campo">Las historias se cargan por ID porque no tienen epígrafe. '
        'Para los anuncios, ingresá su ID (simple o compuesto) o su código ref.</span>'
        '<span class="ayuda-campo">Vacío = vale para todas las publicaciones.</span>'
        '<input id="campo-publicacion" type="text" name="publicacion">'
        "</label>"
        '<div class="acciones-formulario">'
        '<button type="submit">Guardar</button>'
        "</div>"
        "</form>"
        "</fieldset>"
        "<div>"
        '<section class="panel" id="vista-previa-comentario" '
        f'data-apertura="{_esc(vistas.TEXTO_COMENTARIO_APERTURA)}" '
        f'data-aclarar="{_esc(vistas.TEXTO_COMENTARIO_ACLARAR)}" '
        f'data-publico="{_esc(vistas.TEXTO_COMENTARIO_PUBLICO)}">'
        "<h2>Vista previa de la respuesta</h2>"
        '<p id="previa-condicion" class="texto-suave">'
        "Al coincidir el comentario de la persona, el asistente envía el siguiente encabezado junto con los datos reales de WordPress:"
        "</p>"
        "<h3>Respuesta pública en el comentario</h3>"
        f'<div class="burbuja-chat">{_esc(vistas.TEXTO_COMENTARIO_PUBLICO)}</div>'
        "<h3>Mensaje privado (DM) que recibe la persona</h3>"
        '<div id="previa-mensaje-privado" class="caja-vista-previa">'
        f"{_esc(vistas.TEXTO_COMENTARIO_APERTURA)}\n\n[Se completa con la respuesta seleccionada y datos vigentes del sitio de FLACSO Uruguay]"
        "</div>"
        "</section>"
        "<fieldset>"
        "<legend>Probar un comentario (no envía nada)</legend>"
        '<form method="get" action="/admin/palabras">'
        '<label for="probar-comentario">Comentario de prueba'
        f'<input id="probar-comentario" type="text" name="probar" value="{_esc(probar)}">'
        "</label>"
        '<label for="probar-publicacion">ID de la publicación (opcional)'
        f'<input id="probar-publicacion" type="text" name="publicacion" value="{_esc(publicacion)}">'
        "</label>"
        '<div class="acciones-formulario">'
        '<button type="submit" class="btn-secundario">Probar</button>'
        "</div>"
        "</form>"
        f"{bloque_resultado}"
        "</fieldset>"
        "</div>"
        "</div>"
    )
    return _marco(sesion, "palabras", "Palabras clave de comentarios", contenido, aviso=aviso, error=error)


def _tabla_recuentos(recuentos: dict[str, int], vacio: str) -> str:
    if not recuentos:
        return f'<p class="texto-suave">{_esc(vacio)}</p>'
    filas = []
    for estado, cantidad in sorted(recuentos.items()):
        etiqueta = _ETIQUETAS_ESTADO.get(estado, estado)
        filas.append(
            "<tr>"
            f'<td data-label="Estado">{_esc(etiqueta)} <code>{_esc(estado)}</code></td>'
            f'<td data-label="Cantidad"><strong>{_esc(cantidad)}</strong></td>'
            "</tr>"
        )
    return (
        '<table class="tabla-responsiva">'
        "<thead><tr><th>Estado</th><th>Cantidad</th></tr></thead>"
        f"<tbody>{''.join(filas)}</tbody>"
        "</table>"
    )


def _clave_de_revision(item: dict) -> str:
    return str(
        item.get("clave_evento")
        or item.get("event_key")
        or item.get("comentario_id")
        or item.get("id")
        or ""
    )


def _filas_revisiones(
    sesion: SesionVista,
    items: list[dict],
    tipo: str,
    etiqueta_tipo: str,
) -> list[str]:
    filas: list[str] = []
    es_admin = sesion.rol == "admin"
    for item in items:
        clave = _clave_de_revision(item)
        codigo = str(item.get("codigo") or "—")
        confirmacion = (
            f"¿Cerrar la revisión de «{clave}»? "
            "Se marcará como resuelto sin reintentar envíos ni registros."
        )
        if es_admin:
            accion = (
                f'<form method="post" action="/admin/estado/cerrar" class="form-inline" data-confirmar="{_esc(confirmacion)}">'
                f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
                f'<input type="hidden" name="clave_evento" value="{_esc(clave)}">'
                f'<input type="hidden" name="tipo" value="{_esc(tipo)}">'
                f'<button type="submit" class="btn-secundario btn-chico" data-confirmar="{_esc(confirmacion)}">Cerrar revisión</button>'
                "</form>"
            )
        else:
            accion = '<span class="texto-suave">Solo admin</span>'
        filas.append(
            "<tr>"
            f'<td data-label="Tipo">{_esc(etiqueta_tipo)} (<code>{_esc(tipo)}</code>)</td>'
            f'<td data-label="Clave del evento"><code>{_esc(clave)}</code></td>'
            f'<td data-label="Código técnico"><code>{_esc(codigo)}</code></td>'
            f'<td data-label="Acción">{accion}</td>'
            "</tr>"
        )
    return filas


def vista_estado(
    sesion: SesionVista,
    comentarios: dict[str, int],
    mensajes: dict[str, int],
    revisiones_comentarios: list[dict],
    revisiones_mensajes: list[dict],
    aviso: str = "",
    error: str = "",
    ia=None,
) -> str:
    """Pantalla operativa con recuentos por bandeja y elementos en revisión."""
    filas_rev = (
        _filas_revisiones(sesion, revisiones_mensajes, "mensaje", "Mensaje privado")
        + _filas_revisiones(sesion, revisiones_comentarios, "comentario", "Comentario")
    )
    cuerpo_revisiones = (
        "".join(filas_rev)
        if filas_rev
        else '<tr><td colspan="4" data-label="Estado">No hay elementos pendientes de revisión.</td></tr>'
    )

    contenido = (
        _banner_ia(ia)
        + '<p class="subtitulo">'
        "Resumen operativo de las bandejas de mensajes privados y comentarios públicos (sin datos personales ni textos privados)."
        "</p>"
        '<div class="grilla-dos">'
        '<section class="panel">'
        "<h2>Mensajes privados</h2>"
        + _tabla_recuentos(mensajes, "No hay mensajes registrados en la bandeja.")
        + "</section>"
        '<section class="panel">'
        "<h2>Comentarios públicos</h2>"
        + _tabla_recuentos(comentarios, "No hay comentarios registrados en la bandeja.")
        + "</section>"
        "</div>"
        '<section class="panel">'
        "<h2>Elementos en revisión</h2>"
        '<p class="aviso-info">'
        "Cerrar una revisión solo marca el caso como resuelto por operación (<code>operator_resolved</code>) para retirarlo de la lista: <strong>no reintenta nada ni vuelve a enviar mensajes</strong>."
        "</p>"
        '<table class="tabla-responsiva">'
        "<thead><tr>"
        "<th>Origen</th><th>Clave del evento</th><th>Código técnico</th><th>Acción</th>"
        "</tr></thead>"
        f"<tbody>{cuerpo_revisiones}</tbody>"
        "</table>"
        "</section>"
    )
    return _marco(sesion, "estado", "Estado operativo", contenido, aviso=aviso, error=error)


_ETIQUETAS_MODERACION = {
    "insulto": "Insulto o ataque personal",
    "odio": "Odio o discriminación",
    "amenaza": "Amenaza",
    "spam": "Spam o posible estafa",
}
_ESTADOS_MODERACION = {
    "pendiente": ("Esperando decisión", "estado-inactivo"),
    "procesando": ("En proceso", "estado-inactivo"),
    "aviso_fallido": ("Aviso no enviado a Telegram", "estado-inactivo"),
    "oculto": ("Oculto", "estado-inactivo"),
    "eliminado": ("Eliminado", "estado-inactivo"),
    "falsa_alarma": ("Falsa alarma", "estado-activo"),
    "mostrado": ("Mostrado de nuevo", "estado-activo"),
}


def _form_moderacion(sesion: SesionVista, comentario_id: str, accion: str, texto: str, clase: str,
                     confirmar: str = "", extra: str = "") -> str:
    atributo = f' data-confirmar="{_esc(confirmar)}"' if confirmar else ""
    return (
        f'<form method="post" action="/admin/moderacion/accion" class="form-inline"{atributo}>'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        f'<input type="hidden" name="comentario_id" value="{_esc(comentario_id)}">'
        f'<input type="hidden" name="accion" value="{accion}">{extra}'
        f'<button type="submit" class="{clase} btn-chico">{texto}</button></form>'
    )


def _tabla_estadisticas(estadisticas: dict) -> str:
    if not estadisticas:
        return ""
    filas = []
    for fuente, c in sorted(estadisticas.items()):
        decididos = c["aciertos"] + c["falsas"]
        precision = f"{round(100 * c['aciertos'] / decididos)} %" if decididos else "—"
        filas.append(
            "<tr>"
            f'<td data-label="Capa"><strong>{_esc(fuente)}</strong></td>'
            f'<td data-label="Aciertos">{c["aciertos"]}</td><td data-label="Falsas alarmas">{c["falsas"]}</td>'
            f'<td data-label="Pendientes">{c["pendientes"]}</td><td data-label="Precisión">{precision}</td></tr>'
        )
    return (
        '<section class="panel"><h2>Cómo acierta cada capa</h2>'
        '<p class="texto-suave">Según lo que decidieron las personas: acierto = se ocultó o eliminó; falsa alarma = '
        "se descartó o se volvió a mostrar. Sirve para afinar la lista de palabras.</p>"
        '<table class="tabla-responsiva"><thead><tr><th>Capa</th><th>Aciertos</th><th>Falsas alarmas</th>'
        "<th>Pendientes</th><th>Precisión</th></tr></thead>"
        f"<tbody>{''.join(filas)}</tbody></table></section>"
    )


def diagnostico_moderacion(actual, webhook_ok: bool | None, motivo_webhook: str, ultimo_comentario,
                           ahora) -> str:
    """Por qué la moderación activa puede no estar funcionando de verdad; «activa» si todo está en orden."""
    if not (actual.telegram_bot_token.get_secret_value() and actual.telegram_chat_id.strip()):
        return "Telegram sin configurar: los avisos no tienen adónde llegar."
    if not (actual.meta_instagram_enabled and actual.meta_instagram_access_token.get_secret_value()):
        return "Sin token de Instagram: no se podría ocultar ni eliminar nada."
    if webhook_ok is not True:
        return f"Webhook de Telegram sin registrar ({motivo_webhook or 'todavía no se intentó'}): los botones no responderían."
    if ultimo_comentario is None or ahora - ultimo_comentario > timedelta(hours=24):
        return "No llegan comentarios hace 24 h: revisá la suscripción «comments» en la app de Meta."
    return "activa"


def vista_moderacion(sesion: SesionVista, items: list[dict], activa: bool, aviso: str = "", error: str = "",
                     estadisticas: dict | None = None, diagnostico: str = "") -> str:
    """Comentarios sospechosos: lo que espera una decisión y lo ya resuelto. Mismas acciones que en Telegram."""
    nota = (
        "La moderación está <strong>activa</strong>: los comentarios sospechosos llegan a Telegram con botones "
        "(ocultar, eliminar, falsa alarma). El sistema nunca actúa por su cuenta."
        if activa else
        "La moderación está <strong>apagada</strong>. Se activa en Configuración (bloque de Instagram) y requiere "
        "Telegram y la dirección pública del servicio."
    )
    linea_estado = f" Estado real: {_esc(diagnostico)}" if activa and diagnostico else ""
    filas = []
    for i in items:
        estado = i["estado"]
        rotulo, clase = _ESTADOS_MODERACION.get(estado, (estado, "estado-inactivo"))
        cid = i["comentario_id"]
        if estado in ("pendiente", "aviso_fallido"):
            reintento = (_form_moderacion(sesion, cid, "reintentar_aviso", "Reintentar aviso", "btn-secundario")
                         if estado == "aviso_fallido" else "")
            acciones = (
                reintento
                + _form_moderacion(sesion, cid, "ocultar", "Ocultar", "btn-secundario")
                + _form_moderacion(
                    sesion, cid, "eliminar", "Eliminar", "btn-peligro",
                    confirmar="Eliminar es definitivo y no se puede deshacer. ¿Seguro?",
                    extra='<label class="casilla"><input type="checkbox" name="confirmar" value="si" required> '
                          "Confirmo</label>")
                + _form_moderacion(sesion, cid, "falsa_alarma", "Falsa alarma", "btn-secundario")
            )
        elif estado == "oculto":
            acciones = _form_moderacion(sesion, cid, "mostrar", "Mostrar de nuevo", "btn-secundario",
                                        confirmar="¿Volver a mostrar este comentario en la publicación?")
        else:
            quien = f"por {_esc(i['decidido_por'])}" if i.get("decidido_por") else ""
            acciones = f'<span class="texto-suave">{quien}</span>'
        detalle = f'<br><small class="texto-suave">{_esc(i["motivo"])}</small>' if i.get("motivo") else ""
        filas.append(
            "<tr>"
            f'<td data-label="Fecha">{_esc(str(i["creado"])[:16])}</td>'
            f'<td data-label="Motivo">{_esc(_ETIQUETAS_MODERACION.get(i["categoria"], i["categoria"]))}{detalle}'
            f'<br><small class="texto-suave">Detectado por: {_esc(i.get("fuentes", "").replace(",", " + ") or "—")}</small></td>'
            f'<td data-label="Comentario">{_esc(" ".join(str(i["texto"]).split())[:300])}</td>'
            f'<td data-label="Publicación"><code>{_esc(i["publicacion_id"])}</code></td>'
            f'<td data-label="Estado"><span class="estado-tag {clase}">{rotulo}</span></td>'
            f'<td data-label="Acciones">{acciones}</td>'
            "</tr>"
        )
    if not filas:
        filas.append('<tr><td colspan="6" data-label="Estado">Todavía no se marcó ningún comentario.</td></tr>')
    contenido = (
        f'<div class="aviso-info" role="status"><span class="alerta-icono">{_svg_info()}</span>'
        f'<div class="alerta-contenido">{nota}{linea_estado} Ocultar no borra: el comentario sigue existiendo y solo lo ve '
        "quien lo escribió. Eliminar sí es definitivo.</div></div>"
        '<section class="panel"><h2>Comentarios marcados</h2>'
        '<table class="tabla-responsiva"><thead><tr><th>Fecha (UTC)</th><th>Motivo</th><th>Comentario</th>'
        "<th>Publicación</th><th>Estado</th><th>Acciones</th></tr></thead>"
        f"<tbody>{''.join(filas)}</tbody></table></section>"
        + _tabla_estadisticas(estadisticas or {})
    )
    return _marco(sesion, "moderacion", "Moderación de comentarios", contenido, aviso=aviso, error=error)


_FILTROS_PUBLICACIONES = (("pendientes", "Pendientes", ("pendiente", "avisando", "preguntada")),
                          ("etiquetadas", "Etiquetadas", ("etiquetada",)),
                          ("sin_vinculo", "Sin vínculo", ("sin_vinculo",)))
_ESTADOS_PUBLICACION = {"pendiente": "Sin avisar", "avisando": "Avisando", "preguntada": "Esperando decisión",
                        "etiquetada": "Etiquetada", "sin_vinculo": "Sin vínculo"}


def vista_publicaciones(sesion: SesionVista, filas: list[dict], filtro: str, activa: bool, error_servicio: str = "",
                        aviso: str = "", error: str = "") -> str:
    """Publicaciones con sus vínculos, filtradas por estado, y el botón para buscar nuevas ahora."""
    pestanas = " ".join(
        f'<a class="btn btn-chico {"btn-primario" if clave == filtro else "btn-secundario"}" '
        f'href="/admin/publicaciones?filtro={clave}">{rotulo}</a>' for clave, rotulo, _ in _FILTROS_PUBLICACIONES)
    estados = next(e for c, _, e in _FILTROS_PUBLICACIONES if c == filtro)
    filas_html = []
    for f in (f for f in filas if f["estado"] in estados):
        vinculos = " · ".join(f"{t}: {len(f[t])}" for t in ("programas", "seminarios", "eventos") if f[t]) or "—"
        filas_html.append(
            "<tr>"
            f'<td data-label="Publicación">{_esc(" ".join(str(f["epigrafe"]).split())[:120] or "(sin epígrafe)")}'
            f'<br><small class="texto-suave"><code>{_esc(f["publicacion_id"])}</code></small></td>'
            f'<td data-label="Estado">{_ESTADOS_PUBLICACION.get(f["estado"], _esc(f["estado"]))}</td>'
            f'<td data-label="Vínculos">{_esc(vinculos)}</td>'
            f'<td data-label="Acciones"><a class="btn btn-secundario btn-chico" '
            f'href="/admin/publicaciones/{_esc(f["publicacion_id"])}">Editar</a></td></tr>')
    if not filas_html:
        filas_html.append('<tr><td colspan="4" data-label="Estado">No hay publicaciones en esta lista.</td></tr>')
    buscar = (
        '<form method="post" action="/admin/publicaciones/buscar" class="form-inline">'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        '<button type="submit" class="btn-primario">Buscar nuevas ahora</button></form>'
        if activa else
        '<p class="texto-suave">La búsqueda y los avisos por Telegram están apagados: se activan en Configuración '
        "(bloque de Instagram, «Vincular publicaciones»). Igual podés etiquetar a mano.</p>")
    problema = f'<div class="alerta" role="alert">Último problema: {_esc(error_servicio)}</div>' if error_servicio else ""
    contenido = (
        f'<section class="panel"><p>{pestanas}</p>{buscar}{problema}'
        '<table class="tabla-responsiva"><thead><tr><th>Publicación</th><th>Estado</th><th>Vínculos</th>'
        f'<th>Acciones</th></tr></thead><tbody>{"".join(filas_html)}</tbody></table></section>')
    return _marco(sesion, "publicaciones", "Publicaciones", contenido, aviso=aviso, error=error,
                  subtitulo="Con qué programas, seminarios y eventos se vincula cada publicación.")


def _casillas(nombre: str, titulo: str, opciones: list[tuple[int, str]], marcadas: list[int]) -> str:
    conocidos = {i for i, _ in opciones}
    todas = opciones + [(i, f"#{i} (ya no figura en el sitio)") for i in marcadas if i not in conocidos]
    items = "".join(
        f'<label class="casilla"><input type="checkbox" name="{nombre}" value="{i}"'
        f'{" checked" if i in marcadas else ""}> {_esc(t)}</label>' for i, t in todas)
    return (f'<fieldset class="panel"><legend>{titulo}</legend>'
            f'<input type="search" data-filtrar="lista-{nombre}" placeholder="Buscar…" aria-label="Buscar en {titulo}">'
            f'<div id="lista-{nombre}">{items or "<p class=\"texto-suave\">No hay opciones.</p>"}</div></fieldset>')


def vista_editor_publicacion(sesion: SesionVista, fila: dict, programas: list[tuple[int, str]],
                             seminarios: list[tuple[int, str]], eventos: list[tuple[int, str]],
                             aviso: str = "", error: str = "") -> str:
    """Tres listas de casillas (posgrados, seminarios, eventos) con buscador, para vincular 0..N de cada tipo."""
    pid = _esc(fila["publicacion_id"])
    enlace = f'<p><a href="{_esc(fila["enlace"])}" rel="noreferrer noopener">Ver publicación</a></p>' if str(
        fila["enlace"]).startswith("https://") else ""
    contenido = (
        f'<section class="panel"><p>{_esc(" ".join(str(fila["epigrafe"]).split()) or "(sin epígrafe)")}</p>{enlace}</section>'
        f'<form method="post" action="/admin/publicaciones/{pid}">'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        + _casillas("programas", "Posgrados", programas, fila["programas"])
        + _casillas("seminarios", "Seminarios", seminarios, fila["seminarios"])
        + _casillas("eventos", "Eventos", eventos, fila["eventos"])
        + '<button type="submit" class="btn-primario">Guardar</button> '
        '<a class="btn btn-secundario" href="/admin/publicaciones">Volver</a></form>')
    return _marco(sesion, "publicaciones", "Vincular publicación", contenido, aviso=aviso, error=error)


def vista_chat(sesion: SesionVista, conversacion: str, listo: bool, motivo: str = "") -> str:
    """Chat de prueba: el bot real en modo prueba, sin Meta y sin registrar nada."""
    if not listo:
        contenido = (
            f'<p class="aviso-info">{_esc(motivo)}</p>'
            '<p><a class="btn btn-secundario" href="/admin/configuracion">Ir a Configuración</a></p>'
        )
        return _marco(sesion, "chat", "Probar el chat", contenido)
    contenido = (
        '<p class="texto-suave">Conversás con el asistente real (Gemini y datos reales del sitio), '
        "pero en <strong>modo prueba</strong>: no se registran consultas, no se mandan correos y esta "
        "conversación no se mezcla con las de las personas. Cada mensaje usa una llamada a Gemini.</p>"
        f'<div id="chat-ventana" class="chat-ventana" data-conversacion="{_esc(conversacion)}" '
        'role="log" aria-live="polite" aria-label="Conversación de prueba"></div>'
        '<form id="chat-envio" class="chat-envio" method="post" action="/admin/api/chat">'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        '<label for="chat-texto" class="visualmente-oculto">Mensaje</label>'
        '<input id="chat-texto" type="text" name="texto" maxlength="1000" autocomplete="off" '
        'placeholder="Escribí como lo haría una persona en Instagram" required>'
        '<button type="submit">Enviar</button>'
        '<button type="button" id="chat-reiniciar" class="btn-secundario">Conversación nueva</button>'
        "</form>"
        '<noscript><p class="alerta error">Este chat necesita JavaScript.</p></noscript>'
    )
    return _marco(sesion, "chat", "Probar el chat", contenido)


@dataclass(frozen=True)
class CampoConfig:
    variable: str
    grupo: str
    tipo: str  # secreto | texto | bool | numero | opcion
    valor: str  # para un secreto: «configurada» o «vacía», nunca el valor
    origen: str  # «panel» o «.env»
    opciones: tuple[str, ...] = ()


_ETIQUETAS_CONFIG = {
    "gemini_api_key": "Clave de Gemini",
    "gemini_model": "Modelo principal",
    "gemini_fallback_model": "Modelo de respaldo (vacío = sin respaldo)",
    "gemini_thinking_level": "Nivel de razonamiento",
    "meta_graph_api_version": "Versión de Graph (vN.N)",
    "meta_verify_token": "Token de verificación del webhook",
    "meta_instagram_account_id": "ID de la cuenta de Instagram",
    "meta_instagram_access_token": "Token de acceso de Instagram",
    "meta_instagram_app_secret": "Secreto de la app (Instagram)",
    "meta_messenger_page_id": "ID de la página de Facebook",
    "meta_messenger_access_token": "Token de página (Messenger)",
    "meta_messenger_app_secret": "Secreto de la app (Messenger)",
    "meta_instagram_enabled": "Recibir mensajes de Instagram",
    "meta_messenger_enabled": "Recibir mensajes de Messenger",
    "meta_comentarios_enabled": "Atender comentarios de Instagram",
    "meta_send_enabled": "Envíos reales (DMs y registro de consultas)",
    "rate_limit_enabled": "Límites de frecuencia",
    "retention_expiration_enabled": "Expiración de sesiones",
    "retention_purge_enabled": "Purga automática",
    "rate_limit_window_seconds": "Ventana de límites (segundos)",
    "rate_limit_max_messages": "Mensajes por persona en la ventana",
    "rate_limit_active_order_margin": "Margen con un pedido abierto",
    "rate_limit_global_max_llm_calls": "Llamadas a la IA en la ventana (total)",
    "rate_limit_max_queued_per_session": "Mensajes en espera por conversación",
    "session_options_ttl_seconds": "Vigencia de las opciones (segundos)",
    "session_confirmation_ttl_seconds": "Vigencia del resumen a confirmar (segundos)",
    "session_pending_order_ttl_seconds": "Pedido incompleto inactivo (segundos)",
    "session_idle_ttl_seconds": "Sesión inactiva (segundos)",
    "session_uncertain_reconciliation_ttl_seconds": "Conciliación de pedidos inciertos (segundos)",
    "session_retention_days": "Purga tras días sin actividad",
    "retention_purge_interval_seconds": "Intervalo de la purga (segundos)",
    "meta_comentarios_ventana_horas": "Ventana para responder comentarios (horas)",
    "meta_max_pending_events": "Capacidad de la bandeja de entrada",
    "meta_processing_timeout_seconds": "Tiempo máximo por mensaje (segundos)",
    "flacso_inquiries_token": "Token del puente de consultas (WordPress)",
    "meta_moderacion_enabled": "Moderar comentarios (avisar por Telegram con botones)",
    "moderacion_palabras_extra": "Moderación: palabras extra a marcar (coma)",
    "moderacion_palabras_permitidas": "Moderación: palabras que nunca se marcan (coma)",
    "telegram_bot_token": "Token del bot de Telegram",
    "telegram_chat_id": "ID del chat o grupo de Telegram",
    "telegram_usuarios_autorizados": "Usuarios de Telegram autorizados a decidir (IDs, coma; vacío = todo el chat)",
    "public_base_url": "Dirección pública del servicio (https://…), para los botones de Telegram",
}


_SUBTITULOS_CONFIG = {
    "Gemini": "Configuración del modelo de IA principal.",
    "Meta: datos comunes": "Parámetros compartidos de la API de Meta (Instagram, Facebook o Messenger).",
    "Instagram": "Configuración del canal de Instagram.",
    "Facebook (Messenger)": "Configuración del canal de Facebook Messenger.",
    "WhatsApp": "Configuración del canal de WhatsApp.",
    "Telegram": "Avisos al equipo cuando se oculta un comentario hostil.",
    "Envíos y límites": "Reglas generales de envíos y control de uso.",
    "Límites y retención": "Ventanas, cuotas y tiempos de retención del asistente.",
    "Registro de consultas": "Integración para registrar consultas hacia WordPress.",
    "Solo por SSH": "Si se rompen, el servicio o el panel dejan de funcionar: se cambian en el .env del servidor.",
    "Últimos cambios": "Se registra quién cambió qué variable, nunca el valor.",
}


def _control_config(c: CampoConfig) -> str:
    nombre = f"v__{c.variable}"
    ident = f"cfg-{c.variable}"
    if c.tipo == "secreto":
        texto = "configurada: dejá vacío para no cambiarla" if c.valor == "configurada" else "vacía"
        control = (f'<input id="{ident}" type="password" name="{nombre}" autocomplete="new-password" '
                   f'placeholder="{_esc(texto)}">')
        if c.valor == "configurada":
            control += (f'<label class="casilla"><input type="checkbox" name="borrar__{_esc(c.variable)}" value="si">'
                        "Borrarla</label>")
        return control
    if c.tipo in ("bool", "opcion"):
        valores = (("true", "Sí"), ("false", "No")) if c.tipo == "bool" else tuple((o, o) for o in c.opciones)
        opciones = "".join(
            f'<option value="{_esc(v)}"{" selected" if v == c.valor else ""}>{_esc(t)}</option>' for v, t in valores
        )
        return f'<select id="{ident}" name="{nombre}">{opciones}</select>'
    modo = ' inputmode="decimal"' if c.tipo == "numero" else ""
    return f'<input id="{ident}" type="text" name="{nombre}" value="{_esc(c.valor)}"{modo} autocomplete="off">'


def _campo_config(c: CampoConfig) -> str:
    etiqueta = _ETIQUETAS_CONFIG.get(c.variable, c.variable)
    origen = ('<span class="estado-tag estado-activo">fijada en el panel</span>' if c.origen == "panel"
              else '<span class="estado-tag">del .env</span>')
    restaurar = (f'<label class="casilla"><input type="checkbox" name="restaurar__{_esc(c.variable)}" value="si">'
                 "Volver al valor del .env</label>") if c.origen == "panel" else ""
    confirmar = (
        '<label class="casilla casilla-peligro"><input type="checkbox" name="confirmo_envios" value="si">'
        "Confirmo que quiero activar los envíos reales: el bot va a mandar mensajes de verdad y registrar "
        "consultas que disparan correos.</label>"
    ) if c.variable == "meta_send_enabled" and c.valor != "true" else ""
    return (
        '<div class="campo-config">'
        f'<label for="cfg-{_esc(c.variable)}">'
        '<div class="campo-etiqueta-fila">'
        f'<span class="etiqueta-nombre">{_esc(etiqueta)}</span>'
        f'{origen}'
        '</div>'
        f'<span class="ayuda-campo"><code>{_esc(c.variable.upper())}</code></span></label>'
        f"{_control_config(c)}{confirmar}{restaurar}"
        "</div>"
    )


def vista_configuracion(
    sesion: SesionVista,
    campos: list[CampoConfig],
    fijas: list[tuple[str, str, str]],
    historial: list[dict] = (),
    editable: bool = False,
    aviso: str = "",
    error: str = "",
    ia=None,
) -> str:
    """Configuración: un admin la cambia (se aplica sin reiniciar); los demás la ven."""
    envios = any(c.variable == "meta_send_enabled" and c.valor == "true" for c in campos)
    partes = [_banner_ia(ia)] if ia is not None and ia.ok is False else []
    if envios:
        partes.append(
            '<div class="alerta-envios" role="status">'
            f'<span class="alerta-icono">{_svg_alerta_peligro()}</span>'
            '<div class="alerta-contenido">'
            "<strong>Envíos reales activados:</strong> el bot manda mensajes y registra consultas de verdad."
            '</div>'
            '<button type="button" class="btn-cerrar-alerta" aria-label="Cerrar aviso">&times;</button>'
            '</div>'
        )
    if editable:
        partes.append(
            '<div class="aviso-info" role="status">'
            f'<span class="alerta-icono">{_svg_info()}</span>'
            '<div class="alerta-contenido">'
            "Los cambios se aplican al guardar, sin reiniciar el servicio. Antes se valida todo y, si cambia Gemini, "
            "se lo prueba. Lo que se fija acá tiene prioridad sobre el <code>.env</code> y sobre <code>asistente-config</code>. "
            "Los secretos nunca se muestran. Aplicar detiene un momento la atención de mensajes: un mensaje que se estaba "
            "procesando queda en revisión."
            '</div>'
            '<button type="button" class="btn-cerrar-alerta" aria-label="Cerrar aviso">&times;</button>'
            '</div>'
        )
        grupos: dict[str, list[CampoConfig]] = {}
        for c in campos:
            grupos.setdefault(c.grupo, []).append(c)
        # WhatsApp todavía no existe en el código: solo se anuncia, sin campos ni variables.
        whatsapp = (
            '<fieldset class="panel-config canal-en-proceso" aria-disabled="true">'
            '<legend>WhatsApp</legend>'
            '<details class="config-desplegable"><summary class="seccion-cabecera">'
            f'<div class="seccion-icono">{_svg_icono_seccion("WhatsApp")}</div>'
            '<div class="seccion-textos">'
            '<h2 class="seccion-titulo">WhatsApp</h2>'
            f'<p class="seccion-subtitulo">{_esc(_SUBTITULOS_CONFIG["WhatsApp"])}</p>'
            '</div>'
            '</summary>'
            '<div class="caja-en-proceso">'
            '<span class="badge-proceso">En proceso</span>'
            '<span class="texto-en-proceso">Todavía no está disponible; cuando esté listo, las credenciales se van a cargar acá.</span>'
            '</div>'
            '</details></fieldset>'
        )
        bloques = []
        for grupo, lista in grupos.items():
            cabecera = (
                '<summary class="seccion-cabecera">'
                f'<div class="seccion-icono">{_svg_icono_seccion(grupo)}</div>'
                '<div class="seccion-textos">'
                f'<h2 class="seccion-titulo">{_esc(grupo)}</h2>'
                f'<p class="seccion-subtitulo">{_esc(_SUBTITULOS_CONFIG.get(grupo, ""))}</p>'
                '</div>'
                '</summary>'
            )
            extra = ""
            if grupo == "Telegram":
                # Botón del mismo formulario que envía a otra ruta: prueba con lo ya aplicado, sin guardar nada.
                extra = (
                    '<div class="acciones-formulario">'
                    '<button type="submit" class="btn-secundario" formaction="/admin/configuracion/telegram-prueba" '
                    'formnovalidate>Enviar mensaje de prueba</button>'
                    '<span class="texto-suave">Usa el token y el chat ya aplicados (no guarda lo que hayas escrito).</span>'
                    '<button type="submit" class="btn-secundario" formaction="/admin/configuracion/telegram-botones-prueba" '
                    'formnovalidate>Probar botones de Telegram</button>'
                    '<span class="texto-suave">Envía botones de prueba; no modifican comentarios. Requiere moderación activa.</span>'
                    '</div>'
                )
            bloques.append(
                f'<fieldset class="panel-config">'
                f'<legend>{_esc(grupo)}</legend>'
                f'<details class="config-desplegable">'
                f'{cabecera}'
                f'<div class="campos-config">{"".join(_campo_config(c) for c in lista)}</div>'
                f'{extra}'
                f'</details></fieldset>'
            )
            if grupo == "Facebook (Messenger)":
                bloques.append(whatsapp)

        partes.append(
            '<form method="post" action="/admin/configuracion">'
            f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
            f'{"".join(bloques)}'
            '<div class="acciones-formulario">'
            f'<button type="submit" class="btn-guardar">{_svg_guardar()}<span>Aplicar cambios</span></button>'
            '</div>'
            "</form>"
        )
    else:
        motivo = ("Solo un usuario con rol admin puede cambiar la configuración." if sesion.rol != "admin"
                  else "Cambiar la configuración requiere una base de datos persistente.")
        partes.append(
            '<div class="aviso-info" role="status">'
            f'<span class="alerta-icono">{_svg_info()}</span>'
            f'<div class="alerta-contenido">{_esc(motivo)} Los secretos nunca se muestran.</div>'
            '</div>'
        )
        filas = "".join(
            "<tr>"
            f'<td data-label="Variable"><code>{_esc(c.variable)}</code></td>'
            f'<td data-label="Valor"><strong>{_esc(c.valor)}</strong></td>'
            f'<td data-label="Origen">{_esc(c.origen)}</td>'
            "</tr>"
            for c in campos
        )
        partes.append(
            '<section class="panel-config">'
            '<div class="seccion-cabecera">'
            f'<div class="seccion-icono">{_svg_icono_seccion("Configuración editable")}</div>'
            '<div class="seccion-textos">'
            '<h2 class="seccion-titulo">Configuración editable</h2>'
            '<p class="seccion-subtitulo">Parámetros actuales del asistente.</p>'
            '</div>'
            '</div>'
            '<table class="tabla-responsiva">'
            "<thead><tr><th>Variable</th><th>Valor</th><th>Origen</th></tr></thead>"
            f"<tbody>{filas}</tbody></table></section>"
        )

    filas_fijas = "".join(
        "<tr>"
        f'<td data-label="Variable"><code>{_esc(variable)}</code></td>'
        f'<td data-label="Valor"><strong>{_esc(valor)}</strong></td>'
        f'<td data-label="Nota">{_esc(nota)}</td>'
        "</tr>"
        for variable, valor, nota in fijas
    )
    partes.append(
        '<section class="panel-config">'
        '<div class="seccion-cabecera">'
        f'<div class="seccion-icono">{_svg_icono_seccion("Solo por SSH")}</div>'
        '<div class="seccion-textos">'
        '<h2 class="seccion-titulo">Solo por SSH</h2>'
        f'<p class="seccion-subtitulo">{_esc(_SUBTITULOS_CONFIG["Solo por SSH"])}</p>'
        '</div>'
        '</div>'
        '<table class="tabla-responsiva"><thead><tr><th>Variable</th><th>Valor</th><th>Nota</th></tr></thead>'
        f"<tbody>{filas_fijas}</tbody></table></section>"
    )

    if historial:
        filas_historial = "".join(
            "<tr>"
            f'<td data-label="Fecha">{_esc(str(h.get("fecha", ""))[:16])}</td>'
            f'<td data-label="Usuario">{_esc(h.get("usuario", ""))}</td>'
            f'<td data-label="Variable"><code>{_esc(h.get("variable", ""))}</code></td>'
            f'<td data-label="Acción">{"volvió al .env" if h.get("accion") == "restaurar" else "cambio"}</td>'
            "</tr>"
            for h in historial
        )
        partes.append(
            '<section class="panel-config">'
            '<div class="seccion-cabecera">'
            f'<div class="seccion-icono">{_svg_icono_seccion("Últimos cambios")}</div>'
            '<div class="seccion-textos">'
            '<h2 class="seccion-titulo">Últimos cambios</h2>'
            f'<p class="seccion-subtitulo">{_esc(_SUBTITULOS_CONFIG["Últimos cambios"])}</p>'
            '</div>'
            '</div>'
            '<table class="tabla-responsiva"><thead><tr><th>Fecha (UTC)</th><th>Usuario</th><th>Variable</th>'
            f"<th>Acción</th></tr></thead><tbody>{filas_historial}</tbody></table></section>"
        )
    return _marco(
        sesion,
        "configuracion",
        "Configuración del servicio",
        "".join(partes),
        aviso=aviso,
        error=error,
        subtitulo="Ajustá los parámetros del Asistente IA, sus canales y sus límites de uso.",
    )


def vista_usuarios(
    sesion: SesionVista,
    usuarios: list[dict],
    aviso: str = "",
    error: str = "",
) -> str:
    """Pantalla de administración de cuentas de usuario (solo rol admin)."""
    filas = []
    for u in usuarios:
        nombre = str(u.get("usuario", ""))
        rol = str(u.get("rol", "editor"))
        activo = bool(u.get("activo", False))
        ultimo = str(u.get("ultimo_ingreso") or "Nunca")
        etiqueta_activo = "Activo" if activo else "Inactivo"
        clase_activo = "estado-tag estado-activo" if activo else "estado-tag estado-inactivo"

        confirmar_baja = f"¿Seguro que querés desactivar al usuario «{nombre}»?"
        confirmar_clave = f"¿Seguro que querés reiniciar la contraseña de «{nombre}»?"

        form_desactivar = (
            f'<form method="post" action="/admin/usuarios/desactivar" class="form-inline" data-confirmar="{_esc(confirmar_baja)}">'
            f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
            f'<input type="hidden" name="usuario" value="{_esc(nombre)}">'
            f'<button type="submit" class="btn-peligro btn-chico" data-confirmar="{_esc(confirmar_baja)}">Desactivar</button>'
            "</form>"
            if activo
            else '<span class="texto-suave">Desactivado</span>'
        )

        form_reiniciar = (
            f'<form method="post" action="/admin/usuarios/reiniciar" class="form-inline" data-confirmar="{_esc(confirmar_clave)}">'
            f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
            f'<input type="hidden" name="usuario" value="{_esc(nombre)}">'
            '<input type="password" name="clave" class="input-inline" '
            f'placeholder="Nueva clave (mín. 11)" aria-label="Nueva clave para {_esc(nombre)}" '
            'required minlength="11" autocomplete="new-password">'
            f'<button type="submit" class="btn-secundario btn-chico" data-confirmar="{_esc(confirmar_clave)}">Reiniciar clave</button>'
            "</form>"
        )

        filas.append(
            "<tr>"
            f'<td data-label="Usuario"><strong>{_esc(nombre)}</strong></td>'
            f'<td data-label="Rol"><span class="insignia-rol">{_esc(rol)}</span></td>'
            f'<td data-label="Activo"><span class="{clase_activo}">{etiqueta_activo}</span></td>'
            f'<td data-label="Último ingreso">{_esc(ultimo)}</td>'
            f'<td data-label="Acciones">{form_desactivar} {form_reiniciar}</td>'
            "</tr>"
        )

    if not filas:
        filas.append('<tr><td colspan="5" data-label="Estado">No hay usuarios registrados.</td></tr>')

    contenido = (
        '<p class="subtitulo">'
        "Administrá quiénes pueden ingresar al panel. El rol <code>editor</code> gestiona palabras clave y consulta el estado; el rol <code>admin</code> además cierra revisiones y administra usuarios."
        "</p>"
        '<section class="panel">'
        "<h2>Usuarios registrados</h2>"
        '<table class="tabla-responsiva">'
        "<thead><tr>"
        "<th>Usuario</th><th>Rol</th><th>Estado</th><th>Último ingreso</th><th>Acciones</th>"
        "</tr></thead>"
        f"<tbody>{''.join(filas)}</tbody>"
        "</table>"
        "</section>"
        "<fieldset>"
        "<legend>Crear nuevo usuario</legend>"
        '<form method="post" action="/admin/usuarios/crear">'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        '<label for="nuevo-usuario">Nombre de usuario'
        '<input id="nuevo-usuario" type="text" name="usuario" required maxlength="64" autocomplete="off">'
        "</label>"
        '<label for="nuevo-rol">Rol'
        '<select id="nuevo-rol" name="rol">'
        '<option value="editor">editor</option>'
        '<option value="admin">admin</option>'
        "</select>"
        "</label>"
        '<label for="nueva-clave-usuario">Contraseña inicial (mínimo 11 caracteres)'
        '<input id="nueva-clave-usuario" type="password" name="clave" required minlength="11" autocomplete="new-password">'
        "</label>"
        '<div class="acciones-formulario">'
        '<button type="submit">Crear usuario</button>'
        "</div>"
        "</form>"
        "</fieldset>"
    )
    return _marco(sesion, "usuarios", "Usuarios del panel", contenido, aviso=aviso, error=error)


def vista_cambiar_clave(
    sesion: SesionVista,
    error: str = "",
    aviso: str = "",
) -> str:
    """Pantalla para cambiar la contraseña del usuario conectado."""
    contenido = (
        '<p class="subtitulo">'
        "Elegí una contraseña nueva de al menos 11 caracteres."
        "</p>"
        "<fieldset>"
        "<legend>Cambiar contraseña</legend>"
        '<form method="post" action="/admin/clave">'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        '<label for="clave-actual">Contraseña actual'
        '<input id="clave-actual" type="password" name="actual" required autocomplete="current-password">'
        "</label>"
        '<label for="clave-nueva">Nueva contraseña (mínimo 11 caracteres)'
        '<input id="clave-nueva" type="password" name="nueva" required minlength="11" autocomplete="new-password">'
        "</label>"
        '<label for="clave-repetir">Repetir nueva contraseña'
        '<input id="clave-repetir" type="password" name="repetir" required minlength="11" autocomplete="new-password">'
        "</label>"
        '<div class="acciones-formulario">'
        '<button type="submit">Guardar nueva contraseña</button>'
        "</div>"
        "</form>"
        "</fieldset>"
    )
    return _marco(sesion, "clave", "Cambiar clave", contenido, aviso=aviso, error=error)
