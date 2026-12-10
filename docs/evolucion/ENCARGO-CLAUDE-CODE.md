# Encargo maestro para Claude Code

Asume el rol de arquitecto, investigador, analista y desarrollador principal de flacso-asistente-ia. Ejecuta el trabajo, no te limites a proponer tareas. Objetivo intensivo de 24–48 horas, no garantizado. Prioriza reutilización y calidad sobre reescritura.

## Auditoría y diseño
Lee AGENTS.md, CLAUDE.md si existe, README, documentación, código completo, pruebas, configuración y CI. Respeta cambios pendientes. Inventaría componentes y clasifica conservar/refactorizar/reemplazar/eliminar/consolidar/incorporar. Mide LOC, complejidad, acoplamiento, duplicación, cobertura, concurrencia, seguridad, privacidad y recuperación. Contrasta documentación histórica con código; no conviertas comportamiento existente en requisito aprobado.

## Benchmarking
Investiga software libre de independientes, preferentemente Python/FastAPI/PostgreSQL y APIs oficiales. Verifica existencia, licencia, commit, mantenimiento, código, pruebas, issues, PR, dependencias, riesgos y coste. Clasifica dependencia, adaptación con licencia, patrón, referencia o descarte. Prioriza:
- https://github.com/david-lev/pywa
- https://github.com/fgmacedo/python-statemachine
- https://github.com/Hiberius/commenthide-facebook-comment-moderation
- https://github.com/Hiberius/ad-comment-moderation
- https://github.com/KhatkevichKirill/comment-moderation-architecture-meta
- https://github.com/diwennee/openreply
- https://github.com/wantedvikas/instadm
- https://github.com/AmitDas4321/EngagePilot
- https://github.com/trdteddarwin-eng/ig-comment-dm
- https://github.com/aashir-athar/mind-dm-bot
- https://github.com/araneeskhan/instagram-auto-dm
- https://github.com/Boudofski/instagramautomation
- https://github.com/matthewcycmb/openreply2
- https://github.com/aceyeom/Meta-Webhook-Automation
- https://github.com/t0mer/ma-nish
- https://github.com/akashrane/pywa-webhook
- https://github.com/abdelhak-zaaim/whatsbyapi
- https://github.com/pytransitions/transitions
- https://github.com/abhinavxd/libredesk
- https://github.com/chatwoot/chatwoot
- https://github.com/zammad/zammad
- https://github.com/freescout-help-desk/freescout
- https://github.com/facebook/facebook-python-business-sdk
- https://github.com/fbsamples/whatsapp-api-examples

Amplía a Gemini, multimedia, Marketing API, WordPress, Mautic, simuladores, contratos y atención humana. No copies código sin licencia compatible. Mantén Python, FastAPI, Pydantic, HTTPX, AsyncIO, PostgreSQL, SQLAlchemy, Gemini, pytest, inbox/outbox y arquitectura hexagonal; evalúa PyWa y máquinas de estados sin aprobarlas automáticamente. No agregues Redis, Celery, microservicios o Kubernetes sin necesidad demostrada.

## Alcance
Facebook, Instagram y WhatsApp: mensajes privados, comentarios orgánicos y publicitarios, Reels, respuestas a historias, referencias, contenido compartido, reposts, multimedia, botones, respuestas rápidas y continuidad. Reacciones solo si accesibles y útiles. Lead Ads opcional. Matriz por canal: deseado, soportado, permisos reales, alternativa, no soportado. Verifica documentación oficial vigente, ventanas, permisos y limitaciones; no realices acciones reales sin autorización.

Resuelve consultas ambiguas (info, precio, inscripción) mediante vínculos explícitos, referencias, contenido original, texto, multimedia, catálogo, conversación, aclaración y revisión humana. Registra evidencia. Investiga ad_id, creative_id, object_story_id, effective_object_story_id, effective_instagram_media_id, object_story_spec y asset_feed_spec. Las campañas buscan conversiones web, no necesariamente mensajes. No inventes contexto.

Moderación obligatoria e independiente: spam, fraude, insultos, acoso, discriminación, datos personales públicos, críticas legítimas, reclamos, irrelevancia y consultas. Distingue no intervenir, respuesta pública/privada, ocultar, eliminar autorizado y revisión humana. Simulación, auditoría, reversión, prioridades y excepciones. No censures críticas legítimas; políticas concretas requieren aprobación.

## Integraciones
Solo WordPress (ivan1arriola/flacso-wp-plugin), Mautic y Preinscripciones (ivan1arriola/preinscripcionesFLACSOUY). Otros repositorios solo lectura. WordPress es fuente académica: posgrados, seminarios, cohortes, ediciones, convocatorias, docentes, modalidades, requisitos, fechas, precios, consultas, FAQ, convenios y enlaces. Respeta contratos y reglas. Mautic: contactos, consultas, correos, consentimiento, etiquetas, atribución y separación transaccional/marketing; evalúa si integración indirecta por WordPress basta. Preinscripciones: catálogo, disponibilidad, enlaces y contratos; no presupongas acceso a datos personales ni captura de solicitudes completas. No modifiques sistemas externos sin autorización.

## Arquitectura e IA
Monolito modular hexagonal. Evalúa interacciones, contexto, moderación, conversaciones, conocimiento, integraciones, atención humana y operación. Modela invariantes y límites; no crees clases por estética. IA interpreta, clasifica, extrae y resume con salidas estructuradas; código valida, autoriza, ejecuta y construye respuestas según AGENTS.md. Controla prompt injection, alucinaciones, privacidad, costes, latencia, fallos y trazabilidad. Atención humana: derivación, pausa/reanudación, historial, revisión, pendientes, concurrencia y auditoría; reutiliza panel.

## Documentación
Español, Markdown, índice y referencias cruzadas. Mermaid, PlantUML, BPMN 2.0 y C4 según necesidad, ADR para decisiones. Diagramas incrementales con eventos, decisiones, tareas, actores, sistemas, datos, errores y estados terminales. Contexto general, mapa funcional, árboles de entradas/contexto/moderación/conversación, estados, secuencias, integraciones, dominio, componentes y recuperación. Contratos por entrada y caso: ID, actor, disparador, precondiciones, parámetros, datos, flujos, errores, postcondiciones, acciones, reglas, aceptación y pruebas. Trazabilidad requisito–caso–decisión–componente–prueba. Conserva historia. Centraliza en el bot.

## Ejecución
A: paraleliza auditoría, benchmarking, Meta, integraciones y requisitos.
B: consolida especificación, casos, árboles, contratos, arquitectura, dominio, migración, ADR y plan acelerado. Presenta juntas las decisiones funcionales pendientes. No programes cambios funcionales antes de aprobación del diseño.
C: aprobado el diseño, implementa incrementalmente contexto, moderación, conversación, integraciones, WhatsApp y atención humana.
D: valida regresiones, seguridad, documentación, migración y rollback. Despliegue solo autorizado.

Mantén cobertura y CI existentes, pruebas unitarias, integración, contratos, fixtures, simulación, duplicados, desorden, concurrencia, reintentos, fallos parciales, expiración, privacidad y recuperación. No pruebes con producción. No debilites controles. Ramas y commits acotados, sin force push, secretos, merge a main ni despliegue sin autorización. Agentes paralelos sin editar mismos archivos. Autonomía en decisiones técnicas reversibles; consulta decisiones institucionales, funcionales, económicas, seguridad y privacidad. Ante bloqueo continúa tareas independientes.

Mantén seguimiento persistente: objetivo, estado, tareas, decisiones, hallazgos, bloqueos, riesgos, commits, pruebas y próxima acción. Primera entrega: inventario completo, benchmarking, requisitos, matriz Meta, tres integraciones, arquitectura, decisiones pendientes y plan acelerado. Comienza inmediatamente y continúa hasta el punto de aprobación del diseño.
