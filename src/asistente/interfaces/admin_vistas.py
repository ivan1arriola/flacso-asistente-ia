"""Vistas HTML, hoja de estilos y cliente JS del panel de administración.

Funciones puras que devuelven `str` con HTML, CSS o JS completo. No importan FastAPI ni la base
de datos. Todos los valores dinámicos se escapan con `html.escape`. Compatible con
`Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'`
(sin estilos ni scripts inline).
"""

from dataclasses import dataclass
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
  --radius: 6px;
}

@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f1720;
    --surface: #18222f;
    --surface-alt: #1f2d3d;
    --border: #314256;
    --text: #e6edf3;
    --text-muted: #9fb0c2;
    --primary: #4c8eda;
    --primary-hover: #69a3e6;
    --primary-contrast: #0b1219;
    --accent: #6cb0ff;
    --ok-bg: #132e1e;
    --ok-border: #2ea043;
    --ok-text: #7ee787;
    --error-bg: #36181a;
    --error-border: #f85149;
    --error-text: #ffa198;
    --warn-bg: #332711;
    --warn-border: #d29922;
    --warn-text: #f2cc60;
    --danger: #e5534b;
    --danger-hover: #f47067;
    --focus: #6cb0ff;
    --shadow: 0 1px 4px rgba(0, 0, 0, 0.35);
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
  flex-direction: column;
  gap: 2px;
}

.marca-institucion {
  font-size: 0.78rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--text-muted);
}

.marca-titulo {
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--text);
  text-decoration: none;
}

.navegacion {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.nav-enlace {
  display: inline-block;
  padding: 6px 11px;
  border-radius: var(--radius);
  text-decoration: none;
  color: var(--text);
  font-weight: 500;
  border: 1px solid transparent;
}

.nav-enlace:hover {
  background: var(--surface-alt);
}

.nav-enlace-activo {
  background: var(--primary);
  color: var(--primary-contrast);
}

.nav-enlace-activo:hover {
  background: var(--primary-hover);
  color: var(--primary-contrast);
}

.barra-usuario {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  font-size: 0.92rem;
}

.insignia-usuario {
  color: var(--text-muted);
}

.insignia-rol {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 600;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  color: var(--text);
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

.campos-config {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 4px 20px;
}

.campo-config {
  padding: 8px 0;
}

.campo-config code {
  font-size: 0.8rem;
  color: var(--text-muted);
}

label.casilla {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 400;
  margin-top: 6px;
}

.visualmente-oculto {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}

.chat-ventana {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 280px;
  max-height: 60vh;
  overflow-y: auto;
  padding: 12px;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

.chat-burbuja {
  max-width: 85%;
  padding: 8px 12px;
  border-radius: 14px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.chat-burbuja-persona {
  align-self: flex-end;
  background: var(--primary);
  color: var(--primary-contrast);
}

.chat-burbuja-bot {
  align-self: flex-start;
  background: var(--surface);
  border: 1px solid var(--border);
}

.chat-opciones {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-self: flex-start;
}

.chat-nota {
  align-self: center;
  font-size: 0.85rem;
  color: var(--text-muted);
}

.chat-envio {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.chat-envio input[type="text"] {
  flex: 1;
  min-width: 200px;
}

.selector-publicacion {
  margin-top: 12px;
}

.canal-en-proceso {
  opacity: 0.75;
  border-style: dashed;
}

.alerta-envios {
  background: var(--error-bg);
  border-left: 4px solid var(--error-border);
  color: var(--error-text);
  padding: 10px 14px;
  border-radius: var(--radius);
  margin: 0 0 16px;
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
})();
"""


def _alertas(aviso: str = "", error: str = "") -> str:
    partes: list[str] = []
    if aviso:
        partes.append(f'<p class="alerta ok" role="status">{_esc(aviso)}</p>')
    if error:
        partes.append(f'<p class="alerta error" role="alert">{_esc(error)}</p>')
    return "".join(partes)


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
) -> str:
    items_nav = [
        ("palabras", "/admin/palabras", "Palabras clave"),
        ("chat", "/admin/chat", "Probar chat"),
        ("estado", "/admin/estado", "Estado"),
        ("configuracion", "/admin/configuracion", "Configuración"),
    ]
    if sesion.rol == "admin":
        items_nav.append(("usuarios", "/admin/usuarios", "Usuarios"))

    enlaces_nav = []
    for clave, ruta, etiqueta in items_nav:
        clase = "nav-enlace nav-enlace-activo" if clave == seccion_activa else "nav-enlace"
        aria = ' aria-current="page"' if clave == seccion_activa else ""
        enlaces_nav.append(f'<a href="{ruta}" class="{clase}"{aria}>{_esc(etiqueta)}</a>')

    clase_clave = "nav-enlace nav-enlace-activo" if seccion_activa == "clave" else "nav-enlace"
    aria_clave = ' aria-current="page"' if seccion_activa == "clave" else ""

    cuerpo = (
        '<a class="skip-link" href="#contenido-principal">Saltar al contenido</a>'
        '<header class="encabezado">'
        '<div class="encabezado-interior">'
        '<div class="marca">'
        '<span class="marca-institucion">FLACSO Uruguay</span>'
        '<a href="/admin/palabras" class="marca-titulo">Panel del Asistente IA</a>'
        "</div>"
        '<nav class="navegacion" aria-label="Navegación principal">'
        + " ".join(enlaces_nav)
        + "</nav>"
        '<div class="barra-usuario">'
        f'<span class="insignia-usuario">Conectado como <strong>{_esc(sesion.usuario)}</strong></span>'
        f'<span class="insignia-rol">{_esc(sesion.rol)}</span>'
        f'<a href="/admin/clave" class="{clase_clave}"{aria_clave}>Cambiar clave</a>'
        '<form method="post" action="/admin/salir" class="form-inline">'
        f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
        '<button type="submit" class="btn-secundario btn-chico">Salir</button>'
        "</form>"
        "</div>"
        "</div>"
        "</header>"
        '<main id="contenido-principal" class="contenedor">'
        f"<h1>{_esc(titulo)}</h1>"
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
        '<label for="campo-publicacion">ID o enlace de la publicación'
        '<span class="ayuda-campo">Se completa solo al elegir una; también podés pegar el enlace '
        "(instagram.com/p/…) o el ID numérico.</span>"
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
        '<p class="subtitulo">'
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
        '<label class="casilla"><input type="checkbox" name="confirmo_envios" value="si">'
        "Confirmo que quiero activar los envíos reales: el bot va a mandar mensajes de verdad y registrar "
        "consultas que disparan correos.</label>"
    ) if c.variable == "meta_send_enabled" and c.valor != "true" else ""
    return (
        '<div class="campo-config">'
        f'<label for="cfg-{_esc(c.variable)}">{_esc(etiqueta)} {origen}'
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
) -> str:
    """Configuración: un admin la cambia (se aplica sin reiniciar); los demás la ven."""
    envios = any(c.variable == "meta_send_enabled" and c.valor == "true" for c in campos)
    partes = []
    if envios:
        partes.append('<p class="alerta-envios" role="status"><strong>Envíos reales activados:</strong> '
                      "el bot manda mensajes y registra consultas de verdad.</p>")
    if editable:
        partes.append(
            '<p class="aviso-info">Los cambios se aplican al guardar, sin reiniciar el servicio. Antes se valida '
            "todo y, si cambia Gemini, se lo prueba. Lo que se fija acá tiene prioridad sobre el <code>.env</code> "
            "y sobre <code>asistente-config</code>. Los secretos nunca se muestran. Aplicar detiene un momento la "
            "atención de mensajes: un mensaje que se estaba procesando queda en revisión.</p>"
        )
        grupos: dict[str, list[CampoConfig]] = {}
        for c in campos:
            grupos.setdefault(c.grupo, []).append(c)
        # WhatsApp todavía no existe en el código: solo se anuncia, sin campos ni variables.
        whatsapp = (
            '<fieldset class="canal-en-proceso" aria-disabled="true"><legend>WhatsApp</legend>'
            '<p class="texto-suave"><span class="estado-tag">En proceso</span> Todavía no está disponible: '
            "cuando esté listo, sus credenciales se van a cargar acá.</p></fieldset>"
        )
        bloques = "".join(
            f"<fieldset><legend>{_esc(grupo)}</legend>"
            f'<div class="campos-config">{"".join(_campo_config(c) for c in lista)}</div></fieldset>'
            + (whatsapp if grupo == "Facebook (Messenger)" else "")
            for grupo, lista in grupos.items()
        )
        partes.append(
            '<form method="post" action="/admin/configuracion">'
            f'<input type="hidden" name="csrf" value="{_esc(sesion.csrf)}">'
            f"{bloques}"
            '<div class="acciones-formulario"><button type="submit">Aplicar cambios</button></div>'
            "</form>"
        )
    else:
        motivo = ("Solo un usuario con rol admin puede cambiar la configuración." if sesion.rol != "admin"
                  else "Cambiar la configuración requiere una base de datos persistente.")
        partes.append(f'<p class="aviso-info">{_esc(motivo)} Los secretos nunca se muestran.</p>')
        filas = "".join(
            "<tr>"
            f'<td data-label="Variable"><code>{_esc(c.variable)}</code></td>'
            f'<td data-label="Valor"><strong>{_esc(c.valor)}</strong></td>'
            f'<td data-label="Origen">{_esc(c.origen)}</td>'
            "</tr>"
            for c in campos
        )
        partes.append(
            '<section class="panel"><h2>Configuración editable</h2><table class="tabla-responsiva">'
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
        '<section class="panel"><h2>Solo por SSH</h2>'
        '<p class="texto-suave">Si se rompen, el servicio o el panel dejan de funcionar: se cambian en el '
        "<code>.env</code> del servidor.</p>"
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
            '<section class="panel"><h2>Últimos cambios</h2>'
            '<p class="texto-suave">Se registra quién cambió qué variable, nunca el valor.</p>'
            '<table class="tabla-responsiva"><thead><tr><th>Fecha (UTC)</th><th>Usuario</th><th>Variable</th>'
            f"<th>Acción</th></tr></thead><tbody>{filas_historial}</tbody></table></section>"
        )
    return _marco(sesion, "configuracion", "Configuración del servicio", "".join(partes), aviso=aviso, error=error)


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
