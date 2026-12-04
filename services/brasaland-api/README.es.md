# Brasaland API (`services/brasaland-api`)

API central de Brasaland, hecha con FastAPI y organizada por dominios según [`docs/ARCHITECTURE_PROPOSAL.md`](../../docs/ARCHITECTURE_PROPOSAL.md). Implementa estos dominios:

- **`incidents`:** el análisis del CSV de incidentes operativos que usan Operaciones y el backoffice, y el gestor de incidencias centralizado (registro, seguimiento y métricas).
- **`suppliers`:** el directorio de proveedores de Compras, con el historial de tarifas. Se guarda en Supabase (PostgreSQL) con SQLModel, como el gestor de incidencias (PR 6).
- **`procurement`:** las compras consolidadas por proveedor y moneda (PR 6). No tiene tablas: pide las entradas a `inventory` y los nombres a `suppliers`, a través de su `service.py`.
- **`auth`, `users` y `profiles`:** inicio de sesión con JWT, usuarios (solo credenciales) y perfiles (nombre y contacto), guardados en TinyDB (ticket AUTH-01).
- **`inventory`:** ingredientes, entradas de proveedores y salidas por consumo o merma, con el stock calculado a partir de las órdenes. Se guarda en Supabase (PostgreSQL) con SQLModel (Hito 5, ticket BRD-0512).

> _Versión en inglés: [README.md](./README.md)._

## Estado

- **Implementado:** los dominios `incidents`, `suppliers` e `inventory`, la autenticación (`/auth`, `/users`, `/profiles`) y `GET /health`.
- **Inventario (Hito 5, rama `feature/inventory-orm`):** 6 rutas bajo `/api/v1/inventory`, con el stock calculado y sin ninguna forma de editarlo directamente. Ver [Dominio `inventory`](#dominio-inventory).
- **Contraseñas (AUTH-03, rama `feature/password-reset`):** restablecimiento por correo (Resend) y cambio con la sesión iniciada. Ver [Restablecimiento y cambio de contraseña](#restablecimiento-y-cambio-de-contraseña).
- **Gestor de incidencias (rama `feature/incident-manager`):** alta, listado con filtros, detalle, cambio de estado y métricas. Ver [Gestor de incidencias centralizado](#gestor-de-incidencias-centralizado).
- **TinyDB a Supabase (PR 6, rama `feature/tinydb-to-supabase`):** los proveedores y el gestor de incidencias pasan a Supabase (migración 009, copia con `uv run copy-tinydb`), las entradas del inventario se unen al directorio (`supplier_id`), y hay historial de tarifas y compras consolidadas. Ver [Dominio `suppliers`](#dominio-suppliers) y [Copia desde TinyDB](#copia-desde-tinydb-uv-run-copy-tinydb).
- **Telemetría (ramas `feature/telemetry-capture` y `feature/telemetry-storage`):** `POST /telemetry/events` valida cada evento de los lotes del backoffice por separado, guarda los válidos en la tabla `telemetry_events` de Supabase con un solo INSERT por lote y responde `{"received", "stored", "rejected"}`. Ver [Receptor de telemetría](#receptor-de-telemetría-post-telemetryevents).
- **Registro con aprobación y permisos por rol (PR 7b, rama `feature/accounts-approval`):** una cuenta nueva espera a que un admin la apruebe, con correos a los admins y a quien se registró, y las escrituras de proveedores y las compras son de admins y gerentes. Ver [Registro con aprobación](#registro-con-aprobación-pr-7b).
- **Permisos por país (PR 10, rama `feature/country-permissions`):** el país de una cuenta es el de su local. Un admin ve los dos países; un gerente, el suyo y los que le abra un admin; un usuario, el suyo. Ver [Permisos por país](#permisos-por-país-pr-10).
- **Rutas protegidas (AUTH-01):** todas las rutas exigen un token válido salvo `POST /auth/login`, `POST /users` (registro), `POST /auth/forgot-password`, `POST /auth/reset-password`, `POST /auth/reset-password/validate` (las tres de AUTH-03), `GET /health` y `POST /telemetry/events` (receptor de telemetría). Eso incluye las 7 de `incidents` (2 del analizador y 5 del gestor) las 7 de `suppliers`, la de `procurement` y las 9 de `inventory` (las 6 del briefing, `GET /price-alerts` y el `PUT` y el `DELETE` de los mínimos por local), que se protegen al registrar sus routers en `main.py`. Una prueba recorre el esquema OpenAPI y falla si una ruta nueva queda sin proteger por olvido.
- **Almacenamiento:**
  - El último análisis de incidentes se guarda en memoria y se pierde al reiniciar la API.
  - Los proveedores (con su historial de tarifas) y las incidencias del gestor se guardan en **Supabase** con SQLModel desde el PR 6: tablas `suppliers`, `supplier_rate_history`, `incidents` e `incident_seed_log`. Solo las crea [`migrations/009_suppliers_incidents.sql`](./migrations/009_suppliers_incidents.sql), con RLS; sin ella, sus rutas responden 503 (`suppliers_unavailable`, `incidents_unavailable`) y el log pide la migración. Hasta el PR 6 vivían en `storage/brasaland-db.json` (TinyDB), que ya no se usa.
  - Los usuarios, los perfiles y los enlaces de restablecimiento de contraseña (`password_resets`) se guardan en otro archivo TinyDB, `storage/auth-db.json`. Por directiva del briefing, usuarios y perfiles se quedarán en TinyDB también cuando llegue PostgreSQL.
  - Las inserciones en ese archivo calculan el ID del documento leyendo el archivo, así que no chocan con escrituras de otro proceso (por ejemplo, `uv run create-admin` con la API arrancada).
  - En los dominios de TinyDB (autenticación), solo `repository.py` y `database.py` conocen el almacenamiento.
  - El inventario se guarda en **Supabase** (PostgreSQL) con SQLModel: tablas `ingredients`, `ingredient_entries` e `ingredient_exits`. La conexión está en `app/core/database.py` y la API mantiene a la vez las dos conexiones: TinyDB para la autenticación y Supabase para el resto de datos de negocio. Ninguna tabla de usuarios se replica en Supabase: las órdenes y el historial de tarifas solo guardan el UUID de TinyDB.

## Requisitos

- Python 3.11 o superior (probado con 3.12).
- [uv](https://docs.astral.sh/uv/) para instalar y ejecutar. En Windows: `winget install --id astral-sh.uv -e`. Después de instalarlo, abre una terminal nueva para que el PATH lo incluya.

## Instalación y ejecución

Desde esta carpeta:

```bash
uv sync --extra dev                                 # crea .venv e instala lo fijado en uv.lock
cp .env.example .env                                # y rellena SECRET_KEY y DATABASE_URL (ver abajo)
uv run --env-file .env seed                         # carga en Supabase los proveedores del briefing (opcional; necesita la migración 009)
uv run create-admin                                 # crea el primer administrador (necesario para la semilla del inventario)
uv run set-location ana@brasaland.com 3            # asigna su local a una cuenta (gerentes y usuarios lo necesitan para registrar órdenes)
uv run --env-file .env seed-inventory               # carga en Supabase el inventario del briefing
uv run --env-file .env uvicorn app.main:app --reload --port 8000
```

- Documentación interactiva: http://localhost:8000/docs
- Contrato de la API: http://localhost:8000/openapi.json

<details>
<summary>Sin uv, con pip</summary>

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"     # en macOS o Linux: .venv/bin/python
.venv\Scripts\seed
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

Con pip no se usan las versiones fijadas en `uv.lock`, y `uvicorn` necesita `--env-file .env` para cargar la configuración.
</details>

### Variables de entorno

La API **no arranca** si falta `SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES` o `DATABASE_URL`, o si no son válidas: el error dice qué variable revisar. No tienen valor por defecto en el código. En local se leen del archivo `.env` (ignorado en Git) con `uv run --env-file .env`. La plantilla es [`.env.example`](./.env.example).

| Variable | Obligatoria | Uso |
|---|---|---|
| `SECRET_KEY` | Sí | Clave de firma de los JWT, de al menos 32 caracteres. Genera una con `uv run python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Sí | Minutos de validez del token de acceso (entero mayor que 0) |
| `DATABASE_URL` | Sí | Cadena de conexión PostgreSQL de Supabase (inventario, proveedores, incidencias del gestor, telemetría y reportes): **Connect → Session pooler** (funciona por IPv4), con la contraseña de la base de datos en lugar de `[YOUR-PASSWORD]`. **Es un secreto: va solo en `.env`.** Debe empezar por `postgresql://`; la API usa el driver psycopg2. Los caracteres especiales de la contraseña (`@`, `:`, `/`, `#`…) van codificados (`%40`…) |
| `AUTH_DB_PATH` | No | Archivo TinyDB de usuarios y perfiles; por defecto, `storage/auth-db.json` |
| `RESEND_API_KEY` | No | API key de [Resend](https://resend.com/api-keys), con permiso "Sending access". **Es un secreto: va solo en `.env`.** Sin ella, la API arranca, lo avisa en el log y no envía los correos de restablecimiento ni los del registro con aprobación |
| `EMAIL_FROM` | No | Remitente de los correos; por defecto, `Brasaland <onboarding@resend.dev>`. Sin dominio verificado en Resend, ese remitente solo entrega al email de la cuenta de Resend |
| `FRONTEND_URL` | No | Dirección del backoffice, para el enlace `<FRONTEND_URL>/reset-password?token=...` y los de los correos del registro con aprobación (`/cuentas?estado=pendiente` y `/login`, PR 7b); por defecto, `http://localhost:3001`. Su origen es también el único que admite el CORS de `/telemetry` |
| `PASSWORD_RESET_EXPIRE_MINUTES` | No | Minutos de validez del enlace de restablecimiento, entre 15 y 60; por defecto, 30. Con un valor fuera de ese rango, la API no arranca |
| `TELEMETRY_ENDPOINT` | No | URL del receptor de telemetría (hoy, `http://localhost:8000/telemetry/events`). Se declara desde ya para fijar el patrón: la API todavía no envía eventos, así que solo se valida (URL `http(s)://` completa; si no lo es, la API no arranca) y se registra al arrancar |

## Pruebas

```bash
uv sync --extra dev    # pytest, pytest-cov y httpx
uv run pytest          # las 1563 pruebas
uv run pytest --cov    # con cobertura de app/
```

El plan de pruebas, las suites, los comandos por suite, la cobertura y los bugs encontrados están en [TESTING.es.md](./TESTING.es.md). Las 1563 pruebas se reparten así:

- **Unitarias de autenticación (166, `tests/auth/`, ticket AUTH-088):** la lógica de los 15 endpoints de `auth`, `users` y `profiles` y de los tokens, sin HTTP: camino feliz, caso límite y modo de fallo de cada uno. Con ellas solas, la cobertura de autenticación es del 88 %.
- **Unitarias de proveedores e incidencias (106, `tests/suppliers/` y `tests/incidents/`, ticket API-042):** la lógica de los 6 endpoints de proveedores y los 5 del gestor de incidencias, sin HTTP, con los tres niveles de cada uno. Con ellas solas, la cobertura de los dos dominios es del 84 %.
- **Inventario (143, `tests/inventory/`, Hito 5 y posteriores):** modelos (tablas, FK y SKU único aplicados por la base), schemas con los valores del briefing, los endpoints y el servicio sin HTTP (stock calculado, 400 sin escritura, `user_uuid` del usuario autenticado), la semilla y el recuento de consultas (sin N+1); y, de tareas posteriores, las alertas de precio y el stock y los mínimos por local (PR 5). Con las de integración y las de la conexión SQL, la cobertura del dominio es del 97 %.
- **Integración HTTP (621, `tests/integration/`, marker `integration`):** el contrato con el backoffice. Cada endpoint de autenticación, de proveedores, de incidencias y de inventario a través de HTTP (login en JSON y en formulario, subida del CSV, códigos de estado, formato de error y cabeceras), y las 13 rutas de `incidents` y `suppliers`, que responden 401 sin token, con un token mal formado, sin firma, caducado o firmado con otra clave. Ninguna ruta queda abierta salvo las públicas declaradas. La guarda de serialización (`test_response_models.py`) exige que toda respuesta JSON sea un modelo con nombre (salvo la exportación CSV), que ninguna respuesta lleve contraseñas, hashes ni tokens de restablecimiento, y que los flujos de auth no devuelvan el email salvo `GET /auth/me` (ver [`docs/serialization-audit.md`](../../docs/serialization-audit.md)).
- **`core` (139):** la configuración desde el entorno (la API no arranca sin clave ni sin `DATABASE_URL`), la conexión SQL (sesión por petición y driver psycopg2), el hash de contraseñas y los tokens, el envío de correo, las cabeceras de los errores, las migraciones (RLS y los valores del briefing en la 009), la copia desde TinyDB y las dependencias entre proveedores, inventario y compras.
- **`incidents` (51, `tests/domains/`):** el servicio del analizador del CSV y el gestor de incidencias (modelo con los valores exactos y repositorio: ciclo de vida, filtros, `/summary` y el seed sin duplicados). Las reglas del CSV también las prueba el script de consola (`scripts/incident-report/`).
- **`suppliers` (66, `tests/domains/`):** el modelo con los valores del briefing, el seeder y el repositorio (incluida la escritura desde dos procesos).
- **`users`, `profiles` y `auth` (83, `tests/domains/`):** modelos, repositorios (incluida la escritura desde otro proceso), el servicio de usuarios, `uv run create-admin` y `uv run set-location`.
- **Telemetría (130, `tests/telemetry/`):** el catálogo de eventos generado desde los esquemas, los modelos, la validación por evento y el guardado del receptor, y el informe técnico (periodo, análisis con Pandas y contrato de la tarea).
- **Reporte de negocio (25, `tests/reporting/`):** los endpoints de `/reporting` (KPIs semanales, última corrida y disparo manual), con Prefect simulado.
- **Cola de tareas (20, `tests/tasks/`):** `TaskQueue` sin HTTP (deduplicación y los estados que el router no alcanza), con Redis y Celery simulados.
- **Locales (13, `tests/locations/`):** la migración 004 y `GET /api/v1/locations` (las 14 filas, los códigos del gestor de incidencias, la caché y el 503 sin la tabla).

Cada prueba usa una base TinyDB temporal para la autenticación, un SQLite temporal en lugar de Supabase (con las tablas de la migración 009 y las claves foráneas activadas) y su propia configuración, así que no toca `storage/` ni Supabase, ni depende del `.env`.

## Estructura

```
app/
├── main.py                 # Crea la app, GET /health, registra los routers bajo /api/v1, valida la configuración, siembra proveedores y crea las tablas de inventario al arrancar
├── core/
│   ├── config.py           # Variables de entorno (JWT, correo y restablecimiento) y API_PREFIX
│   ├── database.py         # Supabase: motor SQLModel (DATABASE_URL, psycopg2), init_db (create_all) y get_db (sesión por petición)
│   ├── security.py         # Hash bcrypt y JWT: tokens de acceso y de restablecimiento (purpose, jti)
│   ├── email.py            # EmailMessage y emisores: Resend, o desactivado sin RESEND_API_KEY
│   ├── storage.py          # insert_with_file_id: el ID de un documento TinyDB de auth, leído del archivo
│   ├── copy_tinydb.py      # `uv run copy-tinydb`: copia proveedores e incidencias de brasaland-db.json a Supabase (PR 6)
│   ├── timing.py           # Middleware de timing y X-Request-Id: una línea de log por petición (logger api.timing)
│   ├── logs.py             # console_logger: loggers propios con salida por consola
│   ├── cors.py             # CORS limitado a un prefijo de rutas (solo /telemetry)
│   ├── cache.py            # TTLCache: caché en memoria con TTL e invalidación, segura entre hilos
│   └── errors.py           # Formato único de errores, 400 de validación del gestor y 500 genérico
└── domains/
    ├── auth/
    │   ├── router.py       # Login, /auth/me y forgot/reset/change-password
    │   ├── dependencies.py # get_current_user, require_admin y la regla "solo tu cuenta o admin"
    │   ├── schemas.py      # LoginRequest, Token, CurrentUser y entradas de contraseña
    │   ├── passwords.py    # Restablecimiento y cambio de contraseña; límite por hora
    │   ├── emails.py       # Correo de restablecimiento (HTML y texto)
    │   ├── models.py       # PasswordReset
    │   └── repository.py   # Tabla password_resets
    ├── users/
    │   ├── models.py       # Role, User, UserCreate, UserUpdate, UserPublic, UserListItem
    │   ├── database.py     # TinyDB de usuarios y perfiles (auth-db.json) con un bloqueo compartido
    │   ├── repository.py   # Consultas y escrituras de usuarios
    │   ├── service.py      # Crear, obtener por ID o email, actualizar, eliminar y autenticar
    │   ├── router.py       # Endpoints de /users
    │   ├── emails.py       # Correos del registro con aprobación: a los admins, aprobada y rechazada (PR 7b)
    │   ├── create_admin.py # `uv run create-admin`
    │   ├── set_location.py # `uv run set-location <email> <1-14|ninguno>`
    │   ├── exceptions.py   # DuplicateEmailError
    │   └── dependencies.py # Inyección del almacenamiento
    ├── profiles/
    │   ├── models.py       # Profile, ProfileUpdate
    │   ├── repository.py   # Consultas y escrituras de perfiles
    │   └── router.py       # GET y PUT /profiles/me y /profiles/{user_id}
    ├── incidents/
    │   ├── router.py       # Analizador del CSV: endpoints, solo traducen HTTP
    │   ├── service.py      # Reexporta las reglas del CSV de packages/shared (brasaland_shared)
    │   ├── exceptions.py   # Errores del archivo (de packages/shared) y transición no permitida
    │   ├── schemas.py      # Formato de la respuesta del análisis
    │   ├── repository.py   # Último análisis, en memoria
    │   ├── models.py       # Gestor: Incident, enumeraciones del briefing y ciclo de vida
    │   ├── database.py     # Gestor: tablas SQLModel incidents e incident_seed_log (registro propio; las crea la 009)
    │   ├── incident_repository.py # Gestor: consultas y escrituras en Supabase; un fallo de la base es 503
    │   ├── manager_router.py # Gestor: endpoints de /incidents
    │   └── dependencies.py # Inyección de los repositorios
    ├── inventory/
    │   ├── models.py       # Modelos ORM (SQLModel): Ingredient, IngredientEntry, IngredientExit
    │   ├── schemas.py      # Schemas Pydantic de petición y respuesta, separados de los modelos
    │   ├── service.py      # Stock calculado en SQL (total y por local), rechazo de stock negativo por local, listados sin N+1 y gasto por proveedor para procurement
    │   ├── links.py        # Une las entradas con el directorio (supplier_id), con los IDs que da suppliers.service
    │   ├── thresholds.py   # Mínimos por local: el de la unidad o el configurado en stock_thresholds (migración 008)
    │   ├── price_alerts.py # Alertas de precio: eventos ingredient_price_variance_detected con los nombres del producto y del proveedor
    │   ├── router.py       # Endpoints de /inventory
    │   ├── cache.py        # Caché de GET /products (60 s) y GET /orders (5 min); las escrituras la limpian
    │   └── seed.py         # Datos semilla del briefing (`uv run seed-inventory`)
    ├── procurement/
    │   ├── purchases.py    # Compras consolidadas por proveedor y moneda: período, agrupación y totales
    │   └── router.py       # GET /purchases
    ├── locations/
    │   ├── models.py       # Tabla locations (SQLModel con registro propio, fuera de init_db)
    │   ├── schemas.py      # LocationRead
    │   ├── service.py      # Lectura del catálogo, cache de 10 min y 503 si falta la tabla
    │   └── router.py       # GET /locations
    ├── tasks/
    │   ├── queue.py        # TaskQueue: encola por nombre, registro de dueño y deduplicación en Redis, estados
    │   ├── dependencies.py # get_task_queue (Redis de REDIS_URL, creada al primer uso) y 503 sin cola
    │   ├── schemas.py      # TaskAccepted (202) y TaskStatus
    │   └── router.py       # GET /tasks/{task_id} (quien la encoló o un admin)
    ├── telemetry/
    │   ├── models.py       # Tabla telemetry_events (SQLModel con registro propio, fuera de init_db)
    │   ├── schemas.py      # TelemetryEvent (envelope), TelemetryBatch (laxo) y TelemetryReceipt
    │   ├── catalog.py      # GENERADO desde event-schemas.json: allowlist, level, value y message por evento
    │   ├── generate_catalog.py # `uv run telemetry-catalog`: regenera catalog.py
    │   ├── service.py      # Validación por evento, de evento a fila y bulk insert con ON CONFLICT
    │   ├── report.py       # Reporte técnico: período, clave de deduplicación y argumentos de la tarea
    │   └── router.py       # POST /telemetry/events (receptor) y POST /telemetry/report (encola; solo admin)
    └── suppliers/
        ├── models.py       # Modelos Pydantic: Supplier, SupplierCreate, RateUpdate, StatusUpdate, RateChange
        ├── database.py     # Tablas SQLModel suppliers y supplier_rate_history (registro propio; las crea la 009)
        ├── repository.py   # Consultas y escrituras en Supabase, con el historial de tarifas
        ├── service.py      # Lo que piden otros dominios: el ID por nombre y los nombres por ID (solo lectura)
        ├── router.py       # Endpoints de /suppliers
        ├── seed.py         # Proveedores iniciales del briefing (`uv run seed`)
        ├── exceptions.py   # DuplicateSupplierError, SuppliersUnavailable (503)
        └── dependencies.py # Inyección del repositorio
storage/                    # auth-db.json (TinyDB) y backups/; ignorado en Git
tests/                      # Replica la estructura de app/, más auth/ (unitarias de auth), inventory/ e integration/ (HTTP; ver TESTING.es.md)
```

Las reglas del CSV de incidentes están en el paquete compartido [`packages/shared`](../../packages/shared/README.es.md) (`brasaland_shared.incidents`), que también usan `scripts/incident-report/analyze.py` y `scripts/seed_incidents.py`. La API lo instala como dependencia local (`[tool.uv.sources]` en `pyproject.toml`), así que `uv sync` basta; `incidents/service.py` solo reexporta lo que usa el analizador.

Las métricas del reporte técnico de telemetría están en el paquete [`services/telemetry`](../telemetry/README.es.md) (`brasaland_telemetry.analysis`, con Pandas), que la API instala del mismo modo. Sus pruebas están en `tests/telemetry/test_report_analysis.py`.

## Dominio `incidents`

### `POST /api/v1/incidents/analyze`

Recibe el CSV como `multipart/form-data` en el campo `file`. Lo valida, lo resume y lo guarda como el último análisis.

La respuesta (200) incluye:

- `source_file` y `analyzed_at`;
- `total_records`, `valid_records` e `invalid_records`;
- `invalid_breakdown`: las 7 reglas, siempre, con su conteo;
- `invalid_records_detail`: ID, fila del archivo (el encabezado es la fila 1) y reglas de cada registro inválido;
- `categories` y `statuses`: código, cantidad y porcentaje sobre los válidos;
- `satisfaction`: casos cerrados, casos con puntaje, promedio y distribución del 1 al 5.

### `GET /api/v1/incidents/results/export`

Descarga el último análisis como `results.csv`, con `Content-Disposition: attachment`. Tiene una fila por métrica, con las columnas `metric`, `value` y `percentage`, igual que la exportación del script.

Es la única ruta sin esquema de respuesta Pydantic: la respuesta es un archivo, no JSON. La ruta declara `response_model=None` de forma explícita y documenta el contenido `text/csv` en OpenAPI (ver [`docs/serialization-audit.md`](../../docs/serialization-audit.md), I2).

## Gestor de incidencias centralizado

Registro y seguimiento de incidencias desde el backoffice (rama `feature/incident-manager`). Comparte el prefijo `/incidents` con el analizador del CSV, pero son piezas distintas: el analizador no guarda incidencias.

### Modelo

`Incident` usa exactamente los nombres y valores del briefing:

| Campo | Valores |
|---|---|
| `id` | Entero generado por la base; las incidencias copiadas de TinyDB conservan el suyo |
| `title` | Obligatorio, de 1 a 120 caracteres |
| `description` | Obligatorio, de 1 a 2.000 caracteres |
| `category` | `equipment_failure`, `supply_issue`, `customer_complaint`, `staff_issue`, `facility_issue`, `pos_system`, `delivery_issue`, `other` |
| `status` | `open`, `in_progress`, `resolved`, `discarded` |
| `origin` | `customer`, `branch`, `internal` |
| `branch` | Obligatorio en todos los orígenes: `central` y las 14 sedes del briefing (`medellin_centro` … `fort_lauderdale`) |
| `created_at`, `updated_at` | Fecha y hora en UTC, generadas por el sistema |

- Toda incidencia nueva empieza en `open`: `POST` acepta `status` solo con ese valor.
- Ciclo de vida: `open → in_progress | discarded`; `in_progress → resolved | discarded`. `resolved` y `discarded` son finales.
- Se guarda en la tabla `incidents` de Supabase (migración 009). El listado filtra, cuenta y pagina en la base, y el cambio de estado bloquea la fila (`FOR UPDATE`) para que dos cambios a la vez se apliquen uno tras otro.
- Sin la migración, o si la base falla, las rutas del gestor responden 503 `incidents_unavailable`.

### Endpoints

| Método y ruta | Respuesta | Errores |
|---|---|---|
| `POST /api/v1/incidents` | 201 con la incidencia | 400 `invalid_request` (con `details`) |
| `GET /api/v1/incidents` | 200 con la lista, de la más reciente a la más antigua. Cada fila (`IncidentListItem`) trae todos los campos salvo `updated_at`, que solo devuelve el detalle. Filtros opcionales `status`, `origin`, `branch` y `category`, combinables. Paginación opcional: `limit` (1–200) y `offset` (≥ 0); sin `limit` devuelve todas. La cabecera `X-Total-Count` lleva siempre el número de incidencias que cumplen los filtros | 400 si un filtro, `limit` u `offset` no es válido |
| `GET /api/v1/incidents/summary` | 200 con `total`, `by_status`, `by_category`, `by_origin` y `by_branch`; cada desglose incluye todos los valores, también en 0 | — |
| `GET /api/v1/incidents/{id}` | 200 con la incidencia | 404 `incident_not_found` |
| `PATCH /api/v1/incidents/{id}/status` | 200 con la incidencia; cambia solo `status` y `updated_at` | 400 `invalid_transition` (el mensaje dice a qué estados se puede pasar) o `invalid_request`; 404 |

- **Errores de validación con 400:** en estas rutas, como pide su consigna, un campo que falta o un valor no permitido responde 400, con el mismo cuerpo que el 422 del resto de la API. Las demás rutas siguen respondiendo 422.
- **Base vacía:** la lista es `[]` y las métricas, 0.

## Dominio `suppliers`

Es la fuente de verdad única del directorio de proveedores de Brasaland, que sustituye a la hoja de cálculo de Compras.

### Modelo

Los nombres y valores son exactamente los del briefing:

| Campo | Tipo | Reglas |
|---|---|---|
| `name` | texto, requerido | No vacío; único sin distinguir mayúsculas ni espacios extremos |
| `country` | texto, requerido | `"Colombia"` o `"USA"` |
| `categories` | lista, requerida | Al menos 1, sin repetir, de `carne`, `verduras_y_hortalizas`, `salsas_y_condimentos`, `bebidas`, `packaging`, `productos_limpieza`, `lacteos`, `carbon_y_combustible` |
| `rate_per_unit` | número, requerido | Mayor que 0. No acepta textos, booleanos, NaN ni infinito |
| `currency` | texto, requerido | `"COP"` para Colombia y `"USD"` para USA |
| `status` | texto, requerido | `"active"` o `"suspended"` |
| `contact_email` | texto, opcional | Email válido |
| `notes` | texto, opcional | Hasta 1000 caracteres |
| `id` | entero, generado | Lo asigna la base; los proveedores copiados de TinyDB conservan el suyo |
| `updated_at` | fecha, generada | UTC; se fija al crear y cada vez que cambia `rate_per_unit` |

El cliente no puede enviar `id` ni `updated_at`, ni ningún campo desconocido: la API responde 422.

### Endpoints

| Endpoint | Éxito | Errores |
|---|---|---|
| `POST /api/v1/suppliers` | 201 con el proveedor completo y su `id` | 422 si la entrada no es válida; 409 `duplicate_supplier` si el nombre ya existe |
| `GET /api/v1/suppliers?country=&category=` | 200. Sin parámetros, todos; los filtros se pueden combinar | 422 si un filtro tiene un valor desconocido |
| `GET /api/v1/suppliers/{id}` | 200 | 404 `supplier_not_found` |
| `PATCH /api/v1/suppliers/{id}/rate` | 200 con `{"rate_per_unit": ...}`. Actualiza `updated_at` y añade la tarifa al historial | 404; 422 si la tarifa es ≤ 0 o falta |
| `PATCH /api/v1/suppliers/{id}/status` | 200 con `{"status": ...}`. No cambia `updated_at`, que es la fecha de la última tarifa | 404; 422 si el estado no es válido |
| `DELETE /api/v1/suppliers/{id}` | 200 con el proveedor eliminado | 404 |
| `GET /api/v1/suppliers/{id}/rate-history` | 200 con sus tarifas, de la más reciente a la más antigua: `rate_per_unit`, `currency`, `recorded_at`, `recorded_by` (UUID de la cuenta) y `recorded_by_name` (nombre de su perfil) | 404 |

Según el briefing, los proveedores no se borran: se suspenden. `DELETE` solo existe para corregir datos erróneos; borra también su historial de tarifas, y sus entradas del inventario quedan sin `supplier_id`.

Todas responden 503 `suppliers_unavailable` si falta la migración 009 o la base falla.

**Quién puede usarlas (PR 7b, D6):** cualquier cuenta con sesión consulta el directorio, un proveedor y su historial de tarifas; `POST`, `PATCH /rate`, `PATCH /status` y `DELETE` son de `admin` y `manager` (`require_manager_or_admin`), y cualquier otro rol recibe 403 `forbidden`.

### Historial de tarifas y compras

Cubren dos huecos de Compras en `CONTEXT.md`: el historial de precios y la visibilidad consolidada de compras en los dos mercados (PR 6). Las compras son del dominio `procurement`: `GET /api/v1/purchases?start=&end=&supplier_id=` responde 200 con el gasto por proveedor y moneda del período, 422 `invalid_period` y 503 `purchases_unavailable`. Solo `admin` y `manager` (PR 7b): cualquier otro rol recibe 403 `forbidden`. La guarda se aplica al registrar el router en `app/main.py`, para que `procurement` no importe `auth` (regla de fronteras entre dominios del PR 6).

- **Historial de tarifas** (`supplier_rate_history`): una fila en el alta y otra en cada `PATCH /rate`, en la misma transacción que el proveedor y con el UUID de quien la registró. Empieza con la copia desde TinyDB, que solo guardaba la tarifa vigente; esas filas y las del seed no tienen autor.
- **Unión con el inventario:** cada entrada guarda `supplier_id`, el proveedor del directorio cuyo nombre coincide con `supplier_name` sin distinguir mayúsculas ni espacios extremos, o `null` si no está en el directorio. `supplier_name` se mantiene, como pide el briefing del Hito 5.
- **Compras consolidadas:** el gasto es la suma de `quantity × unit_cost` de las entradas del período, en la moneda del país del ingrediente (COP o USD). Las monedas no se suman entre sí: no hay conversión. Las entradas sin `unit_cost` (anteriores a la brecha B5) se cuentan en `entries_without_cost` y no suman gasto. Las que no están unidas a un proveedor salen en su propia fila, con el nombre escrito en la entrada.
- **Período:** `start` y `end` (fechas UTC, incluidas). Por defecto, los últimos 30 días; como máximo, 366. Con `supplier_id`, solo ese proveedor.

### Seeder

- **`uv run --env-file .env seed`:** inserta en Supabase los 15 proveedores del briefing que no existan, comparando por nombre. Termina con un mensaje como `Seeder completado: 15 proveedores insertados, 0 ya existían. Total en la base: 15 (...)`. Ejecutarlo de nuevo no duplica nada.
- **Al arrancar la API:** siembra solo si la tabla está vacía, así la demo nunca empieza vacía. Un proveedor eliminado con `DELETE` no reaparece al reiniciar; `uv run seed` sí lo restaura.
- **Primera tarifa:** cada proveedor sembrado empieza su historial con la tarifa del briefing, sin autor.
- **Sin la migración 009:** la API arranca igual y lo avisa en el log; `uv run seed` termina con código 1 y pide aplicarla.
- **Con la API arrancada:** se puede ejecutar; el índice único sobre el nombre impide duplicados aunque dos altas lleguen a la vez.

### Copia desde TinyDB (`uv run copy-tinydb`)

Se ejecuta una vez, tras aplicar la migración 009: `uv run --env-file .env copy-tinydb [--from <ruta>]` (por defecto, `storage/brasaland-db.json`).

- Copia proveedores, incidencias e `incident_seed_log` **con sus IDs y fechas**, porque la telemetría ya guardada apunta a los IDs de los proveedores, y ajusta las secuencias de Postgres.
- Valida cada registro con los modelos de la API antes de escribir; si alguno falla, no escribe nada y termina con código 1.
- Empieza el historial de tarifas (una fila por proveedor) y une las entradas del inventario que ya existían con su proveedor.
- Es idempotente y no modifica el JSON. Comprobados los totales, el JSON se mueve a mano a `storage/backups/`.
- No toca `storage/auth-db.json`: usuarios y perfiles siguen en TinyDB.

## Dominio `inventory`

Inventario centralizado de ingredientes (Hito 5, ticket BRD-0512). La regla de Operaciones es que **el stock no se modifica directamente**: solo cambia registrando una orden de entrada (entrega de proveedor) o de salida (consumo o merma), y cada orden es trazable al usuario que la creó. Los datos viven en Supabase (PostgreSQL) y se modelan con SQLModel.

### Modelo

Los nombres de entidades y campos son exactamente los del briefing. Los modelos ORM (`models.py`) y los schemas de la API (`schemas.py`) son clases distintas: ningún endpoint devuelve un objeto ORM.

| Entidad (tabla) | Campos | Reglas |
|---|---|---|
| `Ingredient` (`ingredients`) | `id`, `name`, `sku`, `unit`, `category`, `country` | `sku` único; `unit`: `kg`, `litro` o `unidad`; `category`: `meat`, `produce`, `sauce`, `beverage`, `packaging` o `cleaning`; `country`: `CO` o `US`. **Sin columna de stock**: `current_stock` solo existe en la respuesta |
| `IngredientEntry` (`ingredient_entries`) | `id`, `ingredient_id` (FK), `quantity`, `supplier_name`, `supplier_id`, `unit_cost`, `location_id`, `created_at`, `user_uuid` | `quantity` > 0; `unit_cost` > 0, obligatorio, en la moneda del país del ingrediente (COP o USD); `location_id` de 1 a 14 (no es FK) |
| `IngredientExit` (`ingredient_exits`) | `id`, `ingredient_id` (FK), `quantity`, `reason`, `waste_reason`, `location_id`, `created_at`, `user_uuid` | `reason`: `consumption` o `waste`; `waste_reason` (`expired`, `kitchen_error` o `theft_suspected`) es obligatorio en las mermas y no se admite en los consumos (422 en el campo) |

- **`current_stock`** = suma de las entradas − suma de las salidas del ingrediente **en todos los locales**, calculado por la base de datos en cada lectura: la regla 1 del briefing, sin cambios.
- **Stock por local** (PR 5, brecha B3 del plan de telemetría): `stock_by_location` reparte ese total por `location_id`, cada local con su mínimo. Lo operativo es por local: una salida solo puede usar el stock de su local (ver [Stock y mínimos por local](#stock-y-mínimos-por-local)). Revierte la decisión D7 del Hito 5 en la regla 2.
- **`user_uuid`** es el `id` de TinyDB del usuario autenticado; lo pone la API a partir del token. Enviarlo en el cuerpo da 422. No es FK: los usuarios no se replican en Supabase.
- **`created_at`** lo pone la API, en UTC.
- **`supplier_id`** (PR 6) lo pone la API a partir de `supplier_name`: el proveedor del directorio con ese nombre, o `null` si no está. Es una FK a `suppliers` que solo crea la migración 009 (`ON DELETE SET NULL`); no forma parte del briefing del Hito 5. Ver [Historial de tarifas y compras](#historial-de-tarifas-y-compras).
- **`unit_cost` y `waste_reason`** (captura de telemetría, brechas B5 y B6 del [plan](../../docs/telemetry/telemetry-plan.md)): las respuestas los devuelven como `null` en las órdenes anteriores. En una base que ya existía, `create_all` no añade estas columnas: hay que ejecutar una vez [`migrations/001_inventory_unit_cost_waste_reason.sql`](./migrations/001_inventory_unit_cost_waste_reason.sql) en el SQL Editor de Supabase **antes** de arrancar la API con este código.
- **RLS en Supabase** (almacenamiento de telemetría, Fase 4): Supabase publica las tablas de `public` en su API REST para los roles `anon` y `authenticated`, y las del inventario se crearon sin RLS. [`migrations/003_inventory_rls.sql`](./migrations/003_inventory_rls.sql) activa RLS sin políticas y retira los permisos de esos roles (también en las secuencias de los `id`), como hace la 002 con `telemetry_events`. La API se conecta como `postgres`, que no está sujeto a RLS, así que no cambia nada para ella. Hay que ejecutarla una vez en el SQL Editor, y de nuevo si las tablas se recrean en una base nueva. `tests/core/test_migrations.py` falla si una tabla de la API queda sin RLS en alguna migración.

### Endpoints

Todos exigen token. El router tiene el prefijo `/inventory` y se monta bajo `/api/v1`.

| Método y ruta | Uso | Respuestas |
|---|---|---|
| `GET /api/v1/inventory/products` | Ingredientes con `current_stock` (total) y `stock_by_location`; `?country=CO` o `US` filtra por mercado; `?location_id=1`–`14` deja los ingredientes del país de ese local, con su stock y su mínimo | 200, 422, 503 |
| `POST /api/v1/inventory/products` | Crea un ingrediente; nace con stock 0 | 201, 409 `duplicate_sku`, 422 |
| `GET /api/v1/inventory/products/{id}` | Un ingrediente con su stock actual (total y por local); `?location_id` para un local | 200, 404 `ingredient_not_found`, 422, 503 |
| `POST /api/v1/inventory/orders/inbound` | Registra una entrega de proveedor (`IngredientEntry`) | 201, 404, 422, 503 |
| `POST /api/v1/inventory/orders/outbound` | Registra un consumo o una merma (`IngredientExit`) con el stock de su local; el 201 añade el stock de ese local antes y después y su mínimo | 201, **400 `insufficient_stock`**, 404, 422, 503 |
| `GET /api/v1/inventory/orders` | `{"inbound": [...], "outbound": [...]}` de la más reciente a la más antigua. Cada orden lleva una proyección plana de su ingrediente (`ingredient_id`, `ingredient_name`, `ingredient_sku`, `ingredient_unit`) y el `user_uuid`, sin objeto anidado; los dos `POST` devuelven la misma forma. Filtros y paginación opcionales (ver [Filtros y páginas del historial](#filtros-y-páginas-del-historial)); sin ellos, todas las órdenes | 200, 422 |
| `GET /api/v1/inventory/price-alerts` | Alertas de precio de los últimos 7, 30 o 90 días, con los nombres del producto y del proveedor; **solo `admin` y `manager`** (ver [Alertas de precio](#alertas-de-precio-get-apiv1inventoryprice-alerts)) | 200, 403, 422 |

### Filtros y páginas del historial

`GET /orders` admite estos parámetros de consulta opcionales, combinables:

| Parámetro | Efecto |
|---|---|
| `type` | `inbound` (solo entradas) o `outbound` (solo salidas) |
| `q` | Texto en el nombre o el SKU del ingrediente, sin distinguir mayúsculas ni tildes (`platano` encuentra "Plátano maduro", como buscaba el historial del backoffice en el navegador); `%` y `_` se buscan tal cual. En blanco se ignora. Hasta 120 caracteres |
| `ingredient_id` | Solo las órdenes de ese ingrediente (un ID que no existe devuelve listas vacías, no 404). La telemetría usa `?ingredient_id=X&type=inbound` |
| `limit` | 1–200. Sin él, todas las órdenes que cumplen los filtros, como pide el briefing del Hito 5 |
| `offset` | ≥ 0; 0 por defecto |

- **Una página sobre las dos listas:** la página se corta sobre entradas y salidas juntas, de la más reciente a la más antigua (con el mismo `created_at`, primero las entradas y luego el `id` más alto), y se reparte en `inbound` y `outbound`. Una página de 50 puede tener, por ejemplo, 30 entradas y 20 salidas. El cuerpo conserva su forma.
- **`X-Total-Count`:** siempre presente, con el número de órdenes (entradas más salidas) que cumplen los filtros, sin contar `limit` ni `offset`. Está declarada en el esquema OpenAPI.
- **Fuera de rango:** 422 `invalid_request` con el parámetro en `details`, como el resto del inventario.
- **Paginación por desplazamiento:** si se registra una orden entre dos páginas, la siguiente puede repetir una fila; el cliente descarta las repetidas por tipo e `id`.

### Alertas de precio (`GET /api/v1/inventory/price-alerts`)

Para Compras (Lucía): qué productos tuvieron un coste anómalo y de qué proveedor. **Solo `admin` y `manager`** (`require_manager_or_admin`, como las lecturas de `/reporting`); cualquier otro rol recibe 403 `forbidden`. Es una lectura fuera del briefing del Hito 5 y no cambia el stock.

- **Fuente:** los eventos `ingredient_price_variance_detected` de `telemetry_events`, los mismos que cuenta el reporte semanal (`price_alert_events_count`), así que los dos números cuadran siempre. La regla (más de un 10 % de la media de 90 días del mismo producto y proveedor, con al menos 3 entradas) la aplica el backoffice al registrar una entrada, y es la que muestra el aviso del formulario.
- **Parámetros:** `environment` (obligatorio: `development`, `staging` o `production`; el backoffice envía el suyo, así que las pruebas no se mezclan con los datos reales), `days` (7, 30 o 90; 30 por defecto), `country` (`CO` o `US`, opcional) y `direction` (`up` por defecto, como el KPI; `down` o `all`). Cualquier otro valor, 422.
- **Respuesta:** una lista de `PriceAlertRead`, de la más reciente a la más antigua: la entrada (`order_id`, `timestamp`), el local, el país y la moneda, el producto (id, nombre, SKU y unidad), el proveedor (id del directorio y el nombre escrito en la entrada), el coste, la media de 90 días, la variación (positiva si subió) y las entradas de la media. Los nombres salen de un `LEFT JOIN` a `ingredients` e `ingredient_entries`: si la fila ya no existe, la alerta sale igual, con los nombres en `null`. Un evento con `tags` no válidos se salta y queda en el log (`api.inventory`).
- **Una consulta, sin caché:** una alerta tiene que verse en cuanto se registra la entrada. Con 90 días como máximo no hace falta paginar. Las lecturas de `tags` (`tags["variance_pct"].as_float()`) se traducen a `->>` en PostgreSQL y a `json_extract` en SQLite, solo con `sqlmodel`.

**Local y país.** Cada orden busca su `location_id` en el [catálogo de locales](#catálogo-de-locales-get-apiv1locations): un local solo registra ingredientes de su país (1–9 Colombia, 10–14 Florida). Si no, 422 `location_country_mismatch` (o `unknown_location` si el local falta en el catálogo) con el error en el campo `location_id`, y no se escribe nada; sin la tabla `locations`, 503 `locations_unavailable`. En una salida, el local se comprueba antes que el stock. Las órdenes anteriores a esta regla no se reescriben.

```json
{"error": {"code": "location_country_mismatch", "message": "Miami Hialeah es un local de US y «Falda de ternera» es un ingrediente de CO. Elige un ingrediente de US u otro local.", "details": [{"field": "location_id", "message": "Miami Hialeah solo registra ingredientes de US."}]}}
```

Una salida que dejaría en negativo **el stock de su local** se rechaza **antes de escribir nada**, aunque otros locales tengan stock. El mensaje nombra el local:

```json
{"error": {"code": "insufficient_stock", "message": "Stock insuficiente para el ingrediente 'Falda de ternera' en Medellín Laureles. Disponible: 0, solicitado: 3."}}
```

La salida bloquea la fila del ingrediente (`SELECT ... FOR UPDATE`) mientras calcula el stock, así que dos salidas simultáneas no pueden gastar el mismo stock. No hay rutas para editar ni borrar ingredientes u órdenes: un `PUT`, `PATCH` o `DELETE` sobre ellas responde 405, y es el rechazo que mide la métrica `direct_stock_edit_rejected` (el backoffice lo provoca con la acción "Ajustar stock").

### Stock y mínimos por local

PR 5 (brecha B3 del plan de telemetría). El KPI de quiebres de stock del briefing cuenta las veces que el stock de un ingrediente **en un local** cayó por debajo de **su mínimo configurado**.

- **`stock_by_location`** en `GET /products` y `GET /products/{id}`: un `LocationStock` por cada local con órdenes de ese ingrediente, ordenados por `location_id`: `location_id`, `stock`, `min_quantity` y `min_source`. Con `?location_id`, solo ese local, con stock 0 si no tiene órdenes.
- **Mínimo:** el de la unidad (40 kg, 25 litros, 100 unidades; `UNIT_MINIMUMS` en `app/domains/inventory/thresholds.py`), `min_source: "unit"`, salvo que el local haya configurado otro en `stock_thresholds`, `min_source: "configured"`. La tabla solo guarda esas excepciones, así que un ingrediente nuevo tiene mínimo desde el primer día.
- **Respuesta de la salida:** `POST /orders/outbound` devuelve `IngredientExitCreated`: la salida más `location_stock_before`, `location_stock_after`, `min_quantity` y `min_source`, leídos con la fila del ingrediente bloqueada. El backoffice sabe si la salida cruzó el mínimo sin otra petición. El historial (`GET /orders`) conserva la forma del briefing.
- **Stock negativo de antes:** mientras la regla comparaba con el total, una salida podía usar el stock de otro local. Esas órdenes se quedan como están, y `stock_by_location` muestra el valor negativo.
- **Migración:** solo [`migrations/008_stock_thresholds.sql`](./migrations/008_stock_thresholds.sql) crea la tabla, con sus claves foráneas a `ingredients` y `locations` y RLS como la 004; el modelo tiene un registro propio e `init_db` no la crea. **Hay que ejecutarla en el SQL Editor de Supabase antes de arrancar la API con este código:** sin la tabla, `GET /products` y las salidas responden 503 `stock_thresholds_unavailable` y el log (`api.inventory`) pide la migración. Es idempotente.
- **Consultas:** el listado son tres consultas (cuatro con `location_id`): el total, el stock por local y los mínimos configurados, haya los ingredientes y las órdenes que haya.
- **Cambiar un mínimo:** `PUT /api/v1/inventory/products/{id}/minimums/{location_id}` con `{"min_quantity": 60}` (> 0, en la unidad del ingrediente) lo fija; `DELETE` sobre la misma ruta lo quita y vuelve a regir el de la unidad (si no había ninguno, no cambia nada). Las dos responden 200 con el `LocationStock` de ese local y limpian la caché del inventario. La fila guarda quién lo cambió por última vez (`updated_by`), que ninguna respuesta devuelve. 404 si el ingrediente no existe; 422 si el local está fuera de rango o es de otro país.

### Quién puede mover el stock de un local

PR 5, decisiones D4 y D5 (brecha B10 del plan de telemetría). Se comprueba antes de leer la base, así que un 403 no dice nada del ingrediente ni del stock.

| Acción | `admin` | `manager` | `user` |
|---|---|---|---|
| Registrar una entrada o una salida (`POST /orders/inbound`, `/orders/outbound`) | Cualquier local | Solo el suyo | Solo el suyo |
| Fijar o quitar un mínimo (`PUT`/`DELETE /products/{id}/minimums/{location_id}`) | Cualquier local | Solo el suyo | Nunca (403 `forbidden`) |
| Leer productos, órdenes y stock | Sí | Sí | Sí |

- **Otro local:** 403 `location_not_allowed`, con el error en `location_id`: "Tu cuenta solo puede trabajar con el local 2."
- **Sin local asignado:** 403 `location_not_assigned`, que pide solicitarlo a un administrador. El registro es abierto, así que una cuenta nueva no mueve stock hasta que un admin le da un local.

### Consultas sin N+1

La API solo usa `sqlmodel` (`select`, `func`, `col`, `union_all`…), sin SQLAlchemy directo. `GET /products` son tres consultas (los ingredientes con dos subconsultas que suman entradas y salidas para el total, el stock por local y los mínimos configurados; una más con `location_id`, para leer su país) y `GET /orders` son dos, con o sin filtros y páginas: la página (un `UNION ALL` de entradas y salidas, cada una con un `join` al ingrediente) y el total para `X-Total-Count`, haya las filas que haya. `tests/inventory/test_queries.py` lo comprueba contando las sentencias SQL.

### Caché de lecturas

`GET /products` y `GET /orders` se sirven desde una caché en memoria (`inventory/cache.py`, sobre `core/cache.py`). Se guarda el JSON ya serializado y la respuesta lleva la cabecera `X-Cache: HIT` o `MISS`; el contrato no cambia.

| Endpoint | TTL | Por qué |
|---|---|---|
| `GET /products` (una entrada por filtro de país y de local) | 60 s | Es la lectura más frecuente y cada una es una ida y vuelta a Supabase (~100 ms) |
| `GET /orders` (una entrada por combinación de filtros y página, con su total) | 5 min | Con ~21 000 órdenes, la lista completa tarda ~1,3 s; es de consulta y no decide nada |

- **Tamaño acotado:** `q` es texto libre, así que la caché de órdenes guarda como mucho 256 entradas (`TTLCache(max_entries=...)`); llena, retira primero las caducadas y después las más antiguas. `q` se guarda recortado, en minúsculas y sin tildes, así que `Plátano`, `platano` y ` PLATANO ` comparten entrada.

**Tildes sin extensiones:** la búsqueda quita las tildes de `q` en Python (`fold_text` en `schemas.py`) y la compara con el nombre y el SKU pasados por `lower()` y `replace()` anidados en SQL (`ACCENT_FOLDS` en `service.py`: á, é, í, ó, ú, ü, ñ, ç y sus variantes, en minúscula y mayúscula). No necesita la extensión `unaccent` ni ninguna migración, y se comporta igual en Supabase y en el SQLite de las pruebas.

- **Invalidación:** cada escritura confirmada (`POST /products`, `/orders/inbound` y `/orders/outbound`) limpia las dos, todas las páginas incluidas, justo después del `commit`. Una salida rechazada no la toca. Si una lectura empezó antes de una escritura, no guarda su resultado.
- **Lo que no ve:** escrituras de otros procesos (scripts, panel de Supabase) o de otros workers. Esas solo aparecen al expirar el TTL. Con un solo proceso de uvicorn, como ahora, no hay más casos.
- **El stock de una salida nunca sale de la caché:** se recalcula en la base con bloqueo, así que un stock desactualizado en pantalla no permite dejarlo en negativo.
- **Sin datos por usuario:** las dos respuestas son iguales para cualquier usuario autenticado y el token se comprueba antes de leer la caché.

### Semilla

`uv run --env-file .env seed-inventory` carga en Supabase los datos semilla del briefing:

- los 6 ingredientes de la tabla;
- 4 entradas: Falda de ternera 50 y 30 kg (Carnes del Valle S.A.), Costilla de cerdo 40 kg (MiamiMeat Co.) y Chimichurri 20 litros (Salsas Artesanales Ltda.);
- 3 salidas: Falda de ternera 25 kg de consumo y 3 kg de merma, y Costilla de cerdo 8 kg de consumo.

Stock resultante: Falda de ternera 52, Costilla de cerdo 32, Chimichurri 20 y el resto 0.

- Las órdenes llevan el UUID del administrador activo más antiguo de TinyDB: antes hay que ejecutar `uv run create-admin`.
- Crea las tablas si no existen, valida los datos con los schemas de la API y lo inserta todo en una única transacción.
- Es idempotente: si ya hay ingredientes, no inserta nada.
- `location_id` es 1 (Medellín Centro) para los ingredientes de Colombia y 10 (Miami Doral) para los de EE. UU., según el catálogo de locales.
- La API no siembra el inventario al arrancar.

## Catálogo de locales (`GET /api/v1/locations`)

Los 14 locales de Brasaland, en la tabla `locations`. El `id` es el `location_id` (1–14) de las órdenes del inventario y de la telemetría; cada local tiene la sede del briefing del gestor de incidencias (`code` y `name`), su ciudad, su país y su moneda.

| `id` | Locales | `country` | `currency` |
|---|---|---|---|
| 1–9 | Medellín Centro, Laureles, Envigado, Bello e Itagüí; Bogotá Chapinero y Usaquén; Cali Granada; Barranquilla Norte | `CO` | `COP` |
| 10–14 | Miami Doral, Hialeah y Kendall; Orlando International Drive; Fort Lauderdale | `US` | `USD` |

- **Migración:** solo [`migrations/004_locations.sql`](./migrations/004_locations.sql) crea y llena la tabla, con RLS como la 002 y la 003; el modelo tiene un registro propio y `init_db` no la crea. Es idempotente: volver a ejecutarla deja las 14 filas como están en el script. Hay que ejecutarla una vez en el SQL Editor de Supabase.
- **Endpoint:** `GET /api/v1/locations` exige token y devuelve la lista ordenada por `id` (`id`, `code`, `name`, `city`, `country`, `currency`). Se guarda 10 minutos (`X-Cache`). Sin la tabla responde 503 `locations_unavailable` y el log (`api.locations`) pide la migración.
- **Sin clave foránea:** las órdenes guardan solo el entero (regla 5 del inventario).
- Los códigos son exactamente los `branch` del gestor de incidencias sin `central`; una prueba lo comprueba, y las pruebas crean la tabla con las filas de la propia migración.

## Autenticación: `auth`, `users` y `profiles`

Ninguna ruta que exponga o modifique datos sensibles debe responder sin una sesión válida (ticket AUTH-01). La API es **stateless**: no hay sesiones de servidor ni cookies. El login devuelve un JWT y cada petición protegida lo envía en la cabecera `Authorization: Bearer <token>`.

### Modelos

- **`User`** guarda solo credenciales: `id` (UUID4), `email` (único, en minúsculas), `hashed_password` (bcrypt), `is_active`, `role`, `location_id`, `pending_approval`, `extra_countries` (PR 10) y `created_at`. El hash nunca sale en una respuesta.
- **`role`** solo admite `admin`, `manager` o `user`. El registro siempre crea `user`, inactiva y pendiente de aprobación (PR 7b).
- **`Profile`** guarda el nombre visible y el contacto: `id`, `user_id`, `name`, `phone` y `address`. Se crea con el usuario y se borra con él. Las respuestas solo llevan `name`, `phone` y `address` (`ProfileRead`): `id` es interno y quien llama ya conoce el `user_id` (ver [`docs/serialization-audit.md`](../../docs/serialization-audit.md)).
- **Contraseña:** de 8 caracteres a 72 bytes (límite de bcrypt). Se hashea con libpass (`from passlib.hash import bcrypt`); el texto plano nunca se guarda ni se compara.
- **Otros módulos** referencian al usuario por su `id` con el nombre `user_uuid`. Los usuarios y perfiles no se copian a otras bases.

### Token

- Firmado con HS256 (`python-jose`) con `SECRET_KEY`. Caduca a los `ACCESS_TOKEN_EXPIRE_MINUTES` minutos.
- Lleva solo `sub` (el `id` del usuario), `iat` y `exp`. El rol se lee de la base en cada petición, así que un cambio de rol o una desactivación aplica sin esperar a que caduque el token.

### Endpoints

| Endpoint | Acceso | Éxito | Errores |
|---|---|---|---|
| `POST /api/v1/auth/login` | Público | 200 `{access_token, token_type: "bearer"}` | 401 `invalid_credentials`, 403 `pending_approval` o `inactive_user`, 415, 422 |
| `GET /api/v1/auth/me` | Token | 200 con `id`, `email`, `role`, `location_id` (o `null`) y `profile` (`name`, `phone`, `address`, o `null`) | 401, 403 |
| `POST /api/v1/users` | Público (registro) | 201 `{id, message}`: sin email, credenciales ni perfil. La cuenta queda inactiva y pendiente de aprobación | 409 `duplicate_email`, 422 (también si se envía `role` o `is_active`) |
| `GET /api/v1/users` | Solo admin | 200 con la lista, cada cuenta con `pending_approval` y el `name` de su perfil | 401, 403 |
| `GET /api/v1/users/{id}` | La propia cuenta o admin | 200 | 401, 403, 404 `user_not_found` |
| `PUT /api/v1/users/{id}` | La propia cuenta o admin. `role`, `is_active` y `location_id` (1–14, o `null` para quitarlo), solo admin. `is_active: true` en una cuenta pendiente la aprueba | 200 | 401, 403 (también si un admin se desactiva o se quita el rol de admin), 404, 409, 422 |
| `DELETE /api/v1/users/{id}` | La propia cuenta o admin. En una cuenta pendiente, la rechaza | 200 con el usuario eliminado (también borra su perfil) | 401, 403 (también si un admin borra su propia cuenta), 404 |
| `GET /api/v1/profiles/me` | Token | 200 `{name, phone, address}` | 401, 404 `profile_not_found` |
| `PUT /api/v1/profiles/me` | Token (solo el propio perfil) | 200 `{name, phone, address}` | 401, 404, 422 |
| `GET /api/v1/profiles/{user_id}` | El propio perfil o admin | 200 `{name, phone, address}` | 401, 403 `forbidden`, 404 (solo admin) |
| `PUT /api/v1/profiles/{user_id}` | Solo el dueño del perfil, también frente a un admin | 200 `{name, phone, address}` | 401, 403 `forbidden`, 404, 422 |

- **Login:** acepta JSON `{"email", "password"}` y también el formulario `username`/`password` que envía el botón «Authorize» de `/docs` (`username` es el email). Si el email no existe o la contraseña falla, la respuesta es la misma, y bcrypt se ejecuta en ambos casos para no revelar qué emails están registrados.
- **`PUT`:** cambia solo los campos enviados. En los perfiles, `null` vacía un campo.
- **403 entre usuarios:** un usuario que no es admin recibe 403 al acceder a otra cuenta, exista o no ese ID, para no revelar qué IDs existen.
- **Primer administrador:** `uv run create-admin` pide el email y la contraseña (sin mostrarla) y crea el admin. Si el email ya existe, lo hace admin y lo reactiva sin cambiar su contraseña. Después, un admin cambia roles con `PUT /users/{id}`.
- **Local de cada cuenta** (PR 5, brecha B10 del plan de telemetría): `location_id` (1–14) va junto al rol porque es un permiso. Gerentes y usuarios solo registran órdenes del inventario de su local, y sin local no registran ninguna; una cuenta nueva no tiene. Lo asigna un admin con `PUT /users/{id}` (`{"location_id": 3}`, o `null` para quitarlo) o desde la consola con `uv run set-location ana@brasaland.com 3` (`ninguno` lo quita). No cambia el rol ni la contraseña. Ver [Quién puede mover el stock de un local](#quién-puede-mover-el-stock-de-un-local).

### Registro con aprobación (PR 7b)

`POST /users` sigue siendo público (lo piden AUTH-01 y AUTH-02), pero ya no da acceso: la cuenta nace inactiva y con `pending_approval: true` (decisiones D4–D5b en `memory-bank/progress.md`).

- **Login mientras está pendiente:** 403 `pending_approval`, "Tu cuenta está pendiente de aprobación.", tanto en `POST /auth/login` como en cualquier petición con un token anterior. Una cuenta desactivada sigue con 403 `inactive_user`.
- **Aprobar:** `PUT /users/{id}` con `{"is_active": true}` (normalmente con `role` y `location_id`) quita la marca. Quien se registró recibe un correo con su rol, su local y el enlace a `<FRONTEND_URL>/login`.
- **Rechazar:** `DELETE /users/{id}` de una cuenta pendiente la borra y envía "Tu solicitud de acceso a Brasaland no fue aprobada, ponte en contacto con un administrador."
- **Aviso a los admins:** cada registro envía un correo a cada admin activo con el nombre y el email de la cuenta nueva y un enlace a `<FRONTEND_URL>/cuentas?estado=pendiente`. El correo no lleva acciones de aprobar o rechazar de un clic: serían un token capaz de activar cuentas. El backoffice muestra además a los admins el número de cuentas pendientes.
- **Los correos** (`app/domains/users/emails.py`) salen con `send_safely` después de responder: un fallo del proveedor solo va al log y nunca bloquea el registro, la aprobación ni el rechazo. Sin `RESEND_API_KEY`, no se envía nada.
- **Un admin no puede dejarse fuera:** no puede desactivar su cuenta, quitarse el rol `admin` ni borrar su cuenta (403 `forbidden`), así siempre queda alguien que administre.
- **Las cuentas guardadas antes del PR 7b** no tienen el campo y valen como aprobadas. `uv run create-admin` crea cuentas activas.

### Permisos por país (PR 10)

Brasaland opera en Colombia (`CO`) y Florida (`US`). El país de una cuenta es el de su local, así que aprobar exige local, y una cuenta activa que no es de admin no puede quedarse sin él: `PUT /users/{id}` responde 422 `invalid_request` con el campo `location_id` ("Para aprobar una cuenta, asígnale un local." o "Una cuenta que no es de admin necesita un local: su país sale de él."), y `uv run set-location <email> ninguno` también se niega. Desactivar una cuenta sin local sí se puede.

- **Países visibles:** un admin, los dos; un gerente, el de su local más `extra_countries`, que solo pone un admin y solo a un gerente (se vacía si la cuenta deja de ser gerente); un usuario, el de su local. `GET /auth/me` los devuelve en `countries` (y `extra_countries`). Los calcula `get_visible_countries` (`app/domains/auth/dependencies.py`) con el catálogo de locales.
- **Qué filtra cada dominio:** ingredientes, órdenes y alertas de precio; locales (`GET /locations`); proveedores, su historial de tarifas y sus escrituras; compras; el gestor de incidencias (por sede); y el reporte semanal. Las listas sin país pedido solo traen los países visibles.
- **Otro país:** un país, local, ingrediente, proveedor, sede o incidencia de otro país responde 403 `country_not_allowed`, "Estás intentando ver información no correspondiente a tu región" (D2). Un ID que no existe sigue siendo 404. `central` es solo de los admins, para ver y para registrar (403 `forbidden`, D1). Una cuenta sin local recibe 403 `country_not_assigned` en las listas filtradas por país.
- **Cachés:** la del inventario lleva el país en la clave; las de locales y del reporte semanal guardan la respuesta completa y la filtran después de leerla. Ninguna cuenta recibe de una caché datos de otro país.
- **Formatos:** `CO`/`US` en todo salvo el directorio de proveedores, que mantiene `"Colombia"`/`"USA"` de su briefing; `app/core/countries.py` los traduce. Compras recibe los países por `request.state` (`remember_visible_countries` en `app/main.py`), para que `procurement` no importe `auth`.

Divergencias con cada briefing: [`docs/BRIEFING_DIVERGENCES.md`](../../docs/BRIEFING_DIVERGENCES.md#permisos-por-país-pr-10).

### Restablecimiento y cambio de contraseña

Ticket AUTH-03. El correo se envía con [Resend](https://resend.com), elegido frente a SendGrid porque su plan gratuito no caduca y permite completar el flujo sin dominio propio. Los motivos completos están en `docs/BRIEFING_DIVERGENCES.md`.

| Endpoint | Acceso | Éxito | Errores |
|---|---|---|---|
| `POST /api/v1/auth/forgot-password` | Público | 200 siempre, con el mismo mensaje | 422 si el email no tiene un formato válido |
| `POST /api/v1/auth/reset-password/validate` | Público | 200 si el enlace sirve (no lo consume) | 400 `invalid_reset_token`, `reset_token_expired` o `reset_token_used`; 422 |
| `POST /api/v1/auth/reset-password` | Público | 200 | 400 (mismos códigos); 422 si la contraseña nueva no cumple las reglas |
| `POST /api/v1/auth/change-password` | Token | 200 con un token de acceso nuevo | 400 `invalid_current_password`, 401, 422 |

- **`forgot-password`** acepta `{email}`. Si el email es de una cuenta activa, crea un enlace `<FRONTEND_URL>/reset-password?token=...` y lo envía **después de responder** (`BackgroundTasks`). Así la respuesta, y su tiempo, son iguales exista o no la cuenta. Si el proveedor falla, solo queda en el log, sin destinatario ni enlace. Como máximo se envían **3 enlaces por cuenta y hora**; los demás se ignoran en silencio.
- **Token del enlace:** JWT firmado con `SECRET_KEY`, con `sub`, `jti`, `iat`, `exp` y `purpose: "password_reset"`. Caduca a los `PASSWORD_RESET_EXPIRE_MINUTES` minutos. Su `jti` tiene una fila en `password_resets`: al usarse se marca y ya no vale. Usar un enlace anula también los demás pendientes del usuario. Un token de restablecimiento no sirve como sesión, ni una sesión como token de restablecimiento.
- **Entradas:** `reset-password` acepta `{token, new_password}` y `change-password`, `{current_password, new_password}`. La contraseña nueva sigue las mismas reglas que en el registro.
- **Sesiones:** restablecer o cambiar la contraseña (también por `PUT /users/{id}`) guarda `password_changed_at`, y los tokens de acceso emitidos antes responden 401 `session_revoked`. `change-password` devuelve un token nuevo para seguir en la sesión actual; `PUT /users/{id}` no, así que quien cambie ahí su propia contraseña vuelve a iniciar sesión. Los dos anulan los enlaces de restablecimiento pendientes. `iat` va en segundos, así que un token emitido en el mismo segundo que el cambio sigue valiendo.
- **Correo:** HTML con estilos en línea, una columna de 600 px como máximo y un botón grande (legible en móvil), y una versión en texto plano.
- **Probarlo sin dominio propio:** registra un usuario con el email de tu cuenta de Resend, añade `RESEND_API_KEY` a `.env` y llama a `forgot-password` con ese email.

### Probarlo en `/docs`

1. `POST /api/v1/users` con `{"email": "...", "password": "..."}`. La cuenta espera aprobación: un admin la activa con `PUT /api/v1/users/{id}` y `{"is_active": true}` (o desde `/cuentas` en el backoffice). Para el primer admin, usa `uv run create-admin`.
2. Botón **Authorize**: escribe el email en `username` y la contraseña. También puedes llamar a `POST /api/v1/auth/login` y copiar el `access_token`.
3. Llama a `GET /api/v1/auth/me`: responde con tu email, tu rol y tu perfil. Sin token responde 401.

## `GET /health`

Devuelve `{"status": "ok"}` (`HealthResponse`). Está fuera de `/api/v1` y no lleva autenticación.

## Receptor de telemetría (`POST /telemetry/events`)

Receptor de la fase de almacenamiento ([plan de telemetría](../../docs/telemetry/telemetry-plan.md), sección 14). El backoffice envía sus eventos en lotes; el receptor valida **cada evento por separado**, guarda los válidos en la tabla `telemetry_events` de Supabase con una sola sentencia y responde qué guardó y qué rechazó. Un evento inválido no hace fallar el lote. La URL y el formato del lote son los de la fase de captura: el backoffice no cambió.

- **Ruta:** fuera de `/api/v1` y **pública**, como `/health`. La telemetría es una vía de entrada aparte, no un recurso versionado del negocio, y `navigator.sendBeacon` no puede enviar `Authorization`.
- **Cuerpo:** `{"events": [...]}`, leído de forma laxa: cada elemento llega sin validar y las demás claves se ignoran. Si el cuerpo no es un objeto JSON con una lista `events`, responde `422 invalid_request`; con más de 100 eventos, `422 too_many_events`.
- **Validación por evento:**
  1. el envelope, con `TelemetryEvent.model_validate` (el modelo de la fase de captura, sin cambios): `eventId`, `timestamp` (ISO 8601 en UTC con milisegundos), `sessionId`, `userId`, `event_type`, `schemaVersion`, `requestId`, `properties`, `source` y `environment`, sin campos extra;
  2. `properties`, contra el catálogo generado desde `docs/telemetry/event-schemas.json` (`app/domains/telemetry/catalog.py`): el `event_type` debe existir, las obligatorias deben estar, no puede haber claves fuera del allowlist y cada valor debe cumplir las reglas de su propiedad (tipo, `enum`, mínimos y máximos, patrón y longitud; en listas y objetos, también las de cada elemento). El catálogo trae esas reglas ya resueltas, y el generador falla si el esquema usa una palabra clave que el receptor no sabe comprobar. También se rechazan los valores que PostgreSQL no puede guardar (NaN, infinitos, el carácter NUL).
- **Guardado:** `INSERT … VALUES (…), (…) ON CONFLICT (id) DO NOTHING`, una sentencia por lote en una transacción. El `id` de la fila es el `eventId`, así que un reintento o un `sendBeacon` repetido no crea otra fila. Cada evento se convierte en fila como dice la sección 14.2 del plan: `service` sale de `source` (`browser` → `backoffice`), `level`, `value` y `message` salen del catálogo, y `tags` es `properties` más `session_id`, `user_id`, `request_id`, `schema_version` y `environment`.
- **Tipo de contenido:** `application/json` (`fetch`) o `text/plain` (`sendBeacon`, que no puede enviar JSON a otro origen sin una comprobación previa de CORS). Los dos se leen como JSON.
- **Respuesta:** `200 {"received": N, "stored": M, "rejected": R}`, con `N = M + R`, aunque se rechacen todos. Los repetidos cuentan en `stored`, porque ya están guardados. Si la base no puede guardar el lote (caída o falta la tabla), `503 telemetry_storage_unavailable` y no se guarda nada: el backoffice reintenta los 5xx. Un cuerpo de más de 256 KB, `413 batch_too_large`.
- **Log:** una línea por lote en el logger `api.telemetry`, con los recibidos, guardados, repetidos y rechazados, los tipos guardados y, de cada rechazo (hasta 10), la posición, el tipo y el campo que falló. **Nunca copia valores**: los nombres de clave que no parecen un identificador se ocultan.

  ```
  WARNING:  api.telemetry - Lote de telemetría: 3 recibidos, 2 guardados (1 repetidos), 1 rechazados | page_viewed, login_failed | rechazos: events[2] login_failed: properties.email: fuera del allowlist
  ```

- **Catálogo:** después de cambiar `event-schemas.json`, `uv run telemetry-catalog` regenera `catalog.py`. Una prueba falla si no coinciden.
- **CORS:** el navegador llama a este endpoint directamente, sin pasar por el BFF. Por eso es la única ruta con CORS (`app/core/cors.py`): solo admite `POST` desde el origen de `FRONTEND_URL`.

### Tabla `telemetry_events` (fase de almacenamiento)

Los eventos se guardan en la tabla `telemetry_events` de Supabase ([plan de telemetría](../../docs/telemetry/telemetry-plan.md), sección 14): ocho columnas (`id`, `timestamp`, `service`, `event_type`, `level`, `value`, `message` y `tags` en JSONB), índices en `timestamp` y `event_type` y un índice GIN en `tags`.

- **La crea solo la migración.** Hay que ejecutar una vez [`migrations/002_telemetry_events.sql`](./migrations/002_telemetry_events.sql) en el SQL Editor de Supabase. Es idempotente. La API no crea esta tabla al arrancar: su modelo (`app/domains/telemetry/models.py`) tiene un registro propio, fuera del `create_all` de `init_db`, para que no pueda quedar una tabla sin el índice GIN, el trigger ni RLS.
- **Solo inserciones.** La API nunca actualiza ni borra eventos, y en la base un trigger rechaza cualquier `UPDATE`, `DELETE` o `TRUNCATE`. Las purgas excepcionales (retención, derecho de supresión) se hacen a mano, como explica la propia migración.
- **Sin acceso desde la API REST de Supabase.** RLS está activado y sin políticas, y los roles `anon` y `authenticated` no tienen permisos. La API se conecta como `postgres`, que no está sujeto a RLS.

## Reporte técnico de telemetría (`POST /telemetry/report`)

Métricas operacionales calculadas sobre `telemetry_events` para el equipo de ingeniería ([plan de telemetría](../../docs/telemetry/telemetry-plan.md), sección 16). Desde el ticket #DEV-55 es una **tarea asíncrona**: la API valida y resuelve el período (`app/domains/telemetry/report.py`), encola la tarea `telemetry.report` en Redis y responde `202 {"task_id"}` al momento, con la cabecera `Location: /tasks/{task_id}`. El worker de [`services/tasks`](../tasks/README.es.md) llama a las funciones de [`services/telemetry/analysis.py`](../telemetry/README.es.md), que cargan solo esa ventana en SQL y agregan con Pandas. El informe se consulta en `GET /tasks/{task_id}`. Es `POST`, no `GET` como antes, porque crea trabajo.

- **Acceso:** fuera de `/api/v1`, como el receptor, pero **solo para administradores**: 401 sin token y 403 con otro rol. El backoffice lo pide por una ruta propia de su intermediario.
- **Período:** cuerpo JSON opcional con `start_date` y `end_date` (claves desconocidas → 422), en ISO 8601 (`2026-11-14` = 00:00 UTC; `2026-11-14T08:00:00Z`; sin zona = UTC). Sin fechas, los últimos 7 días hasta ahora; solo `end_date`, los 7 días anteriores; solo `start_date`, hasta ahora. Inicio inclusivo y fin exclusivo. Las fechas se validan antes de encolar, con errores 422: `invalid_date`, `invalid_period` (el inicio no es anterior al fin) y `period_too_long` (más de 90 días).
- **Mensaje en la cola:** solo referencias, `{"start", "end", "requested_by"}` (dos fechas ISO 8601 en UTC y el id de quien lo pidió).
- **Resultado (`TelemetryReport`, en `result` de `GET /tasks/{task_id}` con `success`):**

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

  `events_per_day` incluye todos los días del período, con ceros si no hubo eventos. Las tasas son fracciones de 0 a 1.
- **Deduplicación (hace de caché):** la misma petición (`2026-11-14` y `2026-11-14T00:00:00Z` son la misma; sin fechas, la clave es `now`) devuelve el mismo `task_id` mientras su tarea está en cola o en curso y hasta 60 s después de terminar bien, así que la primera consulta ya trae el informe. Tras un fallo, o pasados esos 60 s, se encola una tarea nueva. El registro vive en Redis, compartido entre procesos. Ya no hay caché en memoria ni cabecera `X-Cache`.
- **Fallos:** si Redis no responde o falta `REDIS_URL`, `503 task_queue_unavailable` y una línea de error en `api.telemetry`. Los fallos de la base los gestiona el worker (reintentos y Dead Letter Queue).

## Cola de tareas (`GET /tasks/{task_id}`)

Estado de una tarea encolada (ticket #DEV-55). La API es solo el productor: encola por nombre con `send_task` (paquete [`services/tasks`](../tasks/README.es.md), solo su configuración) y lee el estado del backend de resultados de Redis; nunca ejecuta tareas.

- **Respuesta (`TaskStatus`):** `{"task_id", "status", "result"}`. `status` es `pending` (en cola, también esperando un reintento), `started`, `success` o `failure`. `result` es el resultado con `success`, `{"error": "<tipo>: <primera línea>"}` con `failure` (sin SQL ni traceback; el error completo está en el log del worker y en `ops.task_dead_letters`) y `null` en otro caso.
- **Acceso:** token obligatorio. Solo quien encoló la tarea o un admin; para cualquier otro, y para un id desconocido o caducado (24 h), `404 task_not_found`, sin revelar si existe.
- **Registro en Redis:** al encolar, `brasaland:tasks:owner:{task_id}` (dueño) y, si hay deduplicación, `brasaland:tasks:dedupe:{tarea}:{clave}`, los dos con 24 h, como los resultados.
- **`REDIS_URL`:** opcional para arrancar. Sin ella, la API avisa en el log y estas rutas responden `503 task_queue_unavailable`; el resto funciona. Con ella, el arranque abre las conexiones con Redis para que el primer `202` no espere a conectarse (si Redis no responde, solo lo avisa).

## Esquema `reporting` (pipeline de desempeño de negocio)

Destino del pipeline que produce el "Reporte Semanal de Costo y Merma por Local" ([diseño](../../data/pipelines/PIPELINE_DESIGN.md)). Lo crea solo [`migrations/005_reporting.sql`](./migrations/005_reporting.sql), que necesita la 002 y la 004:

- **`reporting.weekly_location_performance`:** la tabla del briefing, sin cambios, con su `unique (location_id, week_start)` para el upsert.
- **`reporting.pipeline_runs`:** el log de corridas, con un índice único parcial que impide dos corridas activas del mismo pipeline.
- **Rol `reporting_pipeline`:** el pipeline se conecta con él, no con `postgres`. Lee `telemetry_events` y `locations` (con una política de RLS de solo lectura) y solo puede leer, insertar y actualizar en `reporting.*`. La migración lo crea sin login; la contraseña se le da a mano y nunca va en el repositorio.
- **Cerradas a la API REST de Supabase:** RLS activado y ningún permiso para `anon` ni `authenticated`, como las demás.
- **Endpoints:** `GET /reporting/weekly-location-performance`, `GET /reporting/pipeline-runs/latest` y `POST /reporting/pipeline-runs`, fuera de `/api/v1`, en el paquete [`services/reporting`](../reporting/README.es.md) montado en `app/main.py`. El disparo necesita `PREFECT_API_URL` (en Docker, el servicio `prefect-server`); la API no importa Prefect.

**Cómo ejecutarla:**

1. Supabase → SQL Editor → pegar la migración y ejecutarla. Es idempotente. Sus tres consultas finales muestran RLS activado en las dos tablas, los permisos del rol y ninguna fila para `anon` ni `authenticated`.
2. En una consulta aparte, que no se guarda como snippet: `ALTER ROLE reporting_pipeline WITH LOGIN PASSWORD '<contraseña>';`.
3. La cadena de conexión del pipeline es la del Session pooler con ese usuario: `postgresql://reporting_pipeline.<ref>:<contraseña>@aws-<n>-<región>.pooler.supabase.com:5432/postgres`. Va en `REPORTING_DATABASE_URL` o en el bloque `Secret` de Prefect `brasaland-reporting-db`.

## Esquema `ops` (script nocturno de telemetría)

Registro de las ejecuciones del script nocturno (ticket #DEV-53): exporta la telemetría del día anterior a CSV y lanza el pipeline de desempeño de negocio. Lo crea solo [`migrations/006_job_runs.sql`](./migrations/006_job_runs.sql), que necesita la 002. La API no lo usa.

- **`ops.job_runs`:** una fila por ejecución, con `job_name`, `target_date`, `status` (`pending`, `processing`, `completed` o `failed`), `started_at`, `finished_at`, `error_message` y `created_at`. Las restricciones obligan a que cada estado tenga sus datos: `processing` con `started_at`, `completed` y `failed` con `finished_at`, y `failed` con su mensaje.
- **El lock es el estado:** un índice único parcial impide dos filas del mismo job en `processing`, sin tabla ni columna de lock aparte. El índice `(job_name, target_date)` sirve a la comprobación de idempotencia.
- **No es `reporting.pipeline_runs`:** `job_runs` registra la orquestación (export, disparo, lock e idempotencia); el pipeline sigue registrando su ETL en `pipeline_runs`.
- **Rol `nightly_jobs`:** el script se conecta con él. Lee `telemetry_events` (con una política de RLS de solo lectura) y solo puede leer, insertar y actualizar `ops.job_runs`, sin `DELETE`. La migración lo crea sin login; la contraseña se le da a mano y nunca va en el repositorio.
- **Cerrada a la API REST de Supabase:** RLS activado y ningún permiso para `anon` ni `authenticated`, como las demás.

**Cómo ejecutarla:**

1. Supabase → SQL Editor → pegar la migración y ejecutarla. Es idempotente. Sus tres consultas finales muestran RLS activado en `ops.job_runs`, los permisos del rol y ninguna fila para `anon` ni `authenticated`.
2. En una consulta aparte, que no se guarda como snippet: `ALTER ROLE nightly_jobs WITH LOGIN PASSWORD '<contraseña>';`.
3. La cadena de conexión del script es la del Session pooler con ese usuario: `postgresql://nightly_jobs.<ref>:<contraseña>@aws-<n>-<región>.pooler.supabase.com:5432/postgres`. Va en `JOBS_DATABASE_URL`.

## Log de timing

`app/core/timing.py` registra una línea por petición en el logger `api.timing`, con el método, la ruta (sin la query), el estado, la duración dentro de la API y el id de la petición:

```
INFO:     api.timing - GET /api/v1/inventory/products → 200 | 98.6ms | 0f8e7d6c-5b4a-4392-8170-6e5d4c3b2a19
```

**Id de la petición:** el backoffice envía un UUID en `X-Request-Id` por cada llamada, y el BFF lo reenvía. El middleware lo usa si es un UUID válido; si falta o no lo es, crea uno. Además, lo devuelve en la cabecera `X-Request-Id` de la respuesta. Es el `requestId` de los eventos de telemetría: con él, un evento del navegador se une con la línea de log de la misma petición.

Sirve para elegir con datos qué endpoints merecen caché. Los errores no controlados también se registran, como 500. Con `--no-access-log`, uvicorn deja solo estas líneas.

## Errores

Todos los errores responden con el formato `{"error": {"code": "...", "message": "..."}}`. El `code` es estable para que lo lea un programa, y el `message` está en español para mostrarlo al usuario. Los errores de validación, y las reglas de negocio que dependen de un campo (como `location_country_mismatch` en el inventario), añaden `details`, una lista de `{"field", "message"}` que indica qué campo falló y por qué.

| Caso | HTTP | `code` |
|---|---|---|
| No se envió el campo `file` | 400 | `missing_file` |
| El archivo no tiene extensión `.csv` | 415 | `unsupported_file_type` |
| El archivo está vacío | 400 | `empty_file` |
| Supera 5 MB | 413 | `file_too_large` |
| No está en UTF-8 | 422 | `invalid_encoding` |
| Faltan columnas; el mensaje dice cuáles | 422 | `missing_columns` |
| CSV mal formado (por ejemplo, una comilla sin cerrar); el mensaje indica la línea | 422 | `malformed_csv` |
| Solo tiene el encabezado | 422 | `no_records` |
| Export sin análisis previo | 404 | `no_analysis` |
| Proveedor inexistente | 404 | `supplier_not_found` |
| Incidencia inexistente | 404 | `incident_not_found` |
| Cambio de estado que el ciclo de vida no permite | 400 | `invalid_transition` |
| Ya existe un proveedor con ese nombre | 409 | `duplicate_supplier` |
| Falta el token de acceso | 401 | `not_authenticated` |
| Token mal formado, con otra firma o de un usuario eliminado | 401 | `invalid_token` |
| Token caducado | 401 | `token_expired` |
| Token emitido antes del último cambio de contraseña | 401 | `session_revoked` |
| Enlace de restablecimiento no válido, caducado o ya usado | 400 | `invalid_reset_token`, `reset_token_expired`, `reset_token_used` |
| Contraseña actual incorrecta en `change-password` | 400 | `invalid_current_password` |
| Email o contraseña incorrectos en el login | 401 | `invalid_credentials` |
| Cuenta desactivada | 403 | `inactive_user` |
| Acceso a otra cuenta, o una operación solo de admin | 403 | `forbidden` |
| Usuario inexistente (solo lo ve un admin) | 404 | `user_not_found` |
| La cuenta no tiene perfil | 404 | `profile_not_found` |
| Ya existe un usuario con ese email | 409 | `duplicate_email` |
| El login no llega en JSON ni como formulario | 415 | `unsupported_media_type` |
| Petición mal formada o datos que no cumplen el modelo | 422 (400 en el gestor de incidencias) | `invalid_request` (con `details`) |
| Error inesperado del servidor | 500 | `internal_error`, con un mensaje genérico; el detalle solo va al log |

Los 401 incluyen la cabecera `WWW-Authenticate: Bearer`.

El tipo de archivo de incidentes se valida por la extensión, no por el `Content-Type`, porque Windows envía los CSV como `application/vnd.ms-excel`.

Ejemplo de 422:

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

### Comandos de consola

`uv run seed`, `uv run create-admin`, `uv run set-location`, `uv run seed-inventory` y `uv run copy-tinydb` escriben el resultado en `stdout` y los errores en `stderr`, sin traceback, y terminan con código 0 si todo va bien y 1 si falla (`create-admin` termina con 130 si se cancela con Ctrl+C). `create-admin` y `set-location` detectan una base TinyDB que no se puede abrir, que no es un JSON válido (no se modifica) o que no se puede escribir. Los que escriben en Supabase (`seed`, `seed-inventory` y `copy-tinydb`) necesitan `--env-file .env` y detectan que falta `DATABASE_URL` y los fallos de la base (`seed` y `copy-tinydb` piden además la migración 009 si faltan sus tablas); de estos fallos solo muestran el tipo de error, porque el mensaje del driver puede incluir el host o el usuario de la conexión.

`create-admin` y `set-location` muestran la ruta absoluta del archivo TinyDB que usan, a propósito: solo la ve quien opera el servidor, en su propia consola, y como `AUTH_DB_PATH` puede apuntar a cualquier sitio, es la forma de confirmar qué archivo se modificó. La API nunca devuelve esa ruta a un cliente.

## Quién la usa

- **`uis/backoffice`:** a través de su intermediario `app/api/[...path]/route.ts` (patrón BFF), con la variable de servidor `API_BASE_URL=http://localhost:8000/api/v1`. El navegador no llama a la API directamente, así que no hace falta CORS; la única excepción es el receptor de telemetría (ver [Receptor de telemetría](#receptor-de-telemetría-post-telemetryevents)). Lo usan las herramientas `/incidencias` y `/proveedores`, y las vistas de sesión (`/login`, `/register`). Desde el PR 7a el token no llega al navegador: el intermediario lo guarda en una cookie `httpOnly` y lo añade en `Authorization: Bearer` en cada reenvío. La API no cambia: sigue recibiendo el token en esa cabecera.
- **`scripts/incident-report/analyze.py`:** usa las mismas reglas que la API, desde `packages/shared`; no usa HTTP.
- **`scripts/seed_incidents.py`:** carga el histórico del CSV en el gestor de incidencias usando el repositorio de la API (`IncidentRepository`) sobre Supabase; no usa HTTP.

## Diferencias con la consigna del curso

Las consignas piden `/services/api`, con rutas como `/api/incidents/...` o `/suppliers`, y archivos sueltos (`main.py`, `models.py`, `database.py`, `routes/suppliers.py`, `seed.py`). Este servicio sigue la propuesta de arquitectura: `services/brasaland-api/`, un dominio por carpeta y `/api/v1/...`. Lo hace por dos motivos:

- es el contrato acordado para todo el backend: una carpeta por servicio y una sola versión de la API (secciones 2.2 y 3.1);
- un segundo servicio por cada ejercicio duplicaría entornos, puertos y reglas.

La autenticación sigue la misma pauta: el briefing pide `/auth`, `/users` y `/profiles`, y aquí están bajo `/api/v1`. Además, el login acepta formulario además de JSON, y el registro no admite `role`.

El inventario (Hito 5) también: la consigna pide `services/database.py`, `models.py`, `schemas.py` y `routers/inventory.py`, y aquí es el dominio `app/domains/inventory/`, con las rutas en `/api/v1/inventory`. El motor SQLModel tiene su propio módulo (`app/core/database.py`) para no tocar la configuración TinyDB de auth.

Los proveedores y el gestor de incidencias se guardaban en TinyDB, como pedían sus consignas, y pasaron a Supabase en el PR 6. Las razones y lo que cambia para cada consigna están en [`docs/BRIEFING_DIVERGENCES.md`](../../docs/BRIEFING_DIVERGENCES.md#tinydb-a-supabase-pr-6).

Los nombres de archivo de la consigna se conservan dentro del dominio `suppliers`. Desde el navegador, las rutas se ven como en la consigna: el backoffice expone `/api/suppliers` e `/api/incidents/...`, y su intermediario las reenvía a `/api/v1/...`.

Todas las divergencias con los briefings y las consignas, con sus motivos, están en [`docs/BRIEFING_DIVERGENCES.md`](../../docs/BRIEFING_DIVERGENCES.md).
