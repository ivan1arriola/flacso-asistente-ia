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
      var alerta = btn.closest(".alerta, .aviso-info");
      if (alerta) {
        alerta.remove();
      }
    }
  });

  // Secretos: «Reemplazar» abre el campo; «Cancelar» lo vuelve a cerrar y descarta lo escrito.
  var editarSecreto = function (boton, abrir) {
    var control = document.getElementById(boton.getAttribute("aria-controls"));
    var opciones = boton.closest(".campo-config").querySelector(".campo-opciones");
    control.disabled = control.hidden = !abrir;
    if (!abrir) control.value = "";
    boton.firstElementChild.textContent = abrir ? "Cancelar" : boton.dataset.editarConfig;
    if (opciones) {
      opciones.hidden = !abrir;
      opciones.querySelectorAll("input").forEach(function (casilla) {
        casilla.disabled = !abrir;
        if (!abrir) casilla.checked = false;
      });
    }
    (abrir ? control : boton).focus();
  };

  document.addEventListener("click", function (ev) {
    var boton = ev.target.closest("[data-editar-config]");
    if (!boton) return;
    var control = document.getElementById(boton.getAttribute("aria-controls"));
    editarSecreto(boton, control.disabled);
    contarCambios();
  });

  // Configuración: la barra «Guardar» aparece solo cuando algo difiere de lo cargado.
  var formConfig = document.querySelector("form[data-config]");
  var contarCambios = function () {
    if (!formConfig) return;
    var n = 0;
    Array.prototype.forEach.call(formConfig.elements, function (el) {
      if (el.disabled || !el.name || el.name === "csrf" || el.name === "confirmar" || el.name === "confirmacion") return;
      if (el.type === "checkbox") {
        if (el.checked !== el.defaultChecked) n++;
      } else if (el.tagName === "SELECT") {
        var inicial = Array.prototype.findIndex.call(el.options, function (o) { return o.defaultSelected; });
        if (el.selectedIndex !== Math.max(inicial, 0)) n++;
      } else if (el.tagName === "INPUT" && el.value !== el.defaultValue) {
        n++;
      }
    });
    var barra = formConfig.querySelector("[data-barra-guardar]");
    barra.hidden = n === 0;
    barra.querySelector("[data-contador]").textContent = n === 1 ? "1 cambio sin guardar" : n + " cambios sin guardar";
  };
  if (formConfig) {
    formConfig.addEventListener("input", contarCambios);
    formConfig.addEventListener("change", contarCambios);
    formConfig.addEventListener("reset", function () {
      window.setTimeout(function () {
        formConfig.querySelectorAll("[data-editar-config]").forEach(function (boton) {
          var control = document.getElementById(boton.getAttribute("aria-controls"));
          if (!control.disabled) editarSecreto(boton, false);
        });
        contarCambios();
      }, 0);
    });
    contarCambios();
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
    nota("Probás el bot real, en modo prueba: no se registran pedidos de más información ni se envían correos.");
  }
})();
