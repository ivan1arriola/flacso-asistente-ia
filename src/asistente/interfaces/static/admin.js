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

  document.addEventListener("click", function (ev) {
    var boton = ev.target.closest("[data-editar-config]");
    if (!boton) return;

    var control = document.getElementById(boton.getAttribute("aria-controls"));
    var opciones = boton.closest(".campo-config").querySelector(".campo-opciones");
    var editar = control.disabled;
    control.disabled = !editar;
    boton.firstElementChild.textContent = editar ? "Cancelar" : boton.dataset.editarConfig;

    if (opciones) {
      opciones.hidden = !editar;
      opciones.querySelectorAll("input").forEach(function (casilla) {
        casilla.disabled = !editar;
        if (!editar) casilla.checked = casilla.defaultChecked;
      });
    }

    if (editar) {
      control.focus();
      return;
    }
    if (control instanceof HTMLSelectElement) {
      var opcion = control.querySelector("option[selected]");
      control.selectedIndex = opcion ? opcion.index : 0;
    } else {
      control.value = control.defaultValue;
    }
    boton.focus();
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
      previaPrivado.textContent = apertura + "\n\n[" + detalle + sufijo + "]";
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
      // Quién habla, para lectores de pantalla: la posición y el color solo se ven.
      var quien = document.createElement("span");
      quien.className = "visualmente-oculto";
      quien.textContent = clase === "chat-burbuja-persona" ? "Vos: " : "Asistente: ";
      var cuerpo = document.createElement("span");
      cuerpo.textContent = texto;
      d.appendChild(quien);
      d.appendChild(cuerpo);
      chat.appendChild(d);
      chat.scrollTop = chat.scrollHeight;
      return cuerpo;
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
    var enviar = function (texto, titulo) {
      texto = texto.trim();
      if (!texto) { return; }
      limpiarOpciones();
      burbuja("chat-burbuja-persona", titulo || texto);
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
          espera.parentNode.classList.add("chat-burbuja-error");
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
              b.addEventListener("click", function () { enviar(o.valor || o.titulo, o.titulo); });
            }
            caja.appendChild(b);
          });
          chat.appendChild(caja);
        }
        chat.scrollTop = chat.scrollHeight;
      }).catch(function () {
        espera.textContent = "No se pudo conectar con el servidor.";
        espera.parentNode.classList.add("chat-burbuja-error");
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
