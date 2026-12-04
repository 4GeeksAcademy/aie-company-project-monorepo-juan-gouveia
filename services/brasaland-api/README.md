# Brasaland API (`services/brasaland-api`)

Brasaland's central API, built with FastAPI and organized by domain as described in [`docs/ARCHITECTURE_PROPOSAL.md`](../../docs/ARCHITECTURE_PROPOSAL.md). It implements these domains:

- **`incidents`:** the analysis of the operational incidents CSV used by Operations and the backoffice, and the centralized incident manager (registration, tracking and metrics).
- **`suppliers`:** Procurement's supplier directory, with the rate history. Stored in Supabase (PostgreSQL) with SQLModel, like the incident manager (PR 6).
- **`procurement`:** consolidated purchases per supplier and currency (PR 6). It has no tables: it asks `inventory` for the entries and `suppliers` for the names, through their `service.py`.
- **`auth`, `users` and `profiles`:** JWT sign-in, users (credentials only) and profiles (name and contact details), stored in TinyDB (ticket AUTH-01).
- **`inventory`:** ingredients, supplier deliveries and consumption or waste exits, with stock calculated from the orders. Stored in Supabase (PostgreSQL) with SQLModel (Milestone 5, ticket BRD-0512).

> _Spanish version: [README.es.md](./README.es.md)._

## Status

- **Implemented:** the `incidents`, `suppliers` and `inventory` domains, authentication (`/auth`, `/users`, `/profiles`) and `GET /health`.
- **Inventory (Milestone 5, branch `feature/inventory-orm`):** 6 routes under `/api/v1/inventory`, with calculated stock and no way to edit it directly. See [`inventory` domain](#inventory-domain).
- **Passwords (AUTH-03, branch `feature/password-reset`):** reset by email (Resend) and change while signed in. See [Password reset and change](#password-reset-and-change).
- **Incident manager (branch `feature/incident-manager`):** creation, filtered list, detail, status changes and metrics. See [Centralized incident manager](#centralized-incident-manager).
- **TinyDB to Supabase (PR 6, branch `feature/tinydb-to-supabase`):** suppliers and the incident manager move to Supabase (migration 009, copied with `uv run copy-tinydb`), inventory entries are linked to the directory (`supplier_id`), and there is a rate history and consolidated purchases. See [`suppliers` domain](#suppliers-domain) and [Copy from TinyDB](#copy-from-tinydb-uv-run-copy-tinydb).
- **Telemetry (branches `feature/telemetry-capture` and `feature/telemetry-storage`):** `POST /telemetry/events` validates each event of the backoffice batches on its own, stores the valid ones in the Supabase `telemetry_events` table with a single INSERT per batch and answers `{"received", "stored", "rejected"}`. See [Telemetry receiver](#telemetry-receiver-post-telemetryevents).
- **Sign-up with approval and permissions by role (PR 7b, branch `feature/accounts-approval`):** a new account waits until an admin approves it, with emails to the admins and to whoever signed up, and the supplier writes and purchases are for admins and managers. See [Sign-up with approval](#sign-up-with-approval-pr-7b).
- **Permissions by country (PR 10, branch `feature/country-permissions`):** the country of an account is the one of its location. An admin sees both countries; a manager, theirs and any other an admin opens to them; a user, theirs. See [Permissions by country](#permissions-by-country-pr-10).
- **Protected routes (AUTH-01):** every route requires a valid token except `POST /auth/login`, `POST /users` (sign-up), `POST /auth/forgot-password`, `POST /auth/reset-password`, `POST /auth/reset-password/validate` (all three from AUTH-03), `GET /health` and `POST /telemetry/events` (telemetry receiver). That includes the 7 `incidents` routes (2 from the analyzer and 5 from the manager) the 7 `suppliers` routes, the `procurement` one and the 9 `inventory` routes (the 6 of the briefing, `GET /price-alerts` and the `PUT` and `DELETE` of the minimums per location), which are protected when their routers are registered in `main.py`. A test walks the OpenAPI schema and fails if a new route is accidentally left unprotected.
- **Storage:**
  - The latest incident analysis is kept in memory and is lost when the API restarts.
  - Suppliers (with their rate history) and the manager's incidents are stored in **Supabase** with SQLModel since PR 6: tables `suppliers`, `supplier_rate_history`, `incidents` and `incident_seed_log`. Only [`migrations/009_suppliers_incidents.sql`](./migrations/009_suppliers_incidents.sql) creates them, with RLS; without it, their routes answer 503 (`suppliers_unavailable`, `incidents_unavailable`) and the log asks for the migration. Until PR 6 they lived in `storage/brasaland-db.json` (TinyDB), which is no longer used.
  - Users, profiles and password reset links (`password_resets`) are stored in another TinyDB file, `storage/auth-db.json`. As the briefing requires, users and profiles will stay in TinyDB even after PostgreSQL arrives.
  - Inserts into that file compute the document ID by reading the file, so they do not clash with writes from another process (for example, `uv run create-admin` while the API is running).
  - In the TinyDB domains (authentication), only `repository.py` and `database.py` know about storage.
  - Inventory is stored in **Supabase** (PostgreSQL) with SQLModel: tables `ingredients`, `ingredient_entries` and `ingredient_exits`. The connection lives in `app/core/database.py`, and the API keeps both connections open at once: TinyDB for authentication and Supabase for the rest of the business data. No users table is replicated in Supabase: orders and the rate history only store the TinyDB UUID.

## Requirements

- Python 3.11 or later (tested with 3.12).
- [uv](https://docs.astral.sh/uv/) to install and run it. On Windows: `winget install --id astral-sh.uv -e`. After installing it, open a new terminal so the PATH includes it.

## Install and run

From this folder:

```bash
uv sync --extra dev                                 # creates .venv and installs what uv.lock pins
cp .env.example .env                                # and fill in SECRET_KEY and DATABASE_URL (see below)
uv run --env-file .env seed                         # loads the briefing suppliers into Supabase (optional; needs migration 009)
uv run create-admin                                 # creates the first administrator (required by the inventory seed)
uv run set-location ana@brasaland.com 3            # assigns an account its location (managers and users need one to record orders)
uv run --env-file .env seed-inventory               # loads the briefing inventory into Supabase
uv run --env-file .env uvicorn app.main:app --reload --port 8000
```

- Interactive docs: http://localhost:8000/docs
- API contract: http://localhost:8000/openapi.json

<details>
<summary>Without uv, with pip</summary>

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"     # on macOS or Linux: .venv/bin/python
.venv\Scripts\seed
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

pip does not use the versions pinned in `uv.lock`, and `uvicorn` needs `--env-file .env` to load the configuration.
</details>

### Environment variables

The API **does not start** if `SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES` or `DATABASE_URL` is missing or invalid: the error names the variable to check. They have no default value in the code. Locally they are read from the `.env` file (ignored by Git) with `uv run --env-file .env`. The template is [`.env.example`](./.env.example).

| Variable | Required | Use |
|---|---|---|
| `SECRET_KEY` | Yes | JWT signing key, at least 32 characters. Generate one with `uv run python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Yes | Minutes an access token is valid (integer greater than 0) |
| `DATABASE_URL` | Yes | Supabase PostgreSQL connection string (inventory, suppliers, manager incidents, telemetry and reports): **Connect → Session pooler** (works over IPv4), with the database password instead of `[YOUR-PASSWORD]`. **It is a secret: it only goes in `.env`.** It must start with `postgresql://`; the API uses the psycopg2 driver. Special characters in the password (`@`, `:`, `/`, `#`…) must be URL-encoded (`%40`…) |
| `AUTH_DB_PATH` | No | TinyDB file for users and profiles; defaults to `storage/auth-db.json` |
| `RESEND_API_KEY` | No | [Resend](https://resend.com/api-keys) API key with "Sending access". **It is a secret: it only goes in `.env`.** Without it, the API starts, logs a warning and does not send password reset or sign-up approval emails |
| `EMAIL_FROM` | No | Sender of the emails; defaults to `Brasaland <onboarding@resend.dev>`. Without a verified domain in Resend, that sender only delivers to the Resend account's email |
| `FRONTEND_URL` | No | Backoffice address, used for the `<FRONTEND_URL>/reset-password?token=...` link and the sign-up approval email links (`/cuentas?estado=pendiente` and `/login`, PR 7b); defaults to `http://localhost:3001`. Its origin is also the only one allowed by the `/telemetry` CORS |
| `PASSWORD_RESET_EXPIRE_MINUTES` | No | Minutes a reset link stays valid, between 15 and 60; defaults to 30. With a value outside that range, the API does not start |
| `TELEMETRY_ENDPOINT` | No | URL of the telemetry receiver (today, `http://localhost:8000/telemetry/events`). Declared from the start to set the pattern: the API does not send events yet, so it is only validated (a full `http(s)://` URL; otherwise the API does not start) and logged at startup |

## Tests

```bash
uv sync --extra dev    # pytest, pytest-cov and httpx
uv run pytest          # all 1563 tests
uv run pytest --cov    # with coverage of app/
```

The test plan, the suites, per-suite commands, coverage and the bugs found are in [TESTING.md](./TESTING.md). The 1563 tests break down as follows:

- **Authentication unit tests (166, `tests/auth/`, ticket AUTH-088):** the logic of the 15 `auth`, `users` and `profiles` endpoints and of the tokens, without HTTP: happy path, edge case and failure mode for each. On their own, they reach 88% coverage of authentication.
- **Supplier and incident unit tests (106, `tests/suppliers/` and `tests/incidents/`, ticket API-042):** the logic of the 6 supplier endpoints and the 5 incident manager endpoints, without HTTP, with the three levels for each. On their own, they reach 84% coverage of both domains.
- **Inventory (143, `tests/inventory/`, Milestone 5 and later):** models (tables, FKs and unique SKU enforced by the database), schemas with the briefing values, the endpoints and the service without HTTP (calculated stock, 400 without writing, `user_uuid` of the authenticated user), the seed and the query count (no N+1); and, from later tasks, the price alerts and the stock and minimums per location (PR 5). Together with the integration and SQL connection tests, the domain reaches 97% coverage.
- **HTTP integration (621, `tests/integration/`, `integration` marker):** the contract with the backoffice. Every authentication, supplier, incident and inventory endpoint over HTTP (sign-in with JSON and with a form, CSV upload, status codes, error format and headers), and the 13 `incidents` and `suppliers` routes, which respond 401 without a token, or with a malformed, unsigned, expired or foreign-key token. No route is open other than the declared public ones. The serialization guard (`test_response_models.py`) requires every JSON response to be a named model (except the CSV export), no password, hash or reset token in any response, and no email in the auth flows other than `GET /auth/me` (see [`docs/serialization-audit.md`](../../docs/serialization-audit.md)).
- **`core` (139):** configuration from the environment (the API doesn't start without a key or without `DATABASE_URL`), the SQL connection (per-request session and psycopg2 driver), password hashing and tokens, email sending, error headers, the migrations (RLS and the briefing values in 009), the copy from TinyDB, and the dependencies between suppliers, inventory and procurement.
- **`incidents` (51, `tests/domains/`):** the CSV analyzer service and the incident manager (model with the exact values, and repository: lifecycle, filters, `/summary` and the seed without duplicates). The console script (`scripts/incident-report/`) also tests the CSV rules.
- **`suppliers` (66, `tests/domains/`):** the model with the briefing values, the seeder and the repository (including writes from two processes).
- **`users`, `profiles` and `auth` (83, `tests/domains/`):** models, repositories (including writes from another process), the user service, `uv run create-admin` and `uv run set-location`.
- **Telemetry (130, `tests/telemetry/`):** the event catalogue generated from the schemas, the models, the per-event validation and storage of the receiver, and the technical report (period, analysis with Pandas and the task contract).
- **Business reporting (25, `tests/reporting/`):** the `/reporting` endpoints (weekly KPIs, latest run and manual trigger), with Prefect simulated.
- **Task queue (20, `tests/tasks/`):** `TaskQueue` without HTTP (deduplication and the states the router does not reach), with Redis and Celery simulated.
- **Locations (13, `tests/locations/`):** migration 004 and `GET /api/v1/locations` (the 14 rows, the incident manager codes, the cache and the 503 without the table).

Each test uses a temporary TinyDB database for authentication, a temporary SQLite database instead of Supabase (with the migration 009 tables and foreign keys enabled) and its own configuration, so it never touches `storage/` or Supabase, nor depends on `.env`.

## Structure

```
app/
├── main.py                 # Creates the app, GET /health, registers routers under /api/v1, validates configuration, seeds suppliers and creates the inventory tables on startup
├── core/
│   ├── config.py           # Environment variables (JWT, email and password reset) and API_PREFIX
│   ├── database.py         # Supabase: SQLModel engine (DATABASE_URL, psycopg2), init_db (create_all) and get_db (per-request session)
│   ├── security.py         # bcrypt hashing and JWTs: access tokens and reset tokens (purpose, jti)
│   ├── email.py            # EmailMessage and senders: Resend, or disabled without RESEND_API_KEY
│   ├── storage.py          # insert_with_file_id: the ID of an auth TinyDB document, read from the file
│   ├── copy_tinydb.py      # `uv run copy-tinydb`: copies suppliers and incidents from brasaland-db.json to Supabase (PR 6)
│   ├── timing.py           # Timing middleware and X-Request-Id: one log line per request (api.timing logger)
│   ├── logs.py             # console_logger: own loggers with console output
│   ├── cors.py             # CORS limited to a route prefix (only /telemetry)
│   ├── cache.py            # TTLCache: thread-safe in-memory cache with TTL and invalidation
│   └── errors.py           # Single error format
└── domains/
    ├── auth/
    │   ├── router.py       # Login, /auth/me and forgot/reset/change-password
    │   ├── dependencies.py # get_current_user, require_admin and the "your own account or admin" rule
    │   ├── schemas.py      # LoginRequest, Token, CurrentUser and password inputs
    │   ├── passwords.py    # Password reset and change; hourly limit
    │   ├── emails.py       # Password reset email (HTML and text)
    │   ├── models.py       # PasswordReset
    │   └── repository.py   # password_resets table
    ├── users/
    │   ├── models.py       # Role, User, UserCreate, UserUpdate, UserPublic, UserListItem
    │   ├── database.py     # TinyDB for users and profiles (auth-db.json) with a shared lock
    │   ├── repository.py   # User reads and writes
    │   ├── service.py      # Create, get by ID or email, update, delete and authenticate
    │   ├── router.py       # /users endpoints
    │   ├── emails.py       # Sign-up approval emails: to the admins, approved and rejected (PR 7b)
    │   ├── create_admin.py # `uv run create-admin`
    │   ├── set_location.py # `uv run set-location <email> <1-14|ninguno>`
    │   ├── exceptions.py   # DuplicateEmailError
    │   └── dependencies.py # Storage injection
    ├── profiles/
    │   ├── models.py       # Profile, ProfileUpdate
    │   ├── repository.py   # Profile reads and writes
    │   └── router.py       # GET and PUT /profiles/me and /profiles/{user_id}
    ├── incidents/
    │   ├── router.py       # CSV analyzer: endpoints, HTTP translation only
    │   ├── service.py      # Re-exports the CSV rules from packages/shared (brasaland_shared)
    │   ├── exceptions.py   # File errors (from packages/shared) and invalid transition
    │   ├── schemas.py      # Analysis response format
    │   ├── repository.py   # Latest analysis, in memory
    │   ├── models.py       # Manager: Incident, briefing enumerations and lifecycle
    │   ├── database.py     # Manager: incidents and incident_seed_log SQLModel tables (own registry; created by 009)
    │   ├── incident_repository.py # Manager: reads and writes in Supabase; a database failure is a 503
    │   ├── manager_router.py # Manager: /incidents endpoints
    │   └── dependencies.py # Repository injection
    ├── inventory/
    │   ├── models.py       # ORM models (SQLModel): Ingredient, IngredientEntry, IngredientExit
    │   ├── schemas.py      # Pydantic request and response schemas, separate from the models
    │   ├── service.py      # Stock calculated in SQL (total and per location), negative stock rejection per location, lists without N+1 and spend per supplier for procurement
    │   ├── links.py        # Links entries to the directory (supplier_id), with the IDs from suppliers.service
    │   ├── thresholds.py   # Minimums per location: the unit's, or the one configured in stock_thresholds (migration 008)
    │   ├── price_alerts.py # Price alerts: ingredient_price_variance_detected events with product and supplier names
    │   ├── router.py       # /inventory endpoints
    │   ├── cache.py        # Cache for GET /products (60 s) and GET /orders (5 min); writes clear it
    │   └── seed.py         # Briefing seed data (`uv run seed-inventory`)
    ├── procurement/
    │   ├── purchases.py    # Consolidated purchases per supplier and currency: period, grouping and totals
    │   └── router.py       # GET /purchases
    ├── locations/
    │   ├── models.py       # locations table (SQLModel with its own registry, outside init_db)
    │   ├── schemas.py      # LocationRead
    │   ├── service.py      # Catalogue read, 10-minute cache and 503 if the table is missing
    │   └── router.py       # GET /locations
    ├── tasks/
    │   ├── queue.py        # TaskQueue: enqueue by name, owner and dedupe registry in Redis, states
    │   ├── dependencies.py # get_task_queue (Redis from REDIS_URL, created on first use) and 503 without a queue
    │   ├── schemas.py      # TaskAccepted (202) and TaskStatus
    │   └── router.py       # GET /tasks/{task_id} (whoever enqueued it or an admin)
    ├── telemetry/
    │   ├── models.py       # telemetry_events table (SQLModel with its own registry, outside init_db)
    │   ├── schemas.py      # TelemetryEvent (envelope), TelemetryBatch (loose) and TelemetryReceipt
    │   ├── catalog.py      # GENERATED from event-schemas.json: allowlist, level, value and message per event
    │   ├── generate_catalog.py # `uv run telemetry-catalog`: regenerates catalog.py
    │   ├── service.py      # Per-event validation, event to row and bulk insert with ON CONFLICT
    │   ├── report.py       # Technical report: period, dedupe key and task arguments
    │   └── router.py       # POST /telemetry/events (receiver) and POST /telemetry/report (enqueues; admins only)
    └── suppliers/
        ├── models.py       # Pydantic models: Supplier, SupplierCreate, RateUpdate, StatusUpdate, RateChange
        ├── database.py     # suppliers and supplier_rate_history SQLModel tables (own registry; created by 009)
        ├── repository.py   # Reads and writes in Supabase, with the rate history
        ├── service.py      # What other domains ask for: the ID by name and the names by ID (read only)
        ├── router.py       # /suppliers endpoints
        ├── seed.py         # Initial suppliers from the briefing (`uv run seed`)
        ├── exceptions.py   # DuplicateSupplierError, SuppliersUnavailable (503)
        └── dependencies.py # Repository injection
storage/                    # auth-db.json (TinyDB) and backups/; ignored by Git
tests/                      # Mirrors the app/ structure, plus auth/ (auth unit tests), inventory/ and integration/ (HTTP; see TESTING.md)
```

The incidents CSV rules live in the shared package [`packages/shared`](../../packages/shared/README.md) (`brasaland_shared.incidents`), which `scripts/incident-report/analyze.py` and `scripts/seed_incidents.py` also use. The API installs it as a local dependency (`[tool.uv.sources]` in `pyproject.toml`), so `uv sync` is enough; `incidents/service.py` only re-exports what the analyzer uses.

The metrics of the telemetry technical report live in the [`services/telemetry`](../telemetry/README.md) package (`brasaland_telemetry.analysis`, with Pandas), which the API installs the same way. Its tests are in `tests/telemetry/test_report_analysis.py`.

## `incidents` domain

### `POST /api/v1/incidents/analyze`

Receives the CSV as `multipart/form-data` in the `file` field. It validates it, summarizes it and stores it as the latest analysis.

The response (200) includes:

- `source_file` and `analyzed_at`;
- `total_records`, `valid_records` and `invalid_records`;
- `invalid_breakdown`: all 7 rules, always, with their count;
- `invalid_records_detail`: ID, file row (the header is row 1) and rules of each invalid record;
- `categories` and `statuses`: code, count and percentage over valid records;
- `satisfaction`: closed cases, scored cases, average and the 1-to-5 distribution.

### `GET /api/v1/incidents/results/export`

Downloads the latest analysis as `results.csv`, with `Content-Disposition: attachment`. It has one row per metric, with the `metric`, `value` and `percentage` columns, the same as the script's export.

It is the only route without a Pydantic response schema: the response is a file, not JSON. The route declares `response_model=None` explicitly and documents the `text/csv` content in OpenAPI (see [`docs/serialization-audit.md`](../../docs/serialization-audit.md), I2).

## Centralized incident manager

Incident registration and tracking from the backoffice (branch `feature/incident-manager`). It shares the `/incidents` prefix with the CSV analyzer, but they are separate pieces: the analyzer does not store incidents.

### Model

`Incident` uses exactly the briefing's names and values:

| Field | Values |
|---|---|
| `id` | Integer generated by the database; incidents copied from TinyDB keep theirs |
| `title` | Required, 1 to 120 characters |
| `description` | Required, 1 to 2,000 characters |
| `category` | `equipment_failure`, `supply_issue`, `customer_complaint`, `staff_issue`, `facility_issue`, `pos_system`, `delivery_issue`, `other` |
| `status` | `open`, `in_progress`, `resolved`, `discarded` |
| `origin` | `customer`, `branch`, `internal` |
| `branch` | Required for every origin: `central` and the briefing's 14 locations (`medellin_centro` … `fort_lauderdale`) |
| `created_at`, `updated_at` | Date and time in UTC, generated by the system |

- Every new incident starts as `open`: `POST` accepts `status` only with that value.
- Lifecycle: `open → in_progress | discarded`; `in_progress → resolved | discarded`. `resolved` and `discarded` are final.
- It is stored in the Supabase `incidents` table (migration 009). The list filters, counts and paginates in the database, and the status change locks the row (`FOR UPDATE`) so two simultaneous changes are applied one after the other.
- Without the migration, or if the database fails, the manager routes answer 503 `incidents_unavailable`.

### Endpoints

| Method and route | Response | Errors |
|---|---|---|
| `POST /api/v1/incidents` | 201 with the incident | 400 `invalid_request` (with `details`) |
| `GET /api/v1/incidents` | 200 with the list, newest first. Each row (`IncidentListItem`) has every field except `updated_at`, which only the detail returns. Optional `status`, `origin`, `branch` and `category` filters, which can be combined. Optional pagination: `limit` (1–200) and `offset` (≥ 0); without `limit` it returns every incident. The `X-Total-Count` header always carries the number of incidents that match the filters | 400 if a filter, `limit` or `offset` is not valid |
| `GET /api/v1/incidents/summary` | 200 with `total`, `by_status`, `by_category`, `by_origin` and `by_branch`; each breakdown includes every value, also at 0 | — |
| `GET /api/v1/incidents/{id}` | 200 with the incident | 404 `incident_not_found` |
| `PATCH /api/v1/incidents/{id}/status` | 200 with the incident; only changes `status` and `updated_at` | 400 `invalid_transition` (the message says which states are allowed) or `invalid_request`; 404 |

- **Validation errors with 400:** on these routes, as their assignment requires, a missing field or a value that is not allowed returns 400, with the same body as the 422 in the rest of the API. The other routes still return 422.
- **Empty database:** the list is `[]` and the metrics are 0.

## `suppliers` domain

It is the single source of truth for Brasaland's supplier directory, replacing Procurement's spreadsheet.

### Model

Names and values match the briefing exactly:

| Field | Type | Rules |
|---|---|---|
| `name` | text, required | Not empty; unique, ignoring case and surrounding spaces |
| `country` | text, required | `"Colombia"` or `"USA"` |
| `categories` | list, required | At least 1, no repeats, from `carne`, `verduras_y_hortalizas`, `salsas_y_condimentos`, `bebidas`, `packaging`, `productos_limpieza`, `lacteos`, `carbon_y_combustible` |
| `rate_per_unit` | number, required | Greater than 0. Rejects text, booleans, NaN and infinity |
| `currency` | text, required | `"COP"` for Colombia and `"USD"` for USA |
| `status` | text, required | `"active"` or `"suspended"` |
| `contact_email` | text, optional | Valid email |
| `notes` | text, optional | Up to 1000 characters |
| `id` | integer, generated | Assigned by the database; suppliers copied from TinyDB keep theirs |
| `updated_at` | datetime, generated | UTC; set on creation and every time `rate_per_unit` changes |

Clients cannot send `id`, `updated_at` or any unknown field: the API responds 422.

### Endpoints

| Endpoint | Success | Errors |
|---|---|---|
| `POST /api/v1/suppliers` | 201 with the full supplier and its `id` | 422 if the input is invalid; 409 `duplicate_supplier` if the name already exists |
| `GET /api/v1/suppliers?country=&category=` | 200. Without parameters, all of them; filters can be combined | 422 if a filter has an unknown value |
| `GET /api/v1/suppliers/{id}` | 200 | 404 `supplier_not_found` |
| `PATCH /api/v1/suppliers/{id}/rate` | 200 with `{"rate_per_unit": ...}`. Updates `updated_at` and adds the rate to the history | 404; 422 if the rate is ≤ 0 or missing |
| `PATCH /api/v1/suppliers/{id}/status` | 200 with `{"status": ...}`. Does not change `updated_at`, which is the date of the last rate change | 404; 422 if the status is invalid |
| `DELETE /api/v1/suppliers/{id}` | 200 with the deleted supplier | 404 |
| `GET /api/v1/suppliers/{id}/rate-history` | 200 with its rates, newest first: `rate_per_unit`, `currency`, `recorded_at`, `recorded_by` (account UUID) and `recorded_by_name` (its profile name) | 404 |

According to the briefing, suppliers are not deleted: they are suspended. `DELETE` only exists to correct wrong data; it also deletes the rate history, and the supplier's inventory entries are left without `supplier_id`.

All of them answer 503 `suppliers_unavailable` if migration 009 is missing or the database fails.

**Who can use them (PR 7b, D6):** any account with a session reads the directory, a supplier and its rate history; `POST`, `PATCH /rate`, `PATCH /status` and `DELETE` are for `admin` and `manager` (`require_manager_or_admin`), and any other role gets 403 `forbidden`.

### Rate history and purchases

They cover two Procurement gaps in `CONTEXT.md`: the price history and the consolidated view of purchases in both markets (PR 6). Purchases belong to the `procurement` domain: `GET /api/v1/purchases?start=&end=&supplier_id=` answers 200 with the spend per supplier and currency in the period, 422 `invalid_period` and 503 `purchases_unavailable`. Only `admin` and `manager` (PR 7b): any other role gets 403 `forbidden`. The guard is applied when the router is registered in `app/main.py`, so that `procurement` does not import `auth` (domain boundary rule of PR 6).

- **Rate history** (`supplier_rate_history`): one row on creation and another on every `PATCH /rate`, in the same transaction as the supplier and with the UUID of whoever recorded it. It starts with the copy from TinyDB, which only kept the current rate; those rows and the seed ones have no author.
- **Link with the inventory:** each entry stores `supplier_id`, the directory supplier whose name matches `supplier_name` ignoring case and surrounding spaces, or `null` if it is not in the directory. `supplier_name` is kept, as the Milestone 5 briefing requires.
- **Consolidated purchases:** the spend is the sum of `quantity × unit_cost` of the period's entries, in the currency of the ingredient's country (COP or USD). Currencies are never added together: there is no conversion. Entries without `unit_cost` (older than gap B5) are counted in `entries_without_cost` and add no spend. Entries not linked to a supplier get their own row, with the name written in the entry.
- **Period:** `start` and `end` (UTC dates, inclusive). Defaults to the last 30 days; at most 366. With `supplier_id`, only that supplier.

### Seeder

- **`uv run --env-file .env seed`:** inserts into Supabase the 15 briefing suppliers that do not exist yet, comparing by name. It ends with a message such as `Seeder completado: 15 proveedores insertados, 0 ya existían. Total en la base: 15 (...)`. Running it again does not duplicate anything.
- **On API startup:** it seeds only if the table is empty, so the demo never starts empty. A supplier deleted with `DELETE` does not come back on restart; `uv run seed` does restore it.
- **First rate:** each seeded supplier starts its history with the briefing rate, without an author.
- **Without migration 009:** the API still starts and warns in the log; `uv run seed` exits with code 1 and asks for it.
- **With the API running:** it can run; the unique index on the name prevents duplicates even if two creations arrive at once.

### Copy from TinyDB (`uv run copy-tinydb`)

It runs once, after applying migration 009: `uv run --env-file .env copy-tinydb [--from <path>]` (defaults to `storage/brasaland-db.json`).

- It copies suppliers, incidents and `incident_seed_log` **with their IDs and dates**, because the telemetry already stored points to the supplier IDs, and it resets the Postgres sequences.
- It validates every record with the API models before writing; if any fails, it writes nothing and exits with code 1.
- It starts the rate history (one row per supplier) and links the existing inventory entries to their supplier.
- It is idempotent and does not modify the JSON. Once the totals are checked, the JSON is moved by hand to `storage/backups/`.
- It does not touch `storage/auth-db.json`: users and profiles stay in TinyDB.

## `inventory` domain

Centralized ingredient inventory (Milestone 5, ticket BRD-0512). Operations' rule is that **stock cannot be modified directly**: it only changes by recording an inbound order (supplier delivery) or an outbound order (consumption or waste), and every order is traceable to the user who created it. The data lives in Supabase (PostgreSQL) and is modelled with SQLModel.

### Model

Entity and field names are exactly the briefing's. The ORM models (`models.py`) and the API schemas (`schemas.py`) are separate classes: no endpoint returns an ORM object.

| Entity (table) | Fields | Rules |
|---|---|---|
| `Ingredient` (`ingredients`) | `id`, `name`, `sku`, `unit`, `category`, `country` | Unique `sku`; `unit`: `kg`, `litro` or `unidad`; `category`: `meat`, `produce`, `sauce`, `beverage`, `packaging` or `cleaning`; `country`: `CO` or `US`. **No stock column**: `current_stock` only exists in the response |
| `IngredientEntry` (`ingredient_entries`) | `id`, `ingredient_id` (FK), `quantity`, `supplier_name`, `supplier_id`, `unit_cost`, `location_id`, `created_at`, `user_uuid` | `quantity` > 0; `unit_cost` > 0, required, in the currency of the ingredient's country (COP or USD); `location_id` from 1 to 14 (not an FK) |
| `IngredientExit` (`ingredient_exits`) | `id`, `ingredient_id` (FK), `quantity`, `reason`, `waste_reason`, `location_id`, `created_at`, `user_uuid` | `reason`: `consumption` or `waste`; `waste_reason` (`expired`, `kitchen_error` or `theft_suspected`) is required for waste and rejected for consumption (422 on the field) |

- **`current_stock`** = sum of the ingredient's entries − sum of its exits **across all locations**, calculated by the database on every read: the briefing's rule 1, unchanged.
- **Stock per location** (PR 5, gap B3 of the telemetry plan): `stock_by_location` splits that total by `location_id`, each location with its minimum. Everything operational is per location: an exit can only use the stock of its own location (see [Stock and minimums per location](#stock-and-minimums-per-location)). This reverses decision D7 of Milestone 5 in rule 2.
- **`user_uuid`** is the TinyDB `id` of the authenticated user; the API sets it from the token. Sending it in the body returns 422. It is not an FK: users are not replicated in Supabase.
- **`created_at`** is set by the API, in UTC.
- **`supplier_id`** (PR 6) is set by the API from `supplier_name`: the directory supplier with that name, or `null` if it is not there. It is an FK to `suppliers` that only migration 009 creates (`ON DELETE SET NULL`); it is not part of the Milestone 5 briefing. See [Rate history and purchases](#rate-history-and-purchases).
- **`unit_cost` and `waste_reason`** (telemetry capture, gaps B5 and B6 of the [plan](../../docs/telemetry/telemetry-plan.md)): responses return them as `null` for older orders. On an existing database, `create_all` does not add these columns: run [`migrations/001_inventory_unit_cost_waste_reason.sql`](./migrations/001_inventory_unit_cost_waste_reason.sql) once in the Supabase SQL Editor **before** starting the API with this code.
- **RLS in Supabase** (telemetry storage, Phase 4): Supabase exposes the `public` tables through its REST API to the `anon` and `authenticated` roles, and the inventory tables were created without RLS. [`migrations/003_inventory_rls.sql`](./migrations/003_inventory_rls.sql) enables RLS with no policies and revokes those roles' privileges (also on the `id` sequences), as 002 does for `telemetry_events`. The API connects as `postgres`, which is not subject to RLS, so nothing changes for it. Run it once in the SQL Editor, and again if the tables are recreated on a new database. `tests/core/test_migrations.py` fails if an API table is left without RLS in some migration.

### Endpoints

All of them require a token. The router has the `/inventory` prefix and is mounted under `/api/v1`.

| Method and route | Use | Responses |
|---|---|---|
| `GET /api/v1/inventory/products` | Ingredients with `current_stock` (total) and `stock_by_location`; `?country=CO` or `US` filters by market; `?location_id=1`–`14` keeps the ingredients of that location's country, with its stock and minimum | 200, 422, 503 |
| `POST /api/v1/inventory/products` | Creates an ingredient; it starts with zero stock | 201, 409 `duplicate_sku`, 422 |
| `GET /api/v1/inventory/products/{id}` | One ingredient with its current stock (total and per location); `?location_id` for one location | 200, 404 `ingredient_not_found`, 422, 503 |
| `POST /api/v1/inventory/orders/inbound` | Records a supplier delivery (`IngredientEntry`) | 201, 404, 422, 503 |
| `POST /api/v1/inventory/orders/outbound` | Records consumption or waste (`IngredientExit`) from the stock of its location; the 201 adds that location's stock before and after and its minimum | 201, **400 `insufficient_stock`**, 404, 422, 503 |
| `GET /api/v1/inventory/orders` | `{"inbound": [...], "outbound": [...]}` newest first. Each order carries a flat projection of its ingredient (`ingredient_id`, `ingredient_name`, `ingredient_sku`, `ingredient_unit`) and `user_uuid`, with no nested object; the two `POST` routes return the same shape. Optional filters and pagination (see [Order history filters and pages](#order-history-filters-and-pages)); without them, every order | 200, 422 |
| `GET /api/v1/inventory/price-alerts` | Price alerts of the last 7, 30 or 90 days, with product and supplier names; **`admin` and `manager` only** (see [Price alerts](#price-alerts-get-apiv1inventoryprice-alerts)) | 200, 403, 422 |

### Order history filters and pages

`GET /orders` accepts these optional query parameters, which can be combined:

| Parameter | Effect |
|---|---|
| `type` | `inbound` (entries only) or `outbound` (exits only) |
| `q` | Text in the ingredient name or SKU, case- and accent-insensitive (`platano` finds "Plátano maduro", as the backoffice history did in the browser); `%` and `_` are matched literally. Blank is ignored. Up to 120 characters |
| `ingredient_id` | Only the orders of that ingredient (an unknown ID returns empty lists, not 404). Telemetry uses `?ingredient_id=X&type=inbound` |
| `limit` | 1–200. Without it, every order that matches the filters, as the Milestone 5 briefing asks |
| `offset` | ≥ 0, default 0 |

- **One page over both lists:** the page is cut from entries and exits together, newest first (on the same `created_at`, entries first, then the highest `id`), and split into `inbound` and `outbound`. A page of 50 may have, for example, 30 entries and 20 exits. The body keeps its shape.
- **`X-Total-Count`:** always present, with the number of orders (entries plus exits) that match the filters, ignoring `limit` and `offset`. It is declared in the OpenAPI schema.
- **Out of range:** 422 `invalid_request` with the parameter in `details`, like the rest of the inventory.
- **Offset pagination:** if an order is recorded between two pages, the next page may repeat a row; the client discards repeats by type and `id`.

### Price alerts (`GET /api/v1/inventory/price-alerts`)

For Purchasing (Lucía): which products had an anomalous cost, and from which supplier. **Only `admin` and `manager`** (`require_manager_or_admin`, like the `/reporting` reads); any other role gets 403 `forbidden`. It is a read outside the Milestone 5 briefing and does not change stock.

- **Source:** the `ingredient_price_variance_detected` events in `telemetry_events`, the same ones the weekly report counts (`price_alert_events_count`), so both numbers always agree. The rule (more than 10 % away from the 90-day average of the same product and supplier, with at least 3 entries) is applied by the backoffice when an entry is recorded, which also shows the warning in the form.
- **Parameters:** `environment` (required: `development`, `staging` or `production`; the backoffice sends its own, so test data never mixes with real data), `days` (7, 30 or 90; 30 by default), `country` (`CO` or `US`, optional) and `direction` (`up` by default, like the KPI; `down` or `all`). Anything else, 422.
- **Response:** a list of `PriceAlertRead`, newest first: the entry (`order_id`, `timestamp`), location, country and currency, the product (id, name, SKU, unit), the supplier (directory id and the name written on the entry), the cost, the 90-day average, the variance (positive when it rose) and the number of entries in the average. The names come from a `LEFT JOIN` to `ingredients` and `ingredient_entries`: if the row no longer exists, the alert still appears, with `null` names. An event whose tags are not valid is skipped and logged (`api.inventory`).
- **One query, no cache:** an alert must show as soon as the entry is recorded. With 90 days at most there is no pagination. The `tags` reads (`tags["variance_pct"].as_float()`) become `->>` in PostgreSQL and `json_extract` in SQLite, with `sqlmodel` only.

**Location and country.** Each order looks up its `location_id` in the [location catalogue](#location-catalogue-get-apiv1locations): a location only records ingredients from its own country (1–9 Colombia, 10–14 Florida). Otherwise, 422 `location_country_mismatch` (or `unknown_location` if the location is missing from the catalogue) with the error on the `location_id` field, and nothing is written; without the `locations` table, 503 `locations_unavailable`. On an exit, the location is checked before the stock. Orders recorded before this rule are not rewritten.

```json
{"error": {"code": "location_country_mismatch", "message": "Miami Hialeah es un local de US y «Falda de ternera» es un ingrediente de CO. Elige un ingrediente de US u otro local.", "details": [{"field": "location_id", "message": "Miami Hialeah solo registra ingredientes de US."}]}}
```

An exit that would leave **the stock of its location** negative is rejected **before anything is written**, even if other locations have stock. The message is in Spanish, like the rest of the API, and names the location:

```json
{"error": {"code": "insufficient_stock", "message": "Stock insuficiente para el ingrediente 'Falda de ternera' en Medellín Laureles. Disponible: 0, solicitado: 3."}}
```

The exit locks the ingredient row (`SELECT ... FOR UPDATE`) while it calculates stock, so two simultaneous exits cannot spend the same stock. There are no routes to edit or delete ingredients or orders: a `PUT`, `PATCH` or `DELETE` on them answers 405, which is the rejection measured by the `direct_stock_edit_rejected` metric (the backoffice triggers it with the "Ajustar stock" action).

### Stock and minimums per location

PR 5 (gap B3 of the telemetry plan). The briefing's stock-out KPI counts the times the stock of an ingredient **at a location** fell below **its configured minimum**.

- **`stock_by_location`** in `GET /products` and `GET /products/{id}`: one `LocationStock` per location with orders of that ingredient, ordered by `location_id`: `location_id`, `stock`, `min_quantity` and `min_source`. With `?location_id`, only that location, with stock 0 if it has no orders.
- **Minimum:** the one of the unit (40 kg, 25 litros, 100 unidades; `UNIT_MINIMUMS` in `app/domains/inventory/thresholds.py`), `min_source: "unit"`, unless the location configured another one in `stock_thresholds`, `min_source: "configured"`. The table only holds those exceptions, so a new ingredient has a minimum from day one.
- **Exit response:** `POST /orders/outbound` returns `IngredientExitCreated`: the exit plus `location_stock_before`, `location_stock_after`, `min_quantity` and `min_source`, read with the ingredient row locked. The backoffice knows whether the exit crossed the minimum without another request. The history (`GET /orders`) keeps the briefing's shape.
- **Negative stock from before:** while the rule compared with the total, an exit could use another location's stock. Those orders stay as they are, and `stock_by_location` shows the negative value.
- **Migration:** only [`migrations/008_stock_thresholds.sql`](./migrations/008_stock_thresholds.sql) creates the table, with its foreign keys to `ingredients` and `locations` and RLS like 004; the model has its own registry and `init_db` does not create it. **Run it in the Supabase SQL Editor before starting the API with this code:** without the table, `GET /products` and exits answer 503 `stock_thresholds_unavailable` and the log (`api.inventory`) asks for the migration. It is idempotent.
- **Queries:** the list is three queries (four with `location_id`): the total, the stock per location and the configured minimums, whatever the number of ingredients and orders.
- **Changing a minimum:** `PUT /api/v1/inventory/products/{id}/minimums/{location_id}` with `{"min_quantity": 60}` (> 0, in the ingredient's unit) sets it; `DELETE` on the same route removes it, so the unit's applies again (if there was none, nothing changes). Both answer 200 with that location's `LocationStock` and clear the inventory cache. The row keeps who changed it last (`updated_by`), which no response returns. 404 if the ingredient does not exist; 422 if the location is out of range or from another country.

### Who can move the stock of a location

PR 5, decisions D4 and D5 (gap B10 of the telemetry plan). The check runs before reading the database, so a 403 says nothing about the ingredient or the stock.

| Action | `admin` | `manager` | `user` |
|---|---|---|---|
| Record an entry or an exit (`POST /orders/inbound`, `/orders/outbound`) | Any location | Only their own | Only their own |
| Set or remove a minimum (`PUT`/`DELETE /products/{id}/minimums/{location_id}`) | Any location | Only their own | Never (403 `forbidden`) |
| Read products, orders and stock | Yes | Yes | Yes |

- **Another location:** 403 `location_not_allowed`, with the error on `location_id`: "Tu cuenta solo puede trabajar con el local 2."
- **No location assigned:** 403 `location_not_assigned`, which asks the person to request one from an administrator. Sign-up is open, so a new account cannot move stock until an admin gives it a location.

### Queries without N+1

The API only uses `sqlmodel` (`select`, `func`, `col`, `union_all`…), with no direct SQLAlchemy. `GET /products` is three queries (the ingredients with two subqueries that add up entries and exits for the total, the stock per location and the configured minimums; one more with `location_id`, to read its country) and `GET /orders` is two, with or without filters and pages: the page (a `UNION ALL` of entries and exits, each with a `join` to the ingredient) and the total for `X-Total-Count`, whatever the number of rows. `tests/inventory/test_queries.py` checks this by counting the SQL statements.

### Read cache

`GET /products` and `GET /orders` are served from an in-memory cache (`inventory/cache.py`, on top of `core/cache.py`). The already serialized JSON is stored and the response carries the `X-Cache: HIT` or `MISS` header; the contract does not change.

| Endpoint | TTL | Why |
|---|---|---|
| `GET /products` (one entry per country and location filter) | 60 s | It is the most frequent read and each one is a round trip to Supabase (~100 ms) |
| `GET /orders` (one entry per combination of filters and page, with its total) | 5 min | With ~21,000 orders the full list takes ~1.3 s; it is for reference and decides nothing |

- **Bounded size:** `q` is free text, so the order cache keeps at most 256 entries (`TTLCache(max_entries=...)`); when full, it drops expired entries first and then the oldest. `q` is stored trimmed, lowercased and without accents, so `Plátano`, `platano` and ` PLATANO ` share an entry.

**Accents without extensions:** the search strips accents from `q` in Python (`fold_text` in `schemas.py`) and compares it with the name and SKU passed through `lower()` and nested `replace()` calls in SQL (`ACCENT_FOLDS` in `service.py`: á, é, í, ó, ú, ü, ñ, ç and their variants, lowercase and uppercase). It needs no `unaccent` extension or migration, and behaves the same in Supabase and in the SQLite used by the tests.

- **Invalidation:** every committed write (`POST /products`, `/orders/inbound` and `/orders/outbound`) clears both, every page included, right after the `commit`. A rejected exit does not touch it. A read that started before a write does not store its result.
- **What it does not see:** writes from other processes (scripts, the Supabase dashboard) or other workers. Those only show up when the TTL expires. With a single uvicorn process, as now, there are no other cases.
- **The stock of an exit never comes from the cache:** it is recalculated in the database with a lock, so a stale stock on screen cannot drive it negative.
- **No per-user data:** both responses are the same for any authenticated user and the token is checked before reading the cache.

### Seed

`uv run --env-file .env seed-inventory` loads the briefing seed data into Supabase:

- the 6 ingredients in the table;
- 4 entries: Falda de ternera 50 and 30 kg (Carnes del Valle S.A.), Costilla de cerdo 40 kg (MiamiMeat Co.) and Chimichurri 20 litres (Salsas Artesanales Ltda.);
- 3 exits: Falda de ternera 25 kg consumption and 3 kg waste, and Costilla de cerdo 8 kg consumption.

Resulting stock: Falda de ternera 52, Costilla de cerdo 32, Chimichurri 20 and the rest 0.

- Orders carry the UUID of the oldest active administrator in TinyDB: run `uv run create-admin` first.
- It creates the tables if they don't exist, validates the data with the API schemas and inserts everything in a single transaction.
- It is idempotent: if there are already ingredients, it inserts nothing.
- `location_id` is 1 (Medellín Centro) for Colombian ingredients and 10 (Miami Doral) for US ones, per the location catalogue.
- The API does not seed inventory on startup.

## Location catalogue (`GET /api/v1/locations`)

Brasaland's 14 locations, in the `locations` table. The `id` is the `location_id` (1–14) used by inventory orders and telemetry; each location has its branch from the incident manager briefing (`code` and `name`), its city, its country and its currency.

| `id` | Locations | `country` | `currency` |
|---|---|---|---|
| 1–9 | Medellín Centro, Laureles, Envigado, Bello and Itagüí; Bogotá Chapinero and Usaquén; Cali Granada; Barranquilla Norte | `CO` | `COP` |
| 10–14 | Miami Doral, Hialeah and Kendall; Orlando International Drive; Fort Lauderdale | `US` | `USD` |

- **Migration:** only [`migrations/004_locations.sql`](./migrations/004_locations.sql) creates and fills the table, with RLS like 002 and 003; the model has its own registry and `init_db` does not create it. It is idempotent: running it again leaves the 14 rows as they are in the script. Run it once in the Supabase SQL Editor.
- **Endpoint:** `GET /api/v1/locations` requires a token and returns the list ordered by `id` (`id`, `code`, `name`, `city`, `country`, `currency`). It is cached for 10 minutes (`X-Cache`). Without the table it answers 503 `locations_unavailable` and the log (`api.locations`) asks for the migration.
- **No foreign key:** orders store only the integer (inventory rule 5).
- The codes are exactly the incident manager `branch` values without `central`; a test checks it, and the tests create the table with the migration's own rows.

## Authentication: `auth`, `users` and `profiles`

No route that exposes or changes sensitive data may respond without a valid session (ticket AUTH-01). The API is **stateless**: there are no server sessions and no cookies. Sign-in returns a JWT, and every protected request sends it in the `Authorization: Bearer <token>` header.

### Models

- **`User`** stores credentials only: `id` (UUID4), `email` (unique, lowercase), `hashed_password` (bcrypt), `is_active`, `role`, `location_id`, `pending_approval`, `extra_countries` (PR 10) and `created_at`. The hash never appears in a response.
- **`role`** only accepts `admin`, `manager` or `user`. Sign-up always creates `user`, inactive and pending approval (PR 7b).
- **`Profile`** stores the display name and contact details: `id`, `user_id`, `name`, `phone` and `address`. It is created with the user and deleted with them. Responses only carry `name`, `phone` and `address` (`ProfileRead`): `id` is internal and the caller already knows `user_id` (see [`docs/serialization-audit.md`](../../docs/serialization-audit.md)).
- **Password:** from 8 characters to 72 bytes (the bcrypt limit). It is hashed with libpass (`from passlib.hash import bcrypt`); plain text is never stored or compared.
- **Other modules** reference a user by their `id`, under the name `user_uuid`. Users and profiles are not copied to other databases.

### Token

- Signed with HS256 (`python-jose`) using `SECRET_KEY`. It expires after `ACCESS_TOKEN_EXPIRE_MINUTES` minutes.
- It only carries `sub` (the user's `id`), `iat` and `exp`. The role is read from the database on every request, so a role change or a deactivation applies without waiting for the token to expire.

### Endpoints

| Endpoint | Access | Success | Errors |
|---|---|---|---|
| `POST /api/v1/auth/login` | Public | 200 `{access_token, token_type: "bearer"}` | 401 `invalid_credentials`, 403 `pending_approval` or `inactive_user`, 415, 422 |
| `GET /api/v1/auth/me` | Token | 200 with `id`, `email`, `role`, `location_id` (or `null`) and `profile` (`name`, `phone`, `address`, or `null`) | 401, 403 |
| `POST /api/v1/users` | Public (sign-up) | 201 `{id, message}`: no email, credentials or profile. The account is inactive and pending approval | 409 `duplicate_email`, 422 (also if `role` or `is_active` is sent) |
| `GET /api/v1/users` | Admin only | 200 with the list, each account with `pending_approval` and its profile `name` | 401, 403 |
| `GET /api/v1/users/{id}` | Own account or admin | 200 | 401, 403, 404 `user_not_found` |
| `PUT /api/v1/users/{id}` | Own account or admin. `role`, `is_active` and `location_id` (1–14, or `null` to remove it), admin only. `is_active: true` on a pending account approves it | 200 | 401, 403 (also if an admin deactivates themselves or removes their own admin role), 404, 409, 422 |
| `DELETE /api/v1/users/{id}` | Own account or admin. On a pending account, it rejects it | 200 with the deleted user (also deletes their profile) | 401, 403 (also if an admin deletes their own account), 404 |
| `GET /api/v1/profiles/me` | Token | 200 `{name, phone, address}` | 401, 404 `profile_not_found` |
| `PUT /api/v1/profiles/me` | Token (own profile only) | 200 `{name, phone, address}` | 401, 404, 422 |
| `GET /api/v1/profiles/{user_id}` | Own profile or admin | 200 `{name, phone, address}` | 401, 403 `forbidden`, 404 (admin only) |
| `PUT /api/v1/profiles/{user_id}` | Profile owner only, even for an admin | 200 `{name, phone, address}` | 401, 403 `forbidden`, 404, 422 |

- **Sign-in:** accepts JSON `{"email", "password"}` and also the `username`/`password` form sent by the **Authorize** button in `/docs` (`username` is the email). If the email does not exist or the password is wrong, the response is the same, and bcrypt runs in both cases so that response times do not reveal which emails are registered.
- **`PUT`:** changes only the fields sent. In profiles, `null` clears a field.
- **403 between users:** a non-admin user gets 403 when accessing another account, whether or not that ID exists, so that existing IDs are not revealed.
- **First administrator:** `uv run create-admin` asks for the email and the password (without showing it) and creates the admin. If the email already exists, it makes that user an admin and reactivates them without changing their password. After that, an admin changes roles with `PUT /users/{id}`.
- **Location of each account** (PR 5, gap B10 of the telemetry plan): `location_id` (1–14) sits next to the role because it is a permission. Managers and users only record inventory orders for their own location, and without one they record none; a new account has none. An admin assigns it with `PUT /users/{id}` (`{"location_id": 3}`, or `null` to remove it) or from the console with `uv run set-location ana@brasaland.com 3` (`ninguno` removes it). It does not change the role or the password. See [Who can move the stock of a location](#who-can-move-the-stock-of-a-location).

### Sign-up with approval (PR 7b)

`POST /users` stays public (AUTH-01 and AUTH-02 require it), but it no longer gives access: the account is born inactive and with `pending_approval: true` (decisions D4–D5b in `memory-bank/progress.md`).

- **Sign-in while pending:** 403 `pending_approval`, "Tu cuenta está pendiente de aprobación.", both on `POST /auth/login` and on any request with an earlier token. A deactivated account keeps 403 `inactive_user`.
- **Approve:** `PUT /users/{id}` with `{"is_active": true}` (usually with `role` and `location_id`) clears the mark. The person who signed up gets an email with their role, their location and the link to `<FRONTEND_URL>/login`.
- **Reject:** `DELETE /users/{id}` of a pending account deletes it and emails "Tu solicitud de acceso a Brasaland no fue aprobada, ponte en contacto con un administrador."
- **Notice to the admins:** each sign-up emails every active admin with the name and email of the new account and a link to `<FRONTEND_URL>/cuentas?estado=pendiente`. The email has no one-click approve or reject actions: that would be a token able to activate accounts. The backoffice also shows admins the number of pending accounts.
- **Emails** (`app/domains/users/emails.py`) go out with `send_safely` after responding: a provider failure only goes to the log and never blocks the sign-up, the approval or the rejection. Without `RESEND_API_KEY`, nothing is sent.
- **An admin cannot lock themselves out:** they cannot deactivate their own account, remove their own `admin` role or delete their account (403 `forbidden`), so there is always someone who can administer.
- **Accounts stored before PR 7b** do not have the field and count as approved. `uv run create-admin` creates active accounts.

### Permissions by country (PR 10)

Brasaland operates in Colombia (`CO`) and Florida (`US`). The country of an account is the one of its location, so approving requires a location, and an active account that is not an admin cannot be left without one: `PUT /users/{id}` answers 422 `invalid_request` with the `location_id` field ("Para aprobar una cuenta, asígnale un local." or "Una cuenta que no es de admin necesita un local: su país sale de él."), and `uv run set-location <email> ninguno` refuses too. Deactivating an account without a location is allowed.

- **Visible countries:** an admin, both; a manager, the one of their location plus `extra_countries`, which only an admin sets and only for a manager (it is emptied if the account stops being a manager); a user, the one of their location. `GET /auth/me` returns them in `countries` (and `extra_countries`). `get_visible_countries` (`app/domains/auth/dependencies.py`) computes them from the location catalogue.
- **What each domain filters:** ingredients, orders and price alerts; locations (`GET /locations`); suppliers, their rate history and their writes; purchases; the incident manager (by branch); and the weekly report. Lists without a requested country only bring the visible countries.
- **Another country:** a country, location, ingredient, supplier, branch or incident of another country answers 403 `country_not_allowed`, "Estás intentando ver información no correspondiente a tu región" (D2). An ID that does not exist is still 404. `central` is only for admins, to see and to register (403 `forbidden`, D1). An account without a location gets 403 `country_not_assigned` on the lists filtered by country.
- **Caches:** the inventory one has the country in its key; the location and weekly report ones store the full response and filter it after reading it. No account gets data from another country out of a cache.
- **Formats:** `CO`/`US` everywhere except the supplier directory, which keeps `"Colombia"`/`"USA"` from its briefing; `app/core/countries.py` translates them. Purchases receive the countries through `request.state` (`remember_visible_countries` in `app/main.py`), so that `procurement` does not import `auth`.

Divergences from each briefing: [`docs/BRIEFING_DIVERGENCES.md`](../../docs/BRIEFING_DIVERGENCES.md#permisos-por-país-pr-10).

### Password reset and change

Ticket AUTH-03. Emails are sent with [Resend](https://resend.com), chosen over SendGrid because its free plan does not expire and it lets you complete the flow without your own domain. The full reasons are in `docs/BRIEFING_DIVERGENCES.md`.

| Endpoint | Access | Success | Errors |
|---|---|---|---|
| `POST /api/v1/auth/forgot-password` | Public | Always 200, with the same message | 422 if the email is not valid |
| `POST /api/v1/auth/reset-password/validate` | Public | 200 if the link works (it is not consumed) | 400 `invalid_reset_token`, `reset_token_expired` or `reset_token_used`; 422 |
| `POST /api/v1/auth/reset-password` | Public | 200 | 400 (same codes); 422 if the new password breaks the rules |
| `POST /api/v1/auth/change-password` | Token | 200 with a new access token | 400 `invalid_current_password`, 401, 422 |

- **`forgot-password`** takes `{email}`. If the email belongs to an active account, it creates a `<FRONTEND_URL>/reset-password?token=...` link and sends it **after responding** (`BackgroundTasks`). That way the response, and its timing, are the same whether or not the account exists. If the provider fails, it only goes to the log, without recipient or link. At most **3 links per account per hour** are sent; the rest are silently ignored.
- **Link token:** a JWT signed with `SECRET_KEY`, with `sub`, `jti`, `iat`, `exp` and `purpose: "password_reset"`. It expires after `PASSWORD_RESET_EXPIRE_MINUTES` minutes. Its `jti` has a row in `password_resets`: once used, it is marked and stops working. Using a link also voids the user's other pending links. A reset token does not work as a session, and a session token does not work as a reset token.
- **Inputs:** `reset-password` takes `{token, new_password}` and `change-password` takes `{current_password, new_password}`. The new password follows the same rules as sign-up.
- **Sessions:** resetting or changing the password (including through `PUT /users/{id}`) stores `password_changed_at`, and access tokens issued before it get 401 `session_revoked`. `change-password` returns a new token to stay in the current session; `PUT /users/{id}` doesn't, so whoever changes their own password there logs in again. Both void pending reset links. `iat` is in seconds, so a token issued in the same second as the change remains valid.
- **Email:** HTML with inline styles, a single column of at most 600 px and a large button (readable on mobile), plus a plain-text version.
- **Trying it without your own domain:** register a user with your Resend account's email, add `RESEND_API_KEY` to `.env` and call `forgot-password` with that email.

### Try it in `/docs`

1. `POST /api/v1/users` with `{"email": "...", "password": "..."}`. The account waits for approval: an admin activates it with `PUT /api/v1/users/{id}` and `{"is_active": true}` (or from `/cuentas` in the backoffice). For the first admin, use `uv run create-admin`.
2. **Authorize** button: type the email in `username`, and the password. You can also call `POST /api/v1/auth/login` and copy the `access_token`.
3. Call `GET /api/v1/auth/me`: it responds with your email, role and profile. Without a token it responds 401.

## `GET /health`

Returns `{"status": "ok"}` (`HealthResponse`). It is outside `/api/v1` and has no authentication.

## Telemetry receiver (`POST /telemetry/events`)

Receiver of the storage phase ([telemetry plan](../../docs/telemetry/telemetry-plan.md), section 14). The backoffice sends its events in batches; the receiver validates **each event on its own**, stores the valid ones in the Supabase `telemetry_events` table with a single statement and answers what it stored and what it rejected. An invalid event does not fail the batch. The URL and the batch format are those of the capture phase: the backoffice did not change.

- **Route:** outside `/api/v1` and **public**, like `/health`. Telemetry is a separate entry point, not a versioned business resource, and `navigator.sendBeacon` cannot send `Authorization`.
- **Body:** `{"events": [...]}`, read loosely: each element arrives unvalidated and any other key is ignored. If the body is not a JSON object with an `events` list, it answers `422 invalid_request`; with more than 100 events, `422 too_many_events`.
- **Per-event validation:**
  1. the envelope, with `TelemetryEvent.model_validate` (the capture-phase model, unchanged): `eventId`, `timestamp` (ISO 8601 in UTC with milliseconds), `sessionId`, `userId`, `event_type`, `schemaVersion`, `requestId`, `properties`, `source` and `environment`, with no extra fields;
  2. `properties`, against the catalog generated from `docs/telemetry/event-schemas.json` (`app/domains/telemetry/catalog.py`): the `event_type` must exist, the required keys must be present, no key may fall outside the allowlist and every value must follow the rules of its property (type, `enum`, minimums and maximums, pattern and length; in arrays and objects, those of each item too). The catalog carries those rules already resolved, and the generator fails if the schema uses a keyword the receiver cannot check. Values PostgreSQL cannot store (NaN, infinities, the NUL character) are rejected too.
- **Storage:** `INSERT … VALUES (…), (…) ON CONFLICT (id) DO NOTHING`, one statement per batch in one transaction. The row `id` is the `eventId`, so a retry or a repeated `sendBeacon` does not create another row. Each event becomes a row as section 14.2 of the plan says: `service` comes from `source` (`browser` → `backoffice`), `level`, `value` and `message` come from the catalog, and `tags` is `properties` plus `session_id`, `user_id`, `request_id`, `schema_version` and `environment`.
- **Content type:** `application/json` (`fetch`) or `text/plain` (`sendBeacon`, which cannot send JSON to another origin without a CORS preflight). Both are read as JSON.
- **Response:** `200 {"received": N, "stored": M, "rejected": R}`, with `N = M + R`, even if every event is rejected. Repeated events count as `stored`, because they are already stored. If the database cannot store the batch (down, or the table is missing), `503 telemetry_storage_unavailable` and nothing is stored: the backoffice retries 5xx. A body over 256 KB, `413 batch_too_large`.
- **Log:** one line per batch in the `api.telemetry` logger, with the received, stored, repeated and rejected counts, the stored types and, for each rejection (up to 10), its position, type and the field that failed. **It never copies values**: key names that do not look like an identifier are hidden.

  ```
  WARNING:  api.telemetry - Lote de telemetría: 3 recibidos, 2 guardados (1 repetidos), 1 rechazados | page_viewed, login_failed | rechazos: events[2] login_failed: properties.email: fuera del allowlist
  ```

- **Catalog:** after changing `event-schemas.json`, `uv run telemetry-catalog` regenerates `catalog.py`. A test fails if they do not match.
- **CORS:** the browser calls this endpoint directly, not through the BFF. That is why it is the only route with CORS (`app/core/cors.py`): it only allows `POST` from the `FRONTEND_URL` origin.

### `telemetry_events` table (storage phase)

Events are stored in the Supabase `telemetry_events` table ([telemetry plan](../../docs/telemetry/telemetry-plan.md), section 14): eight columns (`id`, `timestamp`, `service`, `event_type`, `level`, `value`, `message` and `tags` as JSONB), indexes on `timestamp` and `event_type` and a GIN index on `tags`.

- **Only the migration creates it.** Run [`migrations/002_telemetry_events.sql`](./migrations/002_telemetry_events.sql) once in the Supabase SQL Editor. It is idempotent. The API does not create this table at startup: its model (`app/domains/telemetry/models.py`) has its own registry, outside the `init_db` `create_all`, so the table can never exist without the GIN index, the trigger or RLS.
- **Insert only.** The API never updates or deletes events, and in the database a trigger rejects any `UPDATE`, `DELETE` or `TRUNCATE`. Exceptional purges (retention, right to erasure) are done by hand, as the migration itself explains.
- **No access from the Supabase REST API.** RLS is enabled with no policies, and the `anon` and `authenticated` roles have no privileges. The API connects as `postgres`, which is not subject to RLS.

## Telemetry technical report (`POST /telemetry/report`)

Operational metrics computed over `telemetry_events` for the engineering team ([telemetry plan](../../docs/telemetry/telemetry-plan.md), section 16). Since ticket #DEV-55 it is an **asynchronous task**: the API validates and resolves the period (`app/domains/telemetry/report.py`), enqueues the `telemetry.report` task in Redis and answers `202 {"task_id"}` right away, with a `Location: /tasks/{task_id}` header. The [`services/tasks`](../tasks/README.md) worker calls the functions of [`services/telemetry/analysis.py`](../telemetry/README.md), which load only that window in SQL and aggregate with Pandas. The report is read from `GET /tasks/{task_id}`. It is `POST`, not `GET` as before, because it creates work.

- **Access:** outside `/api/v1`, like the receiver, but **admins only**: 401 without a token and 403 with another role. The backoffice requests it through a dedicated route of its proxy.
- **Period:** optional JSON body with `start_date` and `end_date` (unknown keys → 422), in ISO 8601 (`2026-11-14` = 00:00 UTC; `2026-11-14T08:00:00Z`; no offset = UTC). Without dates, the last 7 days until now; only `end_date`, the 7 days before it; only `start_date`, until now. Start inclusive, end exclusive. Dates are validated before enqueueing, with 422 errors: `invalid_date`, `invalid_period` (start not before end) and `period_too_long` (more than 90 days).
- **Queue message:** references only, `{"start", "end", "requested_by"}` (two ISO 8601 UTC dates and the requester's id).
- **Result (`TelemetryReport`, in the `result` of `GET /tasks/{task_id}` on `success`):**

  ```json
  {
    "period": {"from": "2026-11-13T14:19:36Z", "to": "2026-11-20T14:19:36Z"},
    "metrics": {
      "events_per_day": [{"date": "2026-11-19", "total": 41, "info": 37, "warn": 4, "error": 0}],
      "error_rate_by_type": [{"date": "2026-11-19", "event_type": "api_error_returned", "level": "warn", "count": 2, "rate": 0.0488}],
      "api_latency_by_route": [{"date": "2026-11-19", "method": "GET", "route": "/api/v1/inventory/orders", "samples": 3, "avg_ms": 2381.9, "max_ms": 3410.3}],
      "auth_failure_rate": [{"date": "2026-11-19", "attempts": 2, "failed": 1, "failure_rate": 0.5}]
    }
  }
  ```

  `events_per_day` includes every day of the period, with zeros when there were no events. Rates are fractions from 0 to 1.
- **Deduplication (acts as the cache):** the same request (`2026-11-14` and `2026-11-14T00:00:00Z` are the same; without dates, the key is `now`) returns the same `task_id` while its task is queued or running and for 60 s after it succeeds, so the first poll already carries the report. After a failure, or once those 60 s pass, a new task is enqueued. The registry lives in Redis, shared across processes. There is no in-memory cache or `X-Cache` header any more.
- **Failures:** if Redis does not answer or `REDIS_URL` is missing, `503 task_queue_unavailable` and an error line in `api.telemetry`. Database failures are handled by the worker (retries and the Dead Letter Queue).

## Task queue (`GET /tasks/{task_id}`)

State of an enqueued task (ticket #DEV-55). The API is only the producer: it enqueues by name with `send_task` (the [`services/tasks`](../tasks/README.md) package, its configuration only) and reads the state from the Redis result backend; it never runs tasks.

- **Response (`TaskStatus`):** `{"task_id", "status", "result"}`. `status` is `pending` (queued, also while waiting for a retry), `started`, `success` or `failure`. `result` is the result on `success`, `{"error": "<type>: <first line>"}` on `failure` (no SQL or traceback; the full error is in the worker log and in `ops.task_dead_letters`) and `null` otherwise.
- **Access:** a token is required. Only whoever enqueued the task or an admin; for anyone else, and for an unknown or expired id (24 h), `404 task_not_found`, without revealing whether it exists.
- **Redis registry:** on enqueue, `brasaland:tasks:owner:{task_id}` (owner) and, with deduplication, `brasaland:tasks:dedupe:{task}:{key}`, both for 24 h like the results.
- **`REDIS_URL`:** optional at startup. Without it, the API warns in the log and these routes answer `503 task_queue_unavailable`; everything else works. With it, startup opens the Redis connections so the first `202` does not wait to connect (if Redis does not answer, it only warns).

## `reporting` schema (business performance pipeline)

Sink of the pipeline that produces the "Reporte Semanal de Costo y Merma por Local" (weekly cost and waste report per location; [design](../../data/pipelines/PIPELINE_DESIGN.md), in Spanish). Only [`migrations/005_reporting.sql`](./migrations/005_reporting.sql) creates it, and it requires 002 and 004:

- **`reporting.weekly_location_performance`:** the briefing's table, unchanged, with its `unique (location_id, week_start)` for the upsert.
- **`reporting.pipeline_runs`:** the run log, with a partial unique index that prevents two active runs of the same pipeline.
- **`reporting_pipeline` role:** the pipeline connects with it, not with `postgres`. It reads `telemetry_events` and `locations` (through a read-only RLS policy) and can only read, insert and update in `reporting.*`. The migration creates it without login; the password is set by hand and never goes in the repository.
- **Closed to the Supabase REST API:** RLS enabled and no privileges for `anon` or `authenticated`, like the other tables.
- **Endpoints:** `GET /reporting/weekly-location-performance`, `GET /reporting/pipeline-runs/latest` and `POST /reporting/pipeline-runs`, outside `/api/v1`, in the [`services/reporting`](../reporting/README.md) package mounted in `app/main.py`. Triggering needs `PREFECT_API_URL` (in Docker, the `prefect-server` service); the API never imports Prefect.

**How to run it:**

1. Supabase → SQL Editor → paste the migration and run it. It is idempotent. Its three final queries show RLS enabled on both tables, the role's privileges and no rows for `anon` or `authenticated`.
2. In a separate query, not saved as a snippet: `ALTER ROLE reporting_pipeline WITH LOGIN PASSWORD '<password>';`.
3. The pipeline's connection string is the Session pooler one with that user: `postgresql://reporting_pipeline.<ref>:<password>@aws-<n>-<region>.pooler.supabase.com:5432/postgres`. It goes in `REPORTING_DATABASE_URL` or in the Prefect `Secret` block `brasaland-reporting-db`.

## `ops` schema (nightly telemetry script)

Record of the nightly script's executions (ticket #DEV-53): it exports the previous day's telemetry to CSV and launches the business performance pipeline. Only [`migrations/006_job_runs.sql`](./migrations/006_job_runs.sql) creates it, and it requires 002. The API does not use it.

- **`ops.job_runs`:** one row per execution, with `job_name`, `target_date`, `status` (`pending`, `processing`, `completed` or `failed`), `started_at`, `finished_at`, `error_message` and `created_at`. Constraints make every status carry its data: `processing` with `started_at`, `completed` and `failed` with `finished_at`, and `failed` with its message.
- **The lock is the status:** a partial unique index prevents two rows of the same job in `processing`, with no separate lock table or column. The `(job_name, target_date)` index serves the idempotency check.
- **Not `reporting.pipeline_runs`:** `job_runs` records orchestration (export, trigger, lock and idempotency); the pipeline still records its ETL in `pipeline_runs`.
- **`nightly_jobs` role:** the script connects with it. It reads `telemetry_events` (with a read-only RLS policy) and can only read, insert and update `ops.job_runs`, without `DELETE`. The migration creates it without login; the password is set by hand and never goes in the repository.
- **Closed to the Supabase REST API:** RLS enabled and no privileges for `anon` or `authenticated`, like the rest.

**How to run it:**

1. Supabase → SQL Editor → paste the migration and run it. It is idempotent. Its three final queries show RLS enabled on `ops.job_runs`, the role's privileges and no rows for `anon` or `authenticated`.
2. In a separate query, not saved as a snippet: `ALTER ROLE nightly_jobs WITH LOGIN PASSWORD '<password>';`.
3. The script's connection string is the Session pooler one with that user: `postgresql://nightly_jobs.<ref>:<password>@aws-<n>-<region>.pooler.supabase.com:5432/postgres`. It goes in `JOBS_DATABASE_URL`.

## Timing log

`app/core/timing.py` writes one line per request to the `api.timing` logger, with the method, the path (without the query string), the status, the duration inside the API and the request id:

```
INFO:     api.timing - GET /api/v1/inventory/products → 200 | 98.6ms | 0f8e7d6c-5b4a-4392-8170-6e5d4c3b2a19
```

**Request id:** the backoffice sends a UUID in `X-Request-Id` with every call, and the BFF forwards it. The middleware uses it if it is a valid UUID; if it is missing or invalid, it creates one. It also returns it in the response's `X-Request-Id` header. It is the `requestId` of the telemetry events: with it, a browser event can be joined with the log line of the same request.

It is used to choose, with data, which endpoints deserve a cache. Unhandled errors are logged too, as 500. With `--no-access-log`, uvicorn leaves only these lines.

## Errors

Every error responds with the format `{"error": {"code": "...", "message": "..."}}`. The `code` is stable so that a program can read it, and the `message` is in Spanish so it can be shown to the user. Validation errors, and business rules that depend on one field (such as `location_country_mismatch` in the inventory), add `details`, a list of `{"field", "message"}` that says which field failed and why.

| Case | HTTP | `code` |
|---|---|---|
| The `file` field was not sent | 400 | `missing_file` |
| The file has no `.csv` extension | 415 | `unsupported_file_type` |
| The file is empty | 400 | `empty_file` |
| It exceeds 5 MB | 413 | `file_too_large` |
| It is not UTF-8 | 422 | `invalid_encoding` |
| Missing columns; the message says which | 422 | `missing_columns` |
| Malformed CSV (e.g. an unclosed quote); the message gives the line | 422 | `malformed_csv` |
| It only has the header | 422 | `no_records` |
| Export with no previous analysis | 404 | `no_analysis` |
| Supplier does not exist | 404 | `supplier_not_found` |
| A supplier with that name already exists | 409 | `duplicate_supplier` |
| The access token is missing | 401 | `not_authenticated` |
| Malformed token, signed with another key, or for a deleted user | 401 | `invalid_token` |
| Expired token | 401 | `token_expired` |
| Token issued before the last password change | 401 | `session_revoked` |
| Password reset link not valid, expired or already used | 400 | `invalid_reset_token`, `reset_token_expired`, `reset_token_used` |
| Wrong current password in `change-password` | 400 | `invalid_current_password` |
| Wrong email or password at sign-in | 401 | `invalid_credentials` |
| Deactivated account | 403 | `inactive_user` |
| Access to another account, or an admin-only operation | 403 | `forbidden` |
| User does not exist (only an admin sees this) | 404 | `user_not_found` |
| The account has no profile | 404 | `profile_not_found` |
| A user with that email already exists | 409 | `duplicate_email` |
| Sign-in body is neither JSON nor a form | 415 | `unsupported_media_type` |
| Incident does not exist | 404 | `incident_not_found` |
| Status change the lifecycle does not allow | 400 | `invalid_transition` |
| Malformed request or data that does not match the model | 422 (400 in the incident manager) | `invalid_request` (with `details`) |
| Unexpected server error | 500 | `internal_error`, with a generic message; the details only go to the log |

401 responses include the `WWW-Authenticate: Bearer` header.

The incident file type is validated by extension, not by `Content-Type`, because Windows sends CSV files as `application/vnd.ms-excel`.

422 example:

```json
{
  "error": {
    "code": "invalid_request",
    "message": "La petición no es válida. Revisa: currency, status.",
    "details": [
      {"field": "currency", "message": "Un proveedor de USA debe usar USD."},
      {"field": "status", "message": "Debe ser uno de estos valores: 'active' o 'suspended'."}
    ]
  }
}
```

### Console commands

`uv run seed`, `uv run create-admin`, `uv run set-location`, `uv run seed-inventory` and `uv run copy-tinydb` write the result to `stdout` and errors to `stderr`, without a traceback, and exit with code 0 on success and 1 on failure (`create-admin` exits with 130 when cancelled with Ctrl+C). `create-admin` and `set-location` detect a TinyDB database that cannot be opened, is not valid JSON (it is left untouched) or cannot be written. The ones that write to Supabase (`seed`, `seed-inventory` and `copy-tinydb`) need `--env-file .env` and detect a missing `DATABASE_URL` and database failures (`seed` and `copy-tinydb` also ask for migration 009 if their tables are missing); for those failures they only show the error type, because the driver message may include the connection host or user.

`create-admin` and `set-location` show the absolute path of the TinyDB file they use, on purpose: only the person operating the server sees it, in their own console, and since `AUTH_DB_PATH` can point anywhere, it is how they confirm which file was changed. The API never returns that path to a client.

## Who uses it

- **`uis/backoffice`:** through its intermediary `app/api/[...path]/route.ts` (BFF pattern), with the server variable `API_BASE_URL=http://localhost:8000/api/v1`. The browser does not call the API directly, so no CORS is needed; the only exception is the telemetry receiver (see [Telemetry receiver](#telemetry-receiver-post-telemetryevents)). The `/incidencias` and `/proveedores` tools use it, and so do the session views (`/login`, `/register`). Since PR 7a the token never reaches the browser: the intermediary stores it in an `httpOnly` cookie and adds it in `Authorization: Bearer` on every forward. The API does not change: it still receives the token in that header.
- **`scripts/incident-report/analyze.py`:** uses the same rules as the API, from `packages/shared`; it does not use HTTP.
- **`scripts/seed_incidents.py`:** loads the historical CSV into the incident manager through the API repository (`IncidentRepository`) on Supabase; it does not use HTTP.

## Differences from the course assignment

The assignments ask for `/services/api`, with routes such as `/api/incidents/...` or `/suppliers`, and loose files (`main.py`, `models.py`, `database.py`, `routes/suppliers.py`, `seed.py`). This service follows the architecture proposal: `services/brasaland-api/`, one folder per domain and `/api/v1/...`. It does so for two reasons:

- it is the agreed contract for the whole backend: one folder per service and a single API version (sections 2.2 and 3.1);
- a second service for each exercise would duplicate environments, ports and rules.

Authentication follows the same pattern: the briefing asks for `/auth`, `/users` and `/profiles`, and here they live under `/api/v1`. Sign-in also accepts a form as well as JSON, and sign-up does not accept `role`.

Inventory (Milestone 5) does too: the assignment asks for `services/database.py`, `models.py`, `schemas.py` and `routers/inventory.py`, and here it is the `app/domains/inventory/` domain, with routes under `/api/v1/inventory`. The SQLModel engine has its own module (`app/core/database.py`) so the auth TinyDB configuration is left untouched.

Suppliers and the incident manager were stored in TinyDB, as their assignments asked, and moved to Supabase in PR 6. The reasons and what changes for each assignment are in [`docs/BRIEFING_DIVERGENCES.md`](../../docs/BRIEFING_DIVERGENCES.md#tinydb-a-supabase-pr-6) (in Spanish).

The assignment's file names are kept inside the `suppliers` domain. From the browser, routes look as in the assignment: the backoffice exposes `/api/suppliers` and `/api/incidents/...`, and its intermediary forwards them to `/api/v1/...`.

Every divergence from the briefings and assignments, with its reasons, is in [`docs/BRIEFING_DIVERGENCES.md`](../../docs/BRIEFING_DIVERGENCES.md).
