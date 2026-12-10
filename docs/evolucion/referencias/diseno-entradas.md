# Referencia: extracción textual del PDF original

<PARSED TEXT FOR PAGE: 1 / 6>
                  REDISEÑO DEL BOT DE META
 Cómo puede comenzar una conversación y qué información debe recibir el sistema

 Una arquitectura compartida para tres canales




                       Instagram                                    Messenger                     WhatsApp




                                                                CONTRATO COMÚN
                                                      identidad · origen · contexto · contenido




 Idea central
 Cada forma de iniciar una charla tendrá una ficha propia: qué ocurrió, qué datos llegan, qué contexto se conserva y
 qué información puede faltar. Después, todas las entradas se traducen a un contrato común para que el motor
 conversacional no dependa del canal.



  Alcance de esta versión
  Mapa conceptual y ejemplos para ordenar el diseño. No es todavía una especificación final de los webhooks ni
  confirma que todas las opciones estén habilitadas en las cuentas de FLACSO.




FLACSO Uruguay · Rediseño del bot de Meta · Documento de trabajo                                      Versión 1.1 · Página 1
<PARSED TEXT FOR PAGE: 2 / 6>
 1. Primero: distinguir cuatro conceptos
 No todo lo que ocurre antes de una conversación es un inicio de chat. Separar estos conceptos evita crear flujos
 incorrectos.

  Concepto                      Pregunta que responde                Ejemplo

  Origen                        ¿Desde dónde llegó?                  Anuncio de Instagram, web, QR, perfil.


  Mecanismo de entrada          ¿Qué hizo la persona?                Envió un mensaje, respondió una historia, tocó un enlace.


  Evento recibido               ¿Qué notifica la plataforma?         Mensaje, postback, referencia, respuesta interactiva.


  Contexto                      ¿Qué sabemos al comenzar?            Campaña, publicación, texto precargado, opción
                                                                     seleccionada.




 El recorrido general
 De la procedencia al contrato que consume el bot




                 Origen                              Acción                       Evento                              Contrato
             anuncio, web, QR                      mensaje, clic                 recibido                            normalizado




 Ejemplo: alguien ve un anuncio de un seminario en Instagram, toca el botón de mensaje y escribe «Quiero
 información». El anuncio es el origen; enviar el texto es la acción; Meta notifica un mensaje con referencia publicitaria;
 el adaptador construye la interfaz correspondiente.




FLACSO Uruguay · Rediseño del bot de Meta · Documento de trabajo                                               Versión 1.1 · Página 2
<PARSED TEXT FOR PAGE: 3 / 6>
 2. Mapa de mecanismos por canal
 Inventario inicial para orientar el descubrimiento. Algunos mecanismos producen un mensaje entrante; otros son
 eventos previos o continuaciones. Cada caso debe verificarse contra los webhooks y permisos reales.

  Instagram                                      Messenger                                   WhatsApp


  Mensaje directo                                Mensaje a la página                         Mensaje al número
  Respuesta a historia                           Anuncio Click-to-Messenger                  Enlace wa.me
  Anuncio que abre Direct                        Enlace m.me                                 Código QR
  Enlace ig.me                                   Get Started                                 Anuncio Click-to-WhatsApp
  Pregunta sugerida / icebreaker                 Menú persistente                            Botón desde web o redes
  Menú y postback                                Botones y respuestas rápidas                Respuesta a plantilla
  Respuesta rápida                               Respuesta privada tras comentario           Botones interactivos
  Respuesta privada tras comentario              Respuesta a mensaje institucional           Listas interactivas
  Mención (según evento habilitado)                                                          Respuesta de WhatsApp Flow




 Tres grupos que deben mantenerse separados

  A. Inicio efectivo                             B. Activación previa                        C. Continuación


  La persona envía un mensaje o una              Un comentario o mención puede habilitar     La persona pulsa un botón, responde una
  respuesta que el canal entrega al bot.         una respuesta privada, pero todavía no      lista o sigue una conversación existente.
                                                 constituye necesariamente un chat
                                                 entrante.



 Los botones, enlaces, anuncios y comentarios no siempre generan el mismo tipo de webhook. El contrato debe describir el evento
 efectivamente recibido, no asumirlo por el nombre comercial del mecanismo.




FLACSO Uruguay · Rediseño del bot de Meta · Documento de trabajo                                                     Versión 1.1 · Página 3
<PARSED TEXT FOR PAGE: 4 / 6>
 3. Qué información tendrá cada interfaz
 Cada mecanismo tendrá una ficha propia, pero todas compartirán una estructura base. Así evitamos repetir campos y
 mantenemos los datos particulares del canal.

 Partes que componen la interfaz de entrada




                                                                   Entrada específica
                                                             (p. ej. anuncio de WhatsApp)




                    QUIÉN                            DE DÓNDE                                 QUÉ ENVIÓ                  QUÉ NOTIFICÓ
                ID de usuario                       canal, origen                             texto, audio                evento, fecha
              cuenta receptora                    campaña, anuncio                           botón, archivo              payload original




                                                                 CONTRATO COMÚN
                                                        identidad + origen + contexto + evento




 Ficha de una entrada: ejemplo simplificado
  Campo                           Ejemplo: anuncio Click-to-WhatsApp

  Canal                           WhatsApp

  Mecanismo                       La persona llega desde un anuncio y envía un mensaje.

  Identidad                       Identificador de WhatsApp del participante y su ámbito.

  Procedencia                     Origen publicitario; identificador del anuncio si Meta lo informa.

  Contexto                        Texto del anuncio y texto enviado por la persona, si están disponibles.

  Evento                          ID del mensaje, tipo de webhook, fecha de recepción y payload original.

  Datos faltantes                 Se marcan como desconocidos; no se inventan ni se presentan como confirmados.




FLACSO Uruguay · Rediseño del bot de Meta · Documento de trabajo                                                  Versión 1.1 · Página 4
<PARSED TEXT FOR PAGE: 5 / 6>
 4. De la entrada al flujo conversacional
 La interfaz no decide por sí sola qué debe responder el bot. Describe cómo llegó el mensaje y qué información está
 disponible. Después, el sistema identifica la intención y selecciona un flujo.

 El contrato de entrada conecta el canal con los flujos


                                                                     1. Recibir evento
                                                                        Meta / canal




                                                                    2. Construir interfaz
                                                                        normalizada




                                                                   3. Recuperar contexto
                                                                         e historial




                                                                   4. Identificar intención




                Consultar oferta                                     Consultar precios            Atención humana




 Reglas de diseño
 • Una entrada debe poder describirse aunque falten datos de origen.
 • Los identificadores de cada plataforma conservan su ámbito; no se mezclan entre canales.
 • El payload original se conserva para auditoría y diagnóstico.
 • Un comentario o una mención no se trata automáticamente como una conversación iniciada.
 • Un botón o una respuesta interactiva puede continuar una conversación existente.
 • Las restricciones de mensajería se documentan por canal y no se confunden con el estado funcional del flujo.




FLACSO Uruguay · Rediseño del bot de Meta · Documento de trabajo                                      Versión 1.1 · Página 5
<PARSED TEXT FOR PAGE: 6 / 6>
 5. Qué falta validar antes de cerrar los contratos
 Este documento ordena el problema, pero todavía no afirma que cada mecanismo esté habilitado en las cuentas de
 FLACSO. La siguiente etapa es contrastar el inventario con el código, los permisos, las suscripciones de webhook y
 los payloads reales.

  Verificación                Qué hay que comprobar                                          Resultado esperado

  Cuenta y canal              Instagram, página de Facebook y cuenta/número de               Identificar cuentas receptoras y permisos.
                              WhatsApp conectados.


  Webhooks                    Campos suscritos y tipos de evento habilitados.                Mapa real de eventos recibidos.


  Referencias                 Qué datos llegan desde anuncios, enlaces, historias y          Campos confirmados y no disponibles.
                              publicaciones.


  Interacciones               Postbacks, respuestas rápidas, listas, botones y Flows.        Contratos específicos de interacción.


  Restricciones               Ventanas, plantillas, permisos y límites por canal.            Reglas operativas verificadas.


  Ejemplos                    Capturar payloads anonimizados de cada mecanismo               Ejemplos para probar los adaptadores.
                              disponible.




 Orden de trabajo recomendado
     1       Inventariar               Listar los mecanismos posibles en los tres canales.


     2       Observar                  Revisar código, configuración de Meta y ejemplos de webhooks.


     3       Definir                   Cerrar una interfaz por mecanismo y un contrato común.


     4       Probar                    Preparar ejemplos válidos, incompletos, duplicados y desconocidos.


     5       Diseñar flujos            Relacionar cada entrada con los recorridos conversacionales posibles.




  Decisión de arquitectura
  Ningún flujo conversacional debería depender directamente del formato del webhook de Meta. Cada adaptador
  transforma el evento recibido en una interfaz documentada y versionada.




FLACSO Uruguay · Rediseño del bot de Meta · Documento de trabajo                                                         Versión 1.1 · Página 6