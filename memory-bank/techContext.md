# Tech Context

## Stack Tecnológico

### Frontend (UI)

| Tecnología | Versión | Uso |
|---|---|---|
| **Next.js** | 16.4.6 | Framework principal con App Router |
| **React** | 19.2.8 | Librería de UI |
| **TypeScript** | ^5 | Tipado estático |
| **Tailwind CSS** | ^4 | Estilos utilitarios |
| **PostCSS** | (vía @tailwindcss/postcss) | Procesamiento CSS |
| **ESLint** | ^9 | Linter con `eslint-config-next` (core-web-vitals + TypeScript) |

**Proyectos UI actuales:**

- `uis/website` (puerto 3000) — Landing y registro de Brasa Points para clientes.
- `uis/backoffice` (puerto 3001) — Herramientas internas: Talent Pipeline Tracker (`/talento`), pruebas de funciones (`/funciones`), análisis de incidencias (`/incidencias`), gestor de incidencias (`/gestor-incidencias`), directorio de proveedores (`/proveedores`) e inventario (`/inventario/...`, Hito 5). Todas salvo el tracker y `/funciones` llaman a la API de Brasaland a través del BFF; el inventario, con su módulo de integración `lib/inventory.ts`.

### Backend / Servicios

- **`services/brasaland-api/`** — API central en **FastAPI** (Python ≥ 3.11, Pydantic 2), con la estructura por dominios de la propuesta de arquitectura. Dependencias en `pyproject.toml` (`fastapi`, `uvicorn[standard]`, `python-multipart`, `tinydb`, `pydantic[email]`, `python-jose[cryptography]`, `libpass[bcrypt]`, `sqlmodel` y `psycopg2-binary`; de desarrollo, `pytest` y `httpx`), gestionadas con **uv** (`uv.lock` versionado) y entorno virtual propio en `.venv/`, ignorado en Git. Comandos: `uv sync --extra dev`, `uv run --env-file .env uvicorn app.main:app --port 8000`, `uv run pytest`, `uv run seed` y `uv run create-admin` (scripts de `[project.scripts]`).
- **Configuración (`app/core/config.py`):** `SECRET_KEY` (mínimo 32 caracteres) y `ACCESS_TOKEN_EXPIRE_MINUTES` son obligatorias y sin valor por defecto; la API no arranca sin ellas. En local van en `services/brasaland-api/.env` (ignorado; plantilla `.env.example`). Opcional: `AUTH_DB_PATH`. `API_PREFIX = "/api/v1"` vive aquí. `DATABASE_URL` (Supabase, también obligatoria) la lee `app/core/database.py`.
- **Autenticación (ticket AUTH-01, rama `feature/auth-api`, completada y verificada).**
  - **Modelo:** JWT stateless, sin sesiones ni cookies. `app/core/security.py` hashea con bcrypt (libpass, `from passlib.hash import bcrypt`) y firma con HS256 (python-jose) tokens con solo `sub` (UUID del usuario), `iat` y `exp`.
  - **Dominios:** `users` (solo credenciales: `id` UUID4, `email` único en minúsculas, `hashed_password`, `is_active`, `role` ∈ `admin`/`manager`/`user`, `location_id`, `pending_approval` (PR 7b), `extra_countries` (PR 10), `created_at`; capa `service.py`; correos del registro con aprobación en `emails.py`), `profiles` (`id`, `user_id`, `name`, `phone`, `address`, uno a uno) y `auth` (`POST /auth/login` con JSON o formulario, `GET /auth/me`, `get_current_user`, `require_admin`).
  - **Rutas:** `/api/v1/auth`, `/api/v1/users` (registro público, con la cuenta inactiva y `pending_approval` hasta que un admin la active con `PUT`; rechazarla es `DELETE`; el resto, la propia cuenta o admin; `GET /users` (con el `name` del perfil), `role`, `is_active` y `location_id` solo admin; un admin no puede desactivarse, quitarse el rol ni borrarse) y `/api/v1/profiles` (`/me`, y `/{user_id}`: leer el dueño o un admin, modificar solo el dueño; 403 en otro caso).
  - **Almacenamiento:** TinyDB en `storage/auth-db.json`, una instancia con un `RLock` compartido por los repositorios de usuarios y perfiles. Por directiva del briefing, usuarios y perfiles se quedan en TinyDB aunque llegue PostgreSQL; otros módulos guardan el `id` como `user_uuid`.
  - **Protección:** `main.py` registra `incidents` y `suppliers` con `dependencies=[Depends(get_current_user)]`. Solo son públicas `POST /auth/login`, `POST /users` y `GET /health`; `tests/integration/test_protected_routes.py` lo comprueba sobre el esquema OpenAPI.
  - **Permisos por rol (PR 7b, D6):** `require_admin` (telemetría, `/users`, disparo del pipeline) y `require_manager_or_admin` (reporte semanal, alertas de precio, escrituras de proveedores y `GET /purchases`, cuya guarda va en `main.py` por la regla de fronteras); el login y `get_current_user` responden 403 `pending_approval` a una cuenta pendiente.
  - **Permisos por país (PR 10):** el país de una cuenta es el de su local (obligatorio salvo para admins). `get_visible_countries` (admin, los dos; gerente, el suyo más `extra_countries`; usuario, el suyo) filtra inventario, locales, proveedores, compras (por `request.state`, regla de fronteras) y el reporte semanal; `get_visible_branches`, el gestor de incidencias (`central` solo admin). Otro país: 403 `country_not_allowed`. Utilidades en `app/core/countries.py`.
- **Contraseñas y correo (ticket AUTH-03, rama `feature/password-reset`):**
  - **Endpoints:** `POST /auth/forgot-password`, `/auth/reset-password/validate`, `/auth/reset-password` y `/auth/change-password`.
  - **Token del enlace:** JWT `purpose: "password_reset"` con `jti`, más la tabla `password_resets` en `auth-db.json` (un solo uso; anula los pendientes). `decode_access_token_claims` rechaza JWT con `purpose`. `User.password_changed_at` revoca los tokens con `iat` anterior (401 `session_revoked`); se guarda al restablecer, al cambiar y al editar `password` por `PUT /users/{id}` (bug H-1 de AUTH-088).
  - **Correo:** `app/core/email.py` (`EmailSender`; `ResendEmailSender` con el SDK `resend`; `DisabledEmailSender` sin `RESEND_API_KEY`; `send_safely` en `BackgroundTasks`). Variables opcionales: `RESEND_API_KEY`, `EMAIL_FROM` (por defecto `onboarding@resend.dev`, que sin dominio solo entrega al email de la cuenta de Resend), `FRONTEND_URL` y `PASSWORD_RESET_EXPIRE_MINUTES` (15–60, por defecto 30).
  - **Pruebas:** usan un emisor falso autouse (`conftest.py`).
  - **TinyDB:** `app/core/storage.py` (`insert_with_file_id`) calcula el `doc_id` desde el archivo en `users`, `profiles` y `password_resets`, para no chocar con escrituras de otro proceso. Es el único uso de TinyDB que queda (PR 6).
- **Dominio `inventory` (Hito 5, ticket BRD-0512, rama `feature/inventory-orm`).**
  - **Dos conexiones:** TinyDB para usuarios y autenticación (sin cambios) y Supabase (PostgreSQL) con **SQLModel** para el inventario y, desde el PR 6, para proveedores e incidencias. `app/core/database.py`: `get_engine()` (lee `DATABASE_URL`, la convierte a `postgresql+psycopg2://` porque SQLAlchemy 2.1 elige psycopg 3 por defecto; la API no arranca sin ella), `init_db()` (`create_all`, llamado en el `lifespan`) y `get_db()` (una `Session` por petición con `Depends`).
  - **Modelos (`models.py`, `table=True`):** `Ingredient` (`ingredients`: `id`, `name`, `sku` único, `unit`, `category`, `country`; sin columna de stock), `IngredientEntry` (`ingredient_entries`) e `IngredientExit` (`ingredient_exits`), con FK `ingredient_id → ingredients.id`, `user_uuid` sin FK y `created_at` `timestamptz` en UTC.
  - **Schemas (`schemas.py`):** separados de los modelos; enums con los valores del briefing, `extra="forbid"` (no admiten `user_uuid`, `created_at` ni `current_stock`), `quantity` > 0, `location_id` 1–14. `current_stock` solo en `IngredientRead`.
  - **Rutas:** `APIRouter(prefix="/inventory")` bajo `/api/v1`, todas protegidas: `GET/POST /products` (`?country=CO|US`, `?location_id=1–14`), `GET /products/{id}` (`?location_id`), `POST /orders/inbound`, `POST /orders/outbound`, `GET /orders` (`{"inbound", "outbound"}`), `GET /price-alerts` (PR 4) y `PUT`/`DELETE /products/{id}/minimums/{location_id}` (PR 5). Sin rutas de edición ni borrado de ingredientes, órdenes ni stock.
  - **Reglas (`service.py`):** `current_stock` = suma de entradas − suma de salidas de todos los locales, calculado en SQL; `stock_by_location` lo reparte por local con su mínimo (PR 5, una consulta `UNION ALL` agrupada; el listado son 3 consultas, 4 con local; `GET /orders`, 2; sin N+1 y sin SQLAlchemy directo). Las salidas bloquean el ingrediente (`with_for_update`) y responden 400 `insufficient_stock` antes de escribir si no alcanza **el stock de su local**; el 201 trae el stock del local antes y después y su mínimo. `user_uuid` = `id` del usuario de `get_current_user`.
  - **Mínimos por local (PR 5, `thresholds.py`):** el de la unidad (40 kg, 25 litros, 100 unidades) salvo excepción en `stock_thresholds` (migración 008, registro propio como `locations`; sin la tabla, 503 `stock_thresholds_unavailable`).
  - **Local de la cuenta (PR 5, `permissions.py`):** `location_id` en el usuario de TinyDB (junto al rol; lo asigna un admin con `PUT /users/{id}` o `uv run set-location`). Gerentes y usuarios solo registran órdenes de su local (403 `location_not_allowed`; sin local, `location_not_assigned`); los mínimos los cambia el admin o el gerente de ese local. `GET /auth/me` lo devuelve.
  - **Semilla:** `uv run --env-file .env seed-inventory` (6 ingredientes, 4 entradas y 3 salidas; stock 52/32/20/0), idempotente, con el UUID del administrador activo más antiguo.
  - **Pruebas:** SQLite temporal (fixture autouse `inventory_engine`, FK activadas); `tests/inventory/` y `tests/integration/test_inventory_router.py`.
  - **Caché de lecturas (tarea de caching):** `GET /products` (60 s, una clave por país y local) y `GET /orders` (5 min, una clave por filtros y página con su total; tope de 256 entradas con `max_entries`) se sirven desde `inventory/cache.py` sobre `core/cache.py` (`TTLCache` en memoria del proceso, segura entre hilos, TTL obligatorio, contador de generación y tope de entradas opcional). Se guarda el JSON ya serializado, con la cabecera `X-Cache: HIT|MISS`. `service.py` llama a `invalidate_inventory()` tras el `commit` de cada escritura. Es válida con un solo proceso de uvicorn; con varios workers haría falta Redis. Las pruebas vacían la caché en `inventory_engine`. Informe en `docs/CACHING_REPORT.md`.
  - **Paginación de listados (PR 3, 2026-12-02):** `GET /incidents` y `GET /inventory/orders` aceptan `limit` (1–200) y `offset` opcionales; sin `limit` devuelven todo (el briefing del Hito 5 pide "todas"). El total filtrado va siempre en la cabecera `X-Total-Count`, declarada en el OpenAPI. `GET /inventory/orders` filtra además por `type`, `q` (nombre o SKU, sin mayúsculas ni tildes: `fold_text` en Python y `replace()` anidados en SQL, sin `unaccent`) e `ingredient_id`, y pagina entradas y salidas juntas con un `UNION ALL` (dos consultas: página y total). Fuera de rango: 400 en el gestor de incidencias y 422 en el inventario. El backoffice lee el total con `apiJsonWithTotal` (`lib/api-client.ts`).
- **Dominio `suppliers` (directorio de proveedores, milestone 09).**
  - **Rutas:** `POST/GET /api/v1/suppliers` (filtros `country` y `category`), `GET/DELETE /suppliers/{id}`, `PATCH /suppliers/{id}/rate`, `PATCH /suppliers/{id}/status` y `GET /suppliers/{id}/rate-history` (PR 6; con `recorded_by_name`, el nombre del perfil de quien la registró).
  - **Modelos (`models.py`):** Pydantic con enums que tienen los valores exactos del briefing. La moneda debe corresponder al país, `extra="forbid"`, y la tarifa es estricta y mayor que 0.
  - **Almacenamiento (PR 6, 2026-12-03):** Supabase, tablas `suppliers` y `supplier_rate_history` de la migración 009 (con RLS; un registro SQLModel propio, fuera de `init_db`). `repository.py` abre una sesión por operación; un fallo de la base es `SuppliersUnavailable` → 503 `suppliers_unavailable`. Unicidad del nombre con un índice único sobre `lower(name)`. `service.py` es lo que pueden pedir otros dominios (ID por nombre, nombres por ID). Los datos de TinyDB se copiaron con `uv run copy-tinydb` conservando los IDs; el JSON está en `storage/backups/`.
  - **Concurrencia:** `PATCH` bloquea la fila (`FOR UPDATE`); cada alta y cada cambio de tarifa escriben el historial en la misma transacción.
  - **`updated_at`:** se fija al crear y en `PATCH /rate`.
  - **Seeder:** `seed.py` tiene los 15 proveedores del briefing. `uv run --env-file .env seed` inserta por nombre, y el `lifespan` de `main.py` siembra solo si la tabla está vacía (sin la 009, arranca igual y lo avisa).
  - **Pruebas:** un SQLite temporal con las tablas de la 009 (fixtures `inventory_engine` y `supplier_repository` de `tests/conftest.py`).
- **Dominio `procurement` (PR 6).** `GET /api/v1/purchases`: compras consolidadas por proveedor y moneda en un período (por defecto 30 días, máximo 366), sin conversión de moneda. Sin tablas: pide a `inventory.service.spend_by_supplier` las entradas agrupadas y a `suppliers.service` los nombres. Dependencias `procurement → inventory → suppliers`, sin ciclos (`tests/core/test_domain_boundaries.py`). Cada entrada del inventario guarda `supplier_id` (FK de la 009, `ON DELETE SET NULL`), resuelto por nombre; `inventory/links.py` rellena las anteriores.
- **Dominio `incidents`.** `POST /api/v1/incidents/analyze` (multipart, campo `file`) y `GET /api/v1/incidents/results/export` (`text/csv`, adjunto `results.csv`), más `GET /health`. Las reglas del CSV están en `packages/shared` (paquete Python `brasaland_shared`, solo librería estándar), que la API instala como dependencia local con uv y que importan `scripts/incident-report/analyze.py` y `scripts/seed_incidents.py`; `service.py` solo las reexporta. **Gestor de incidencias** (rama `feature/incident-manager`): `POST`/`GET /api/v1/incidents`, `GET /summary`, `GET /{id}` y `PATCH /{id}/status`, con validación 400 y tablas `incidents` e `incident_seed_log` en `brasaland-db.json`; el histórico se carga con `scripts/seed_incidents.py`. El último análisis se guarda en memoria (`repository.py`).
- **Timing:** `app/core/timing.py` registra una línea por petición en el logger `api.timing` (`GET /ruta → 200 | 12.3ms | <request-id>`), también los 500 no controlados. Lee `X-Request-Id` si es un UUID (si no, lo crea) y lo devuelve en la respuesta: es el `requestId` de la telemetría.
- **Telemetría (ramas `feature/telemetry-capture` y `feature/telemetry-storage`):** dominio `telemetry` con el receptor `POST /telemetry/events`, fuera de `/api/v1` y público. Lee el lote de forma laxa (hasta 100 eventos), valida cada evento por separado con `TelemetryEvent.model_validate` (los 10 campos del envelope, `extra="forbid"`) y con el catálogo generado desde `event-schemas.json` (`catalog.py`, `uv run telemetry-catalog`: tipo, obligatorias, allowlist y las reglas de cada propiedad, como tipo, `enum`, mínimos, patrón y longitud), guarda los válidos en la tabla `telemetry_events` de Supabase con un solo `INSERT … ON CONFLICT (id) DO NOTHING` y responde `{"received", "stored", "rejected"}`; 503 si la base no puede guardar, 413 por encima de 256 KB. Acepta `application/json` y `text/plain` (`sendBeacon`). La tabla (ocho columnas, tres índices, trigger que rechaza `UPDATE`/`DELETE`/`TRUNCATE` y RLS) la crea solo `migrations/002_telemetry_events.sql`: el modelo tiene un registro propio fuera de `init_db`. Es el único dominio que importa SQLAlchemy directamente (`insert` de cada dialecto, `JSONB`). Las cuatro tablas de la API en Supabase tienen RLS sin políticas y sin permisos para `anon` ni `authenticated` (migraciones 002 y 003; guarda en `tests/core/test_migrations.py`): la API REST de Supabase no las expone. CORS solo en `/telemetry` y solo para el origen de `FRONTEND_URL` (`app/core/cors.py`). `TELEMETRY_ENDPOINT` es opcional en la configuración (hoy solo se valida y se registra).
- **Cola de tareas asíncronas (#DEV-55, rama `feature/async-tasks`):** **Celery 5.7** con **Redis 8.10** como broker y backend de resultados (`REDIS_URL`), en el paquete uv `services/tasks/` (`brasaland_tasks`; `celery[redis]`, `flower`, `brasaland-telemetry`, SQLAlchemy y psycopg2). La API es solo productora: `POST /telemetry/report` (solo admin) valida y resuelve el período y encola por nombre la tarea `telemetry.report` (`send_task`, nombres en `brasaland_tasks/names.py`, que se importa sin `REDIS_URL`) con kwargs de referencia (`start`, `end`, `requested_by`), y responde `202 {"task_id"}`; `GET /tasks/{task_id}` (dominio `app/domains/tasks`, `TaskQueue`) proyecta el estado de Celery a `pending`/`started`/`success`/`failure` y solo responde al dueño o a un admin (registro en Redis, 24 h). El registro de deduplicación (`SET NX`) reutiliza la tarea viva o un `success` de menos de 60 s y sustituye a la antigua caché en memoria del informe. Sin `REDIS_URL` la API arranca y esas rutas dan 503 `task_queue_unavailable`; con ella, el `lifespan` abre las conexiones (`warm_up`). En el worker: ACK tras éxito, prefetch 1, límites de 60/90 s, `visibility_timeout` de 300 s, solo JSON; reintentos solo de errores transitorios (`max_retries=3`, 10/20/40 s); el fallo final, también el permanente, pasa por la cola `dead_letter` a `ops.task_dead_letters` (migración 007, rol `task_worker`, `TASKS_DATABASE_URL`, idempotente por `task_id`); log por tarea con las señales de Celery; `TASKS_FAULT_INJECTION` para la demo. Las pruebas de la API usan Redis y Celery falsos (`tests/tasks/fakes.py`, fixture autouse `task_queue`).
- **Inventario y telemetría:** `IngredientEntry.unit_cost` (obligatorio en las órdenes nuevas) e `IngredientExit.waste_reason` (`expired`, `kitchen_error`, `theft_suspected`; obligatorio en las mermas). En una base existente se añaden con `migrations/001_inventory_unit_cost_waste_reason.sql` (Supabase ya migrado). `IncidentListItem` vuelve a traer `updated_at`.
- **Errores:** formato único `{"error": {"code", "message"}}` (`app/core/errors.py`), con mensajes en español y cabeceras opcionales (los 401 llevan `WWW-Authenticate: Bearer`). Autenticación: 401 `not_authenticated` / `invalid_token` / `token_expired` / `invalid_credentials`, 403 `inactive_user` / `forbidden`, 404 `user_not_found` / `profile_not_found`, 409 `duplicate_email`, 415 `unsupported_media_type`. Resto: 400 `missing_file` / `empty_file`, 413 `file_too_large` (5 MB), 415 `unsupported_file_type` (por extensión), 422 `invalid_encoding` / `missing_columns` / `malformed_csv` / `no_records` / `invalid_request`, 404 `no_analysis` / `not_found` / `supplier_not_found`, 409 `duplicate_supplier`. Los 422 de validación (`invalid_request`) incluyen `details: [{field, message}]` con mensajes en español (`describe_validation_errors`).
- **Desviación de la consigna, a justificar en la entrega:** se usan `services/brasaland-api/` y `/api/v1` (propuesta) en vez de `/services/api` y `/api/incidents/...`. Esta y las demás divergencias con briefings y consignas se registran en `docs/BRIEFING_DIVERGENCES.md`.
- El tracker consume actualmente una API REST de playground mediante `NEXT_PUBLIC_API_BASE_URL` con endpoints:
  - `GET /records` — listar candidatos (filtrable por status, stage, search)
  - `GET /records/{id}` — detalle de candidato
  - `POST /records` — crear candidato
  - `PUT /records/{id}` — actualizar candidato
  - `PATCH /records/{id}` — actualización parcial (status/stage)
  - `GET /records/{id}/notes` — listar notas
  - `POST /records/{id}/notes` — crear nota
  - `DELETE /records/{id}/notes/{noteId}` — eliminar nota
- **BFF del backoffice implementado:** `uis/backoffice/app/api/[...path]/route.ts` reenvía `GET`, `POST`, `PUT`, `PATCH` y `DELETE` de `/api/<ruta>` a la variable de servidor `API_BASE_URL` (`http://localhost:8000/api/v1`) sin lógica. Copia `Content-Type`, `Accept` y `Authorization`. Responde 500 `api_not_configured` si falta la variable y 502 `api_unavailable` si la API no responde. El tracker no lo usa: llama a la API de playground y no recibe el token.
- **Telemetría en el backoffice (rama `feature/telemetry-capture`):** `lib/telemetry/` exporta solo `track(eventType, properties)`.
  - Comprueba cada evento contra `catalog.ts`, generado desde `docs/telemetry/event-schemas.json` (`npm run telemetry:catalog`), y le pone el envelope: `sessionId` en `sessionStorage` desde el login, `userId` del `sub` del token, `requestId` con `withRequestId`.
  - Lo envía en lotes (20 eventos o 10 s) a `NEXT_PUBLIC_TELEMETRY_ENDPOINT`, con 3 reintentos y `sendBeacon` al ocultar la pestaña (`lifecycle.ts`, listener en `window`).
  - Los eventos se emiten en la capa de datos (`lib/inventory.ts`, `lib/auth/api.ts`, los clientes de proveedores e incidencias y `api-client.ts` → `api-events.ts`), en hooks (`useFormTelemetry`, `useListFilterTelemetry`, y `useOrders`/`useIncidents` para `list_page_extended`) y en `components/telemetry/TelemetryRoot.tsx` (vistas, errores y Web Vitals); nunca en las páginas.
  - `apiFetch` envía `X-Request-Id` y el BFF lo reenvía, con `X-Cache` y `X-Total-Count`. Dónde se captura cada uno de los 34 eventos: plan de telemetría, sección 13.6.
- **Sesión en el backoffice (ticket AUTH-02, rama `feature/auth-frontend`, completada; divergencias en `docs/BRIEFING_DIVERGENCES.md`):**
  - **Token (PR 7a, 2026-12-03):** JWT en la cookie `httpOnly` `brasaland_session` (`lib/bff/session.ts`: `SameSite=Lax`, `Secure` fuera de `localhost`, caduca con el token). La guardan `app/api/auth/login` y `app/api/auth/change-password` y la borra `app/api/auth/logout`; `lib/bff/proxy.ts` la convierte en `Authorization: Bearer` en cada reenvío, ignora el `Authorization` del navegador y rechaza con 403 `cross_site_request` las escrituras cuyo `Origin` (o `Sec-Fetch-Site`) no sea el del backoffice. Al navegador solo le llegan `user_id`, `issued_at` y `expires_at`: `lib/auth/session.ts` guarda `sub` e `iat` en `localStorage` (clave `brasaland.session`) para la telemetría y avisa a las demás pestañas con `BroadcastChannel`. En AUTH-02 el token vivía en `localStorage`.
  - **`lib/api-client.ts`:** `apiFetch`/`apiJson` llaman al intermediario (sin `Authorization`: va en la cookie) y convierten los errores en `ApiError` (`status`, `code`, `message`, `details`). Ante un 401, o un 403 `inactive_user`, borran la cookie (`POST /api/auth/logout`) y los datos de la sesión y redirigen a `/login?next=&reason=`, salvo con `endSessionOnAuthError: false` (login y registro).
  - **Rutas:** grupos `app/(protegido)/` (portada y herramientas) y `app/(publico)/` (`/login`, `/register`); las URL no cambian. El layout protegido usa `SessionProvider`, que valida con `GET /auth/me` antes de mostrar nada. `ProtectedShell` y `AccountMenu` completan la cabecera; `useSession()` da acceso al usuario.
  - **`proxy.ts` (PR 7a):** sin la cookie, las vistas protegidas redirigen a `/login?next=` desde el servidor; solo mira si la cookie existe. Su `matcher` excluye `/api`, `_next` y los archivos con extensión. `next dev` no registra un `proxy.ts` nuevo sin reiniciar el servidor.
  - **Recuperación de contraseña (AUTH-03, rama `feature/password-reset`):** `/forgot-password` y `/reset-password` en `(publico)`. `/reset-password` comprueba el enlace al abrirse y declara `referrer: no-referrer`. `lib/auth/validation.ts` reúne las reglas de contraseña (`passwordError`, `validateNewPassword`) y `mergeFieldErrors`. Pendiente: `/account/change-password`.
  - **Cuentas y permisos (PR 7b):** `/cuentas` (solo admin; `components/cuentas/`, `lib/cuentas/`, `useAccounts`) aprueba, rechaza y edita cuentas, y `AccountMenu` muestra a los admins el contador de pendientes (`usePendingAccounts`). Cada herramienta de `lib/tools.ts` declara sus `roles`: la cabecera, la portada y `InventoryNav` filtran con `sectionsForRole`, y `ProtectedShell` muestra `NoPermission` si `rolesForPath` no incluye el rol. `lib/auth/permissions.ts` (`hasRole`, `canManageSuppliers`) oculta en `/proveedores` el alta, la tarifa, el estado y las compras a los `user`. El registro no inicia sesión. Permisos por país (PR 10): `lib/auth/countries.ts` filtra con `countries` de `GET /auth/me` los filtros de país, el alta de proveedor y las sedes del gestor; `/cuentas` exige local y abre el otro país a gerentes.
  - **Perfil:** `/account/profile` (`components/account/`) usa el usuario de `useSession()` y guarda con `PUT /profiles/me`, enviando solo los campos cambiados (vacío → `null`). Después actualiza la sesión con `setUser`.
- **Sigue pendiente:** el resto de dominios (usuarios y perfiles se quedan en TinyDB por directiva). Las migraciones de esquema son scripts SQL numerados (`migrations/001`–`009`) que se aplican a mano; `create_all` solo crea tablas nuevas. El website leerá locales y menú desde el servidor y el alta de Brasa Points se conectará a `POST /loyalty/enrollments`. No describir estas integraciones como implementadas.

### Paquetes Compartidos

- **`@repo/shared-types`** (`packages/shared/`) — tipos base compartidos (`Id`, `BaseEntity`) para uso transversal entre proyectos. Aún sin consumidores.
- **`@repo/brasa-core`** (`packages/brasa-core/`) — modelos y lógica de negocio de Brasaland. Paquete transitorio; lo consume `uis/backoffice`.
- La refactorización de `uis/` consolidó el Talent Pipeline Tracker y `/funciones` como herramientas de `uis/backoffice`; `uis/website` sigue siendo una aplicación independiente. El backoffice no comparte layout con el website.
- **Website:** `/` es la landing y `/registro` el formulario de Brasa Points. `lib/locations.ts` contiene datos de ejemplo y `lib/api.ts` simula el envío; ambas integraciones se sustituirán cuando exista el backend.

### Utilidades Core (`packages/brasa-core/`)

- **Transitorio:** el backend será la fuente de verdad de las reglas de negocio. El paquete no admite reglas ni consumidores nuevos, sirve de referencia para portar la lógica a Python y se eliminará cuando deje de usarse.
- **TypeScript** sin compilar: `uis/backoffice` lo enlaza con una dependencia `file:`, `transpilePackages` y `turbopack.root` en la raíz del repositorio.
- Módulos:
  - `types/models.ts` — modelos de dominio de Brasaland (`MenuItem`, `Location`, `SaleTransaction`, `WasteRecord`, `CountryMetrics`, etc.)
  - `utils/collections.ts` — filtros y ordenamiento (por locación, fechas, categoría, precio, capacidad)
  - `utils/search.ts` — búsqueda por ID, nombre (case-insensitive), búsqueda binaria
  - `utils/transformations.ts` — cálculos financieros, margen de ganancia, scoring de rendimiento, ranking, ticket promedio, métricas por país
  - `utils/validations.ts` — validación de MenuItem, SaleTransaction, Location
  - `utils/test-data.ts` — datos de ejemplo (válidos e inválidos)

### Agentes / IA

- **Python** (esqueleto vacío en `agents/_template/agent.py`)
- Estructura de directorios: `agents/`, `skills/`, `mcps/`, `workflows/`

### Infraestructura y Datos

- `infra/`, `internal/` — solo READMEs, sin implementación.
- **Docker (desarrollo, #infra-40):** `docker-compose.yml` en la raíz (hoy también `prefect-server`, `reporting-pipeline`, `nightly-scheduler`, `redis`, `celery-worker` y `flower`) con los servicios `uis` (`uis/Dockerfile`, `node:22-alpine`; `start.sh` arranca website en el 3000 y backoffice en el 3001 con `next dev`) y `api` (`services/Dockerfile`, `python:3.12-slim` con `uv` 0.13.7 y `services/requirements.txt` generado desde `uv.lock`; Uvicorn con `--reload`), en la red `brasaland-net`. Bind mounts del código, `packages/` como `additional_contexts`, variables por servicio interpoladas desde el `.env` de la raíz (plantilla en `.env.example`) y recarga por sondeo. Guía en la sección "Ejecutar con Docker" del README raíz.
- **Script nocturno de telemetría (#DEV-53):** `scripts/nightly_export.py` es un proceso independiente de la API (no importa FastAPI ni Prefect). Exporta a CSV los `telemetry_events` del día anterior (UTC) en `data/raw/telemetry_exports/`, lanza `data/pipelines/pipeline.py --trigger scheduled` como subproceso y registra cada ejecución en `ops.job_runs` (migración 006, rol `nightly_jobs`, `JOBS_DATABASE_URL`). La lógica de estado está en el paquete `services/jobs/` (`brasaland_jobs.job_runner`, solo SQLAlchemy): `pending → processing → completed | failed`, `processing` como lock (índice único parcial), idempotencia por `(job_name, target_date)` y cierre como `abandoned` de las filas huérfanas. El entorno del script es el proyecto uv de `services/jobs` (grupo `script`: el pipeline, Prefect 3.9.4 y python-dotenv). Lo dispara el servicio `nightly-scheduler` de Compose con supercronic (`scripts/nightly_export.crontab`, `0 8 * * *` UTC); el deployment de Prefect del pipeline ya no tiene horario.
- **Cola de tareas en Docker (#DEV-55):** servicios `redis` (`redis:8.10.3-alpine`, AOF, `noeviction`, volumen `redis-data`, `127.0.0.1:6379`), `celery-worker` y `flower` (`127.0.0.1:5555`), los dos con la imagen `services/tasks/Dockerfile` (uv con el lock, `/opt/venv`). El worker escucha `default` y `dead_letter` (prefork, concurrencia 2), lee `services/tasks/.env` y tiene `stop_grace_period` de 100 s; la API recibe `REDIS_URL=redis://redis:6379/0` y depende de `redis`. Cómo levantar y detener el worker: README raíz, "Cola de tareas".
- `scripts/incident-report/` — procesador de reportes de incidentes en **Python 3**, solo con la librería estándar (`csv`, `decimal`) y pruebas con `unittest`. Lee de `data/raw/` y exporta a `data/process/results.csv`.
- `data/` — estructura por etapas: `raw/`, `process/`, `pipelines/`, `eval/`. `raw/` contiene `incidents-brasaland.csv`; el resto solo tiene READMEs.

---

## Decisiones de Arquitectura

### 1. Estructura Monorepo por Capas

Basada en el template oficial de 4Geeks Academy. Cada carpeta de primer nivel tiene una responsabilidad única:

| Capa | Carpetas | Responsabilidad |
|---|---|---|
| Contexto de negocio | `CONTEXT.md` | Hechos de dominio, restricciones de la empresa asignada |
| Interfaces de usuario | `uis/`, `services/` | Frontends y backends |
| Datos | `data/` | Archivos fuente, pipelines, datasets procesados |
| IA | `agents/`, `skills/`, `mcps/` | Agentes, capacidades reutilizables, servidores MCP |
| Automatización | `workflows/` | Flujos n8n y orquestación entre sistemas |
| Reutilización | `packages/`, `shared/` | Tipos compartidos, SDKs, esquemas |
| Operaciones | `infra/`, `scripts/`, `internal/` | Docker, configs de deploy, scripts internos |
| Documentación | `docs/` | Arquitectura, decisiones, convenciones |

### 1.1 Ubicación de frontends y backend

| Ruta | Qué va aquí cuando se cree |
|---|---|
| `uis/` | Proyectos frontend de la empresa. |
| `uis/website/` | Web corporativa de cara al público (ruta `/`, marca y texto alineados con `CONTEXT.md`). |
| `uis/backoffice/` | App interna de la empresa, con layout propio y separado del sitio público (vista de entrada en `/`). |
| `services/` | APIs y servicios backend. |

**Estado actual:** `uis/website/` y `uis/backoffice/` existen como proyectos Next.js independientes. El Talent Pipeline Tracker es un módulo de `uis/backoffice/`, en `/talento`. Cada herramienta interna nueva se registra en `uis/backoffice/lib/tools.ts`, y eso incluye la formación y el resto de áreas internas. Con la autenticación, esa lista se filtrará por permisos con `GET /auth/me`; la autorización real vive en la API.

La integración mediante BFF, el filtrado de herramientas por permisos y las lecturas dinámicas del website son decisiones futuras de `docs/ARCHITECTURE_PROPOSAL.md`, no comportamiento actualmente implementado.

### 2. Backend Centralizado (Recomendación)

El template recomienda **un único backend FastAPI** en lugar de microservicios. Los endpoints se organizan por módulos/dominios (locations, menus, sales, telemetry, etc.). Solo se deben extraer workers cuando sea estrictamente necesario.

### 3. Next.js App Router con React 19

El frontend usa el App Router de Next.js 16 con:
- Componentes del lado del servidor por defecto
- `"use client"` para interactividad (manejo de estado, efectos, hooks de router)
- Layout anidado con Header global
- Sistema de rutas dinámicas (`/talento/candidates/[id]`)

### 4. Tipos de Dominio de Brasaland

Los modelos de datos están diseñados específicamente para el dominio de Brasaland:
- Precios en dos monedas (USD y COP) con tasa de conversión fija (1 USD = 4000 COP)
- Locaciones con país, ciudad, capacidad, costos operativos
- Ventas con método de pago, mesero, cantidad
- Desperdicio con categorías de razón
- Scoring de rendimiento multi-factor (ingresos, eficiencia, desperdicio, margen)

### 5. Pruebas Manuales de Funciones

La herramienta `/funciones` de `uis/backoffice` ejecuta las utilidades de `@repo/brasa-core` (filtros, búsqueda, reportes, validaciones) con datos de ejemplo mediante `lib/funciones/runner.ts`. Es temporal: cuando las reglas pasen al backend, debe retirarse o llamar a la API.

### 6. Validación de Datos Separada

Las reglas de validación de negocio (para MenuItem, SaleTransaction, Location) viven en módulos independientes (`packages/brasa-core/utils/validations.ts`) y devuelven objetos `{ valid, errors[] }`.

### 7. ESLint con Configuración de Next.js

Se usa `eslint-config-next` con las variantes `core-web-vitals` y `typescript`, ignorando `.next/`, `out/`, `build/`, `next-env.d.ts`.

### 8. Ruff para el código Python

Un único `ruff.toml` en la raíz cubre los ocho proyectos Python, que tienen entornos separados: se ejecuta con `uvx ruff@0.17.6 check .`, sin instalar nada. Fija la versión (`required-version = "==0.17.6"`; con otra, Ruff se niega a ejecutarse) y usa sus reglas por defecto, con `target-version = "py311"`. Particularidades: los paquetes del monorepo (`app`, `brasaland_*` y `tests`) se declaran como propios porque se instalan con un nombre distinto del de su carpeta; las dependencias de FastAPI (`Depends`, `Query`, `File`…) están permitidas en B008, y PLE1205 se desactiva en `services/jobs/job_runner.py` (su registrador propio no es `logging`). No se usa `ruff format` y no hay comprobación en CI (`workflows/` es un área protegida).

---

## Restricciones Técnicas

### Lenguaje y Compilación

- **TypeScript estricto** (`strict: true`) en todos los tsconfig.
- **Target ES2017** para los proyectos Next.js, que también compilan `@repo/brasa-core`.
- **moduleResolution "bundler"** en Next.js.
- Sin transpilador configurado a nivel raíz (cada proyecto maneja su propia compilación).

### Frontend

- Tailwind CSS v4 usa la sintaxis `@import "tailwindcss"` (sin `@tailwind` directives).
- PostCSS configurado con el plugin `@tailwindcss/postcss`.
- Los hooks personalizados incluyen: `useAutoClose`, `useEscapeKey`, `useNotes`, `usePatchField`.
- El path alias `@/*` resuelve desde la raíz del proyecto UI.

### Conversión de Moneda

- Tasa fija: **1 USD = 4000 COP**. No hay manejo de tasas variables ni conexión a APIs de tipo de cambio.

### Modelos de Datos

- `MenuItem`: precio base y costo de ingredientes en USD/COP, `prepTimeMinutes` entre 1 y 60, disponible en al menos un país.
- `Location`: `openingYear >= 2008`, `seatingCapacity > 0`, `staffCount > 0`.
- `SaleTransaction`: `quantity > 0`, `waiterName` no vacío, ambos precios > 0.
- `WasteRecord`: cantidad > 0, costo > 0, razón no vacía.

### Backend

- Existen los dominios `incidents`, `suppliers`, `inventory` y `procurement` (este, solo con las compras consolidadas) de `services/brasaland-api/`. El último análisis de incidentes vive en memoria y se pierde al reiniciar. El inventario, los proveedores (con su historial de tarifas) y las incidencias del gestor están en Supabase (PostgreSQL) con SQLModel; las tablas nuevas desde la telemetría las crean migraciones SQL que se aplican a mano. Solo usuarios y perfiles siguen en TinyDB.
- El tracker sigue usando la API de playground (ver sección de Stack → Backend).
- La autenticación JWT protege todas las rutas salvo login, registro y `/health` (rama `feature/auth-api`). Los permisos por rol están en cada router y el registro necesita la aprobación de un admin (PR 7b); cada cuenta ve solo los datos de su país (PR 10). El backoffice envía el token a través del BFF (rama `feature/auth-frontend`).

### Agentes / IA

- Solo existe el esqueleto del template (`agents/_template/agent.py` vacío).
- No hay agentes, skills, MCP servers ni workflows implementados aún.
- No hay integración con modelos de lenguaje (LLMs) ni frameworks de agentes.

### Infraestructura

- Docker Compose solo para desarrollo local (#infra-40). Sin modo de producción, CI/CD ni scripts de deploy: el despliegue al VPS se eliminó de la consigna.
- En Docker, Next.js corre con Turbopack, como fuera de él. Hasta Next 16.3.5 hacía falta `--webpack`, porque Turbopack no detectaba los cambios en los bind mounts ni con sondeo; con 16.4.6 sí los detecta (verificado el 2026-11-30). El sondeo se activa con `NEXT_WATCH_POLL_INTERVAL_MS` (`watchOptions.pollIntervalMs` en cada `next.config.ts`) y `WATCHFILES_FORCE_POLLING`, porque Docker Desktop no propaga los eventos de archivos de Windows.
- Si cambian las dependencias: regenerar `services/requirements.txt` (si es la API) y `docker compose up --build --renew-anon-volumes`.
- `nightly-scheduler` (Compose) usa supercronic v0.2.51 fijado por sha256 y `TZ=UTC`; lee `services/jobs/.env` y `data/pipelines/.env`. En local hay que definir `NIGHTLY_PIPELINE_ENVIRONMENT=development`: con el entorno por defecto (`production`), la corrida nocturna reescribiría con ceros el reporte calculado con la telemetría de desarrollo. `docker compose config` sin `--quiet` imprime los secretos de los `env_file`.
- Cola de tareas: hay que instalar `celery[redis]`, no solo `celery`, porque el transporte Redis de kombu necesita `packaging` (en local llegaba con pytest y faltaba en la imagen). En Windows, fuera de Docker, el worker necesita `--pool=solo` y Redis con `127.0.0.1` (con `localhost`, cada conexión tarda ~2 s más). Cada cola necesita su propio exchange (`Queue(nombre, Exchange(nombre), routing_key=nombre)`): sin él, Celery copia los mensajes de `default` en `dead_letter`. Tras un corte brusco del worker, Redis reentrega las tareas sin ACK al pasar el `visibility_timeout` (300 s, medido en 309 s). La API HTTP de Flower (`/api/…`) pide autenticación; la interfaz web, no.
- Base de datos de servidor: un proyecto de Supabase (PostgreSQL) para el inventario, los proveedores, las incidencias, la telemetría y los reportes, con la cadena en `DATABASE_URL`. Usuarios y perfiles siguen en un archivo TinyDB local (`storage/auth-db.json`).
- Sin configuración de hosting/cloud.

### Datos

- El único dataset es `data/raw/incidents-brasaland.csv`, que se conserva sin modificar. Los demás datos de ejemplo existen solo en TypeScript (`packages/brasa-core/utils/test-data.ts`), sin persistencia.
- Los artefactos generados en `data/process/` (como `results.csv`) no se versionan.
- Las copias diarias de `telemetry_events` (`data/raw/telemetry_exports/telemetry_YYYY-MM-DD.csv`, del script nocturno) no se versionan: llevan los seudónimos de usuario y sesión de `tags`. Son respaldo, no entrada del pipeline, y nunca se sobrescriben.

### Dependencias Externas

- **Node.js**: requerido para el frontend Next.js.
- **Python 3**: requerido para `services/brasaland-api/` (≥ 3.11, con su `.venv`, gestionado con **uv**; en Windows `winget install --id astral-sh.uv -e`), para `scripts/incident-report/` (sin dependencias; importa el servicio del backend) y para agentes (esqueleto).
- Sin gestor de monorepo configurado a nivel raíz (no hay `package.json` raíz, ni turborepo, ni nx, ni lerna).

---

_Actualizado: 2026-11-19_