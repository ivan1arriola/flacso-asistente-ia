# UI privada de configuración Implementation Plan

> **REEMPLAZADO — no implementar.** Se descartó la pantalla web a favor de un comando por SSH: ver [diseño de `asistente-config`](../specs/2026-11-01-cli-configuracion-design.md). Se conserva como registro de lo evaluado.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a small private UI that reports safe runtime status and stages allowlisted Gemini settings for deliberate application over SSH.

**Architecture:** Add a separate FastAPI admin process under `interfaces/admin/`, bound only to host loopback and reached through an SSH tunnel. The process can write only a restricted pending-config volume and cannot read the production `.env` or access Docker. A deliberate operator command validates and applies the pending values, backs up the environment, recreates only the API, checks health, and rolls back on failure.

**Tech Stack:** Existing Python 3.13 image, FastAPI/Uvicorn, Pydantic Settings, HTTPX, semantic HTML/CSS/JavaScript with no frontend build system, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-11-01-ui-configuracion-design.md`

## Global Constraints

- `domain/` and `application/` remain unaware of the admin UI, channels, and server.
- The admin service is separate from the chat API, binds to `127.0.0.1:8016`, and is reached using an SSH tunnel.
- The admin service never mounts or reads the active `.env`, never receives the Docker socket, and has no host `sudo` capability.
- The pending file contains only an allowlist of Gemini settings, is written atomically with mode `0600` to a persistent named volume, and never appears in responses, previews, errors, or logs.
- Meta, real sends, the WordPress inquiry token, database credentials, Compose variables, and unapproved retention/limit policies remain outside the UI.
- Manual apply backs up the active `.env`, validates the candidate with the project's `Settings`, recreates only the API, checks health, and restores the backup if the API fails.
- Preserve all pre-existing uncommitted work; do not stage or commit unrelated files.
- Do not add or run automated tests in this implementation. Use code inspection and the non-mutating checks specified in the implementation handoff only if separately authorized.

## Review Focus

- Empty API-key field must mean “leave unchanged”; a blank field must never erase a configured key.
- Invalid values or values containing line breaks must be rejected before the pending file changes.
- No secret may appear in HTML, JSON responses, exception messages, access logs, or audit output.
- A health/status failure must produce a safe unavailable state without a stack trace or credential details.
- “API saludable” and “Gemini key configured” must not be presented as proof that Google accepted the key; the UI does not make a paid/provider request.
- A failed API recreation must restore the prior `.env` and leave PostgreSQL and other services untouched.

---

## File map

- `src/asistente/interfaces/admin/configuracion.py`: allowlisted payload, validation, and atomic pending-file writer.
- `src/asistente/interfaces/admin/http.py`: private ASGI application, authentication, status proxy, and staging route.
- `src/asistente/interfaces/admin/static/index.html`: responsive single-page operator UI, with no remote assets.
- `src/asistente/interfaces/meta/http.py`: internal, secret-free runtime status route for the admin process.
- `deploy/compose.production.yml`: isolated admin service and its restricted staging volume; no public port and no Docker socket.
- `deploy/apache-ia.conf`: exclude the internal status path from the public reverse proxy.
- `deploy/aplicar-configuracion.py`: explicit host-side operation to validate, back up, apply, recreate the API, verify health, and roll back.
- `pyproject.toml`, `Dockerfile`: admin entry point and package the static UI if required by the chosen implementation.
- `deploy/README.md`, `docs/operacion.md`: SSH tunnel, authentication, staging, apply, rollback, and limitations.

## Parallel work boundaries

Tasks 1 and 2 can run concurrently after agreeing to the exact public interface below. Task 3 depends on the entry point and paths from those tasks and follows their merge/review.

### Contract shared by Tasks 1 and 2

- `CambioGemini` is a Pydantic request model with optional `gemini_api_key`, `gemini_model`, `gemini_fallback_model`, and `gemini_thinking_level`. `None` means unchanged; empty fallback model clears the fallback; an empty API key means unchanged and cannot clear the key.
- `guardar_pendiente(cambios: CambioGemini, directorio: Path) -> tuple[str, ...]` returns only changed environment variable names and atomically writes the allowlisted fragment to `/staging/config.pending`.
- The internal API status route is `GET /admin/status`. It returns only health flags, active model names/level, whether Gemini is configured, test/real-registration mode, and effective Meta flags; it returns no credential values, account IDs, conversation data, or message content. Apache excludes this path from the public proxy, while the admin container calls it over the private Compose network.
- Admin routes are `GET /`, `GET /api/status`, and `POST /api/configuracion-pendiente`. Admin credentials use HTTP Basic with a single `ADMIN_ACCESS_TOKEN`; write requests require a same-origin check and a CSRF header.

### Task 1: Safe Gemini staging

**Files:**
- Create: `src/asistente/interfaces/admin/__init__.py`
- Create: `src/asistente/interfaces/admin/configuracion.py`
- Create: `deploy/aplicar-configuracion.py`

**Interfaces:**
- Produces `CambioGemini` and `guardar_pendiente(...)` exactly as defined in the shared contract.
- The apply command copies the staged fragment from the named volume using `docker compose cp`, then receives fixed deployment paths from CLI arguments, never from a browser request.

- [ ] Define the closed Gemini-only Pydantic model and reject control characters in provided values; blank API key means unchanged.
- [ ] Implement `guardar_pendiente(...)` using a fixed filename, restrictive directory/file permissions, same-directory temporary file, atomic replace, and a redacted tuple of changed variable names.
- [ ] Implement host-side copy from the admin service, then merge only allowlisted keys, preserving all unrelated `.env` lines and removing duplicate occurrences only for the keys being changed.
- [ ] Validate the merged candidate with the same `Settings` model before replacing `.env`; create a timestamped backup and atomically replace the active file while preserving mode/owner.
- [ ] Recreate only the API with the existing production Compose file, poll `/health`, and on failure restore the backup and recreate the API again. Never call `down`, remove volumes, print secrets, or operate on the DB service.
- [ ] Inspect the resulting source for path traversal, newline injection, duplicate-key ambiguity, and secret-bearing exceptions; do not run automated tests.

### Task 2: Private admin UI and safe status

**Files:**
- Create: `src/asistente/interfaces/admin/http.py`
- Create: `src/asistente/interfaces/admin/static/index.html`
- Modify: `src/asistente/interfaces/meta/http.py`
- Modify: `deploy/apache-ia.conf`

**Interfaces:**
- Consumes `CambioGemini` and `guardar_pendiente(...)` from Task 1.
- Exposes only the routes defined in the shared contract. Disable OpenAPI and docs for this app.

- [ ] Add `GET /admin/status` to the chat API; return the shared contract's safe fields only, and verify DB connectivity with a bounded `SELECT 1` when `DATABASE_URL` is configured.
- [ ] Add the Apache exclusion for `/admin/status` before the catch-all proxy, so only the private Docker network can call this status route.
- [ ] Implement HTTP Basic authentication with constant-time token comparison; reject non-local `Host` values and cross-origin writes; add no-store, restrictive CSP, and no CORS.
- [ ] Implement `GET /api/status` by calling the internal API health and status routes with a short timeout; translate failures to a generic unavailable result.
- [ ] Implement `POST /api/configuracion-pendiente` with strict request limits, validation, CSRF/origin checks, and a response containing only changed key names.
- [ ] Build a Spanish, responsive single-page view with health, effective mode, Gemini settings, write-only secret field, explicit preview, and “Guardar pendiente”; label Meta/real-registration controls as blocked and non-editable, and clarify that key presence is not a provider test.
- [ ] Inspect the HTML and handlers to ensure no remote JavaScript/CSS, no secret prefill, and no secret-bearing logging; do not run automated tests.

### Task 3: Compose packaging, operation docs, and integration review

**Files:**
- Modify: `deploy/compose.production.yml`
- Modify: `Dockerfile`
- Modify: `pyproject.toml`
- Modify: `deploy/README.md`
- Modify: `docs/operacion.md`
- Modify: `docs/README.md`

**Interfaces:**
- Consumes `asistente-admin` entry point and `/staging` directory from Tasks 1 and 2.
- The admin service receives only `ADMIN_ACCESS_TOKEN`, internal status URL, and staging path; it does not receive `.env`, `DATABASE_URL`, Gemini/Meta credentials, or Docker access.

- [ ] Add an `asistente-admin` entry point and package the UI asset in the image.
- [ ] Add an optional `admin` Compose service with a host bind of `127.0.0.1:8016:8000`, read-only root filesystem, resource limits, one worker, no access log, and only the persistent `admin_pending` named volume mounted at `/staging`.
- [ ] Generate and document `ADMIN_ACCESS_TOKEN` separately from provider credentials; never print it.
- [ ] Document the Windows SSH tunnel command for `servidor-flacso`, browser address `http://localhost:8016`, and the Basic Auth credential setup.
- [ ] Document staging, the explicit SSH apply command, backup location, health check, rollback, and the fact that the feature is not installed or enabled on the live server by this code change.
- [ ] Perform a read-only review of the integrated diff and inspect Compose/Apache ordering; do not run builds, tests, deployments, or mutate the live server.

## Manual acceptance checklist (not executed by this plan)

- Admin port is bound to loopback only; Apache continues to expose the chat API but not the UI or internal status route.
- UI reports actual API status and safe configuration values; the Gemini key is represented only as configured/not configured.
- Saving valid Gemini settings changes only `config.pending`; blank API key leaves the pending secret unchanged.
- Invalid enum, overlong body, wrong Origin/Host, and newline-bearing value fail without changing the pending file.
- Apply preserves all unrelated `.env` settings, creates a backup, and never recreates PostgreSQL or touches other projects.
- If API health does not return, the prior `.env` is restored and the API is recreated with its old configuration.
