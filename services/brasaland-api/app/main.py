"""Punto de entrada de la API: crea la aplicación y registra los routers de cada dominio."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from app.core.config import API_PREFIX, frontend_origin, get_settings
from app.core.cors import PathScopedCORSMiddleware
from app.core.database import get_engine, init_db
from app.core.errors import ApiError, register_error_handlers
from app.core.timing import register_timing_middleware
from app.domains.auth.dependencies import get_current_user, remember_visible_countries, require_manager_or_admin
from app.domains.auth.router import router as auth_router
from app.domains.incidents.manager_router import router as incident_manager_router
from app.domains.incidents.router import router as incidents_router
from app.domains.inventory.router import router as inventory_router
from app.domains.locations.router import router as locations_router
from app.domains.procurement.router import router as procurement_router
from app.domains.profiles.router import router as profiles_router
from app.domains.suppliers.exceptions import SuppliersUnavailable
from app.domains.suppliers.repository import SupplierRepository
from app.domains.suppliers.router import router as suppliers_router
from app.domains.suppliers.seed import seed_if_empty
from app.domains.tasks.dependencies import get_task_queue, queue_configured
from app.domains.tasks.queue import TaskQueueUnavailable
from app.domains.tasks.router import router as tasks_router
from app.domains.telemetry.router import router as telemetry_router
from app.domains.users.router import router as users_router
from brasaland_reporting.router import router as reporting_router

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Sin SECRET_KEY ni ACCESS_TOKEN_EXPIRE_MINUTES válidas, la API no arranca (ConfigError dice cuál falta).
    settings = get_settings()
    if not settings.email_enabled:
        # AUTH-03: sin clave de Resend la API funciona, pero no envía los enlaces de restablecimiento.
        logger.warning("Envío de correos desactivado: falta RESEND_API_KEY. /auth/forgot-password no enviará enlaces.")
    # Captura de telemetría: la URL del receptor se declara desde ya, aunque la API todavía no emite eventos.
    if settings.telemetry_endpoint:
        logger.info("Receptor de telemetría: %s (la API aún no envía eventos).", settings.telemetry_endpoint)
    # Cola de tareas (#DEV-55): sin REDIS_URL la API funciona, pero no encola el reporte de telemetría
    # ni consulta tareas (503 task_queue_unavailable).
    if not queue_configured():
        logger.warning("Cola de tareas desactivada: falta REDIS_URL. POST /telemetry/report y GET /tasks darán 503.")
    elif get_task_queue not in app.dependency_overrides:
        # Conexiones abiertas desde el arranque: el primer 202 no paga la conexión con Redis. Si Redis no
        # responde, la API arranca igual y lo reintenta en cada petición a la cola.
        try:
            get_task_queue().warm_up()
        except (ApiError, TaskQueueUnavailable) as error:
            logger.warning("Cola de tareas sin conexión al arrancar: %s", error)

    # Inventario (Hito 5): sin DATABASE_URL la API no arranca. Crea en Supabase las tablas que falten.
    # Las pruebas sustituyen get_engine por un SQLite temporal.
    engine = app.dependency_overrides.get(get_engine, get_engine)()
    init_db(engine)

    # El directorio de proveedores nunca arranca vacío: si la tabla no tiene datos, se siembra. Sus tablas
    # las crea la migración 009 (PR 6): si falta, la API arranca igual y sus rutas responden 503.
    try:
        result = seed_if_empty(SupplierRepository(engine))
    except SuppliersUnavailable as error:
        logger.warning("No se pudo comprobar el directorio de proveedores al arrancar: %s", error.reason)
    else:
        if result is not None:
            logger.info("Directorio de proveedores sembrado: %s proveedores insertados.", result.inserted)
    yield


app = FastAPI(title="Brasaland API", version="0.1.0", lifespan=lifespan)
register_error_handlers(app)
# Caching: una línea de log por petición con su duración (logger "api.timing"), para medir antes de cachear.
register_timing_middleware(app)
# Rutas con datos sensibles: todas exigen un token válido (AUTH-01). Sin token, 401.
PROTECTED = [Depends(get_current_user)]
app.include_router(incidents_router, prefix=API_PREFIX, dependencies=PROTECTED)
# Gestor de incidencias centralizado: mismo prefijo /incidents que el analizador del CSV.
app.include_router(incident_manager_router, prefix=API_PREFIX, dependencies=PROTECTED)
app.include_router(suppliers_router, prefix=API_PREFIX, dependencies=PROTECTED)
# Compras (PR 6): compras consolidadas por proveedor, a partir de las entradas del inventario. Solo admin o
# gerente (matriz de permisos D6 del PR 7b); la guarda incluye la de PROTECTED. Después se guardan los países
# visibles de la cuenta (PR 10): compras no puede importar `auth` y los lee de `request.state`.
app.include_router(
    procurement_router,
    prefix=API_PREFIX,
    dependencies=[Depends(require_manager_or_admin), Depends(remember_visible_countries)],
)
# Inventario (Hito 5): APIRouter con prefijo /inventory, datos en Supabase. Todas sus rutas exigen token.
app.include_router(inventory_router, prefix=API_PREFIX, dependencies=PROTECTED)
# Catálogo de los 14 locales (tabla `locations`, migración 004): solo lectura y con token.
app.include_router(locations_router, prefix=API_PREFIX, dependencies=PROTECTED)
# Autenticación (AUTH-01): login, usuarios (solo credenciales) y perfiles. AUTH-03 añade a /auth el
# restablecimiento (público) y el cambio (protegido) de contraseña.
app.include_router(auth_router, prefix=API_PREFIX)
app.include_router(users_router, prefix=API_PREFIX)
app.include_router(profiles_router, prefix=API_PREFIX)
# Telemetría (fase de captura): receptor provisional POST /telemetry/events, fuera de /api/v1 y público,
# como /health. El navegador lo llama directamente (también con sendBeacon), así que es la única ruta
# con CORS, y solo para el origen del backoffice.
app.include_router(telemetry_router)
# Reporte de negocio (pipeline de desempeño, services/reporting): las tres rutas del briefing, fuera de
# /api/v1 como las de telemetría. Lecturas para admin y manager; el disparo de corridas, solo admin.
app.include_router(reporting_router)
# Cola de tareas (#DEV-55): GET /tasks/{task_id}, en la raíz como /telemetry y /reporting, con token.
app.include_router(tasks_router, dependencies=PROTECTED)
app.add_middleware(
    PathScopedCORSMiddleware,
    path_prefix=telemetry_router.prefix,
    allow_origins=[frontend_origin()],
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


class HealthResponse(BaseModel):
    """Respuesta de GET /health. Solo el estado: ni versión, ni dependencias, ni datos de la base."""

    status: Literal["ok"] = Field(description='Siempre "ok" si el servicio responde')


@app.get("/health", tags=["health"], response_model=HealthResponse)
def health() -> HealthResponse:
    """Comprueba que el servicio responde. Fuera de /api/v1 y pública: no expone datos (propuesta 3.4)."""
    return HealthResponse(status="ok")
