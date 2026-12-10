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
