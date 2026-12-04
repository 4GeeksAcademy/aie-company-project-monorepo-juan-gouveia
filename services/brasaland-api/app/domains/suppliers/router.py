"""Endpoints del directorio de proveedores. Solo traducen HTTP: validan los modelos Pydantic
(422 antes de tocar la base) y delegan en el repositorio.

Los endpoints son síncronos, como las sesiones de SQLModel; FastAPI los ejecuta en su pool de hilos.
Si la base no responde (o falta la migración 009), responden 503 `suppliers_unavailable`.

- Consultar el directorio y el historial de tarifas: cualquier cuenta con sesión. Dar de alta, cambiar la
  tarifa o el estado y borrar: solo admin o gerente (matriz de permisos D6 del PR 7b), con 403 `forbidden`.
- Permisos por país (PR 10): todo lo anterior, solo con proveedores de los países que ve la cuenta. La lista
  se limita a ellos; un proveedor de otro país pedido por su ID (detalle, historial, tarifa, estado o
  borrado) o dado de alta en otro país responde 403 `country_not_allowed`. El directorio guarda
  `"Colombia"` / `"USA"` (briefing); se traducen a `CO` / `US` con `app.core.countries`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TypeVar

from fastapi import APIRouter, Depends, Query, status

from app.core.countries import (
    CODE_SUPPLIER_COUNTRIES,
    SUPPLIER_COUNTRY_CODES,
    CountryCode,
    ensure_country_visible,
    scope_country,
)
from app.core.errors import ApiError
from app.domains.auth.dependencies import get_visible_countries, require_manager_or_admin
from app.domains.suppliers.dependencies import get_recorder_id, get_repository
from app.domains.suppliers.exceptions import DuplicateSupplierError, SuppliersUnavailable, unavailable_response
from app.domains.suppliers.models import (
    Category,
    Country,
    RateChange,
    RateUpdate,
    StatusUpdate,
    Supplier,
    SupplierCreate,
)
from app.domains.suppliers.repository import SupplierRepository
from app.domains.users.database import AuthStore
from app.domains.users.dependencies import get_auth_store
from app.domains.users.models import User

T = TypeVar("T")

router = APIRouter(prefix="/suppliers", tags=["suppliers"])

UNAVAILABLE = {503: {"description": "La base de datos no respondió (`suppliers_unavailable`)"}}
FORBIDDEN = {
    403: {
        "description": "Solo administradores y gerentes (`forbidden`), y solo con proveedores de los países que ve "
        "la cuenta (`country_not_allowed`)"
    }
}
COUNTRY = {403: {"description": "El proveedor es de un país que la cuenta no ve (`country_not_allowed`)"}}
ERROR_RESPONSES = {
    404: {"description": "No existe ningún proveedor con ese ID (`supplier_not_found`)"},
    422: {"description": "Entrada inválida (`invalid_request`, con `details` por campo)"},
    **UNAVAILABLE,
}


@contextmanager
def database_errors() -> Iterator[None]:
    """Un fallo de la base es un 503; el detalle solo va al log."""
    try:
        yield
    except SuppliersUnavailable as error:
        raise unavailable_response(error) from None


def not_found(supplier_id: int) -> ApiError:
    return ApiError(404, "supplier_not_found", f"No existe ningún proveedor con el ID {supplier_id}.")


def found(result: T | None, supplier_id: int) -> T:
    """El resultado, o 404 si el proveedor no existe (None)."""
    if result is None:
        raise not_found(supplier_id)
    return result


def ensure_supplier_country(country: Country, visible: list[CountryCode]) -> None:
    """403 `country_not_allowed` si el país del directorio (`Colombia` / `USA`) no lo ve la cuenta."""
    ensure_country_visible(SUPPLIER_COUNTRY_CODES[country], visible)


def visible_supplier(repository: SupplierRepository, supplier_id: int, visible: list[CountryCode]) -> Supplier:
    """El proveedor: 404 si no existe, 403 `country_not_allowed` si es de un país que la cuenta no ve."""
    with database_errors():
        supplier = found(repository.get(supplier_id), supplier_id)
    ensure_supplier_country(supplier.country, visible)
    return supplier


@router.post(
    "",
    response_model=Supplier,
    status_code=status.HTTP_201_CREATED,
    responses={
        **FORBIDDEN,
        409: {"description": "Ya existe un proveedor con ese nombre (`duplicate_supplier`)"},
        422: ERROR_RESPONSES[422],
        **UNAVAILABLE,
    },
)
def create_supplier(
    data: SupplierCreate,
    _editor: User = Depends(require_manager_or_admin),
    visible: list[CountryCode] = Depends(get_visible_countries),
    repository: SupplierRepository = Depends(get_repository),
    recorded_by: str | None = Depends(get_recorder_id),
) -> Supplier:
    """Registra un proveedor nuevo y lo devuelve con su ID asignado por la base. Su tarifa inicial abre el historial.
    Solo en un país que la cuenta ve (PR 10)."""
    ensure_supplier_country(data.country, visible)
    try:
        with database_errors():
            return repository.create(data, recorded_by=recorded_by)
    except DuplicateSupplierError as error:
        raise ApiError(
            409,
            "duplicate_supplier",
            f"Ya existe un proveedor llamado «{error.name}». Actualízalo en lugar de crearlo.",
        ) from None


@router.get(
    "",
    response_model=list[Supplier],
    responses={
        403: {
            "description": "El país pedido no lo ve la cuenta (`country_not_allowed`), o la cuenta no tiene local y "
            "por tanto país (`country_not_assigned`)"
        },
        422: ERROR_RESPONSES[422],
        **UNAVAILABLE,
    },
)
def list_suppliers(
    country: Country | None = Query(None, description='Filtra por país: "Colombia" o "USA"'),
    category: Category | None = Query(None, description="Filtra por categoría de producto"),
    visible: list[CountryCode] = Depends(get_visible_countries),
    repository: SupplierRepository = Depends(get_repository),
) -> list[Supplier]:
    """Lista los proveedores. Sin parámetros devuelve todos los de los países que ve la cuenta (PR 10); los
    filtros se pueden combinar."""
    scoped = scope_country(SUPPLIER_COUNTRY_CODES[country] if country is not None else None, visible)
    with database_errors():
        return repository.list(
            country=Country(CODE_SUPPLIER_COUNTRIES[scoped]) if scoped is not None else None, category=category
        )


@router.get("/{supplier_id}", response_model=Supplier, responses={**COUNTRY, **ERROR_RESPONSES})
def get_supplier(
    supplier_id: int,
    visible: list[CountryCode] = Depends(get_visible_countries),
    repository: SupplierRepository = Depends(get_repository),
) -> Supplier:
    """Detalle de un proveedor."""
    return visible_supplier(repository, supplier_id, visible)


@router.patch("/{supplier_id}/rate", response_model=Supplier, responses={**FORBIDDEN, **ERROR_RESPONSES})
def update_rate(
    supplier_id: int,
    data: RateUpdate,
    _editor: User = Depends(require_manager_or_admin),
    visible: list[CountryCode] = Depends(get_visible_countries),
    repository: SupplierRepository = Depends(get_repository),
    recorded_by: str | None = Depends(get_recorder_id),
) -> Supplier:
    """Actualiza la tarifa, registra en `updated_at` el timestamp exacto del cambio y lo añade al historial."""
    visible_supplier(repository, supplier_id, visible)
    with database_errors():
        return found(repository.update_rate(supplier_id, data.rate_per_unit, recorded_by=recorded_by), supplier_id)


@router.get(
    "/{supplier_id}/rate-history", response_model=list[RateChange], responses={**COUNTRY, **ERROR_RESPONSES}
)
def rate_history(
    supplier_id: int,
    visible: list[CountryCode] = Depends(get_visible_countries),
    repository: SupplierRepository = Depends(get_repository),
    store: AuthStore = Depends(get_auth_store),
) -> list[RateChange]:
    """Historial de tarifas del proveedor, de la más reciente a la más antigua.

    Empieza con la copia desde TinyDB (la tarifa vigente entonces) o con el alta; TinyDB no guardaba las anteriores.
    `recorded_by_name` es el nombre del perfil de quien la registró (los usuarios siguen en TinyDB).
    """
    visible_supplier(repository, supplier_id, visible)
    with database_errors():
        history = found(repository.rate_history(supplier_id), supplier_id)
    names: dict[str, str | None] = {}
    for change in history:
        if change.recorded_by is None:
            continue
        if change.recorded_by not in names:
            profile = store.profiles.get_by_user_id(change.recorded_by)
            names[change.recorded_by] = profile.name if profile else None
        change.recorded_by_name = names[change.recorded_by]
    return history


@router.patch("/{supplier_id}/status", response_model=Supplier, responses={**FORBIDDEN, **ERROR_RESPONSES})
def update_status(
    supplier_id: int,
    data: StatusUpdate,
    _editor: User = Depends(require_manager_or_admin),
    visible: list[CountryCode] = Depends(get_visible_countries),
    repository: SupplierRepository = Depends(get_repository),
) -> Supplier:
    """Activa o suspende un proveedor. No modifica `updated_at` (fecha de la última tarifa)."""
    visible_supplier(repository, supplier_id, visible)
    with database_errors():
        return found(repository.update_status(supplier_id, data.status), supplier_id)


@router.delete("/{supplier_id}", response_model=Supplier, responses={**FORBIDDEN, **ERROR_RESPONSES})
def delete_supplier(
    supplier_id: int,
    _editor: User = Depends(require_manager_or_admin),
    visible: list[CountryCode] = Depends(get_visible_countries),
    repository: SupplierRepository = Depends(get_repository),
) -> Supplier:
    """Elimina un proveedor y lo devuelve. Solo para corregir datos erróneos: lo habitual es suspender."""
    visible_supplier(repository, supplier_id, visible)
    with database_errors():
        return found(repository.delete(supplier_id), supplier_id)
