from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import create_engine

from app.core.config import get_settings
from app.core.database import get_engine, init_db
from app.core.email import EmailMessage, get_email_sender
from app.core.security import create_access_token
from app.domains.incidents.database import INCIDENTS_METADATA
from app.domains.incidents.dependencies import get_incident_repository, get_repository
from app.domains.incidents.incident_repository import IncidentRepository
from app.domains.incidents.repository import LastAnalysisRepository
from app.domains.inventory.cache import invalidate_inventory
from app.domains.inventory.thresholds import THRESHOLDS_METADATA
from app.domains.locations.service import locations_cache
from app.domains.suppliers.database import SUPPLIERS_METADATA
from app.domains.suppliers.dependencies import get_repository as get_supplier_repository
from app.domains.suppliers.repository import SupplierRepository
from app.domains.tasks.dependencies import get_task_queue
from app.domains.tasks.queue import TaskQueue
from app.domains.users import service as user_service
from app.domains.users.database import AuthStore
from app.domains.users.dependencies import get_auth_store
from app.domains.users.models import Role, UserCreate, UserUpdate
from app.main import app
from brasaland_pipelines.repository import metadata as reporting_metadata
from brasaland_reporting.router import weekly_cache
from tests.locations.helpers import seed_locations
from tests.tasks.fakes import FakeCelery, FakeRedis

SAMPLE = Path(__file__).resolve().parents[3] / "data" / "raw" / "incidents-brasaland.csv"


TEST_SECRET_KEY = "clave-de-pruebas-solo-para-pytest-0123456789"


@pytest.fixture(autouse=True)
def auth_settings(monkeypatch):
    """Configuración de pruebas: no depende del .env local ni de las variables del sistema."""
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


class FakeEmailSender:
    """Guarda los mensajes en vez de enviarlos: ninguna prueba llama a Resend."""

    def __init__(self):
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


@pytest.fixture(autouse=True)
def email_sender():
    """Emisor de correo falso en todas las pruebas (AUTH-03); `email_sender.sent` tiene lo enviado."""
    sender = FakeEmailSender()
    app.dependency_overrides[get_email_sender] = lambda: sender
    yield sender
    app.dependency_overrides.pop(get_email_sender, None)


@pytest.fixture(autouse=True)
def auth_store(tmp_path):
    """Base TinyDB temporal de usuarios y perfiles: ninguna prueba toca storage/auth-db.json."""
    store = AuthStore.from_path(tmp_path / "auth-test.json")
    app.dependency_overrides[get_auth_store] = lambda: store
    yield store
    app.dependency_overrides.pop(get_auth_store, None)
    store.close()


@pytest.fixture(autouse=True)
def supplier_repository(tmp_path):
    """Base TinyDB temporal en cada prueba: ninguna toca storage/brasaland-db.json.

    Es autouse porque el arranque de la API (lifespan) siembra proveedores, también en las
    pruebas de incidentes.
    """
    repository = SupplierRepository.from_path(tmp_path / "suppliers-test.json")
    app.dependency_overrides[get_supplier_repository] = lambda: repository
    yield repository
    app.dependency_overrides.pop(get_supplier_repository, None)
    repository.close()


@pytest.fixture(autouse=True)
def incident_repository(tmp_path):
    """Gestor de incidencias sobre una base TinyDB temporal: ninguna prueba toca storage/brasaland-db.json."""
    repository = IncidentRepository.from_path(tmp_path / "incidents-test.json")
    app.dependency_overrides[get_incident_repository] = lambda: repository
    yield repository
    app.dependency_overrides.pop(get_incident_repository, None)
    repository.close()


@pytest.fixture(autouse=True)
def inventory_engine(tmp_path):
    """Motor SQLModel sobre un SQLite temporal, con las tablas creadas: ninguna prueba toca Supabase.

    Es autouse porque el arranque de la API (lifespan) crea las tablas de inventario con este motor.
    SQLite no aplica las claves foráneas salvo que se active en cada conexión: el listener lo hace,
    para que las FK se comprueben como en PostgreSQL. Es la única pieza que usa SQLAlchemy
    directamente, y solo en las pruebas.
    """
    engine = create_engine(f"sqlite:///{tmp_path / 'inventory-test.db'}")
    reporting_db = tmp_path / "reporting-test.db"

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        # El esquema `reporting` (migración 005) es otra base adjunta: SQLite no tiene esquemas.
        cursor.execute(f"ATTACH DATABASE '{reporting_db.as_posix()}' AS reporting")
        cursor.close()

    init_db(engine)
    # En Supabase, `locations` la crea y la llena la migración 004 (init_db no la conoce).
    seed_locations(engine)
    # Y `stock_thresholds`, la 008 (mínimos por local; init_db tampoco la conoce).
    THRESHOLDS_METADATA.create_all(engine)
    # Y las de proveedores e incidencias, la 009 (PR 6).
    SUPPLIERS_METADATA.create_all(engine)
    INCIDENTS_METADATA.create_all(engine)
    # Y las tablas de `reporting`, la 005: aquí, las mismas que define data/pipelines.
    reporting_metadata.create_all(engine)
    # Cada prueba tiene su propia base: las cachés en memoria del proceso (inventario, locales y reporte
    # semanal) no pueden arrastrar respuestas de la prueba anterior.
    invalidate_caches()
    app.dependency_overrides[get_engine] = lambda: engine
    yield engine
    app.dependency_overrides.pop(get_engine, None)
    invalidate_caches()
    engine.dispose()


def invalidate_caches() -> None:
    invalidate_inventory()
    locations_cache.invalidate()
    weekly_cache.invalidate()


@pytest.fixture(autouse=True)
def task_queue():
    """Cola de tareas real (`TaskQueue`) sobre Redis y Celery falsos: ninguna prueba toca Redis.

    `task_queue.celery` encola sin worker (`sent`) y `finish` hace de worker; `task_queue.redis` guarda
    los registros de dueño y de deduplicación.
    """
    celery, redis = FakeCelery(), FakeRedis()
    queue = TaskQueue(celery, redis, registry_ttl_seconds=24 * 60 * 60)
    queue.celery, queue.redis = celery, redis  # type: ignore[attr-defined]
    app.dependency_overrides[get_task_queue] = lambda: queue
    yield queue
    app.dependency_overrides.pop(get_task_queue, None)


@pytest.fixture
def client(auth_headers):
    """Cliente de incidentes con un almacén vacío y el token de un usuario autenticado.

    Las rutas de incidentes exigen token (AUTH-01): así las pruebas comprueban su comportamiento
    con una sesión válida.
    """
    repository = LastAnalysisRepository()
    app.dependency_overrides[get_repository] = lambda: repository
    with TestClient(app, headers=auth_headers) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def api():
    """Cliente de la API sin token, sobre las bases temporales de los fixtures autouse."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_user(auth_store):
    """Crea un usuario y devuelve (usuario, cabeceras con su token). Por defecto, rol `user` y sin local;
    `location_id` le asigna uno (PR 5, D4)."""

    def factory(
        email: str = "ana@brasaland.com",
        role: Role = Role.USER,
        password: str = "parrilla-segura",
        location_id: int | None = None,
        **profile,
    ):
        user, _ = user_service.create_user(auth_store, UserCreate(email=email, password=password, **profile), role=role)
        if location_id is not None:
            user = user_service.update_user(auth_store, user.id, UserUpdate(location_id=location_id))
        return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}

    return factory


@pytest.fixture
def auth_headers(make_user):
    """Cabeceras con el token de un usuario normal (rol `user`), para llamar a rutas protegidas."""
    _, headers = make_user("equipo@brasaland.com")
    return headers


@pytest.fixture
def sample_upload():
    """El CSV del briefing como archivo subido."""
    return {"file": (SAMPLE.name, SAMPLE.read_bytes(), "text/csv")}
