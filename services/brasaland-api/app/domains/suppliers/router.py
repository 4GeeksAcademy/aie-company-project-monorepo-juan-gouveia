"""Endpoints del directorio de proveedores. Solo traducen HTTP: validan los modelos Pydantic
(422 antes de tocar la base) y delegan en el repositorio.

Los endpoints son síncronos, como las sesiones de SQLModel; FastAPI los ejecuta en su pool de hilos.
Si la base no responde (o falta la migración 009), responden 503 `suppliers_unavailable`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import TypeVar

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.core.database import get_db
from app.core.errors import ApiError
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
from app.domains.suppliers.purchases import InvalidPeriod, PurchasesSummary, period, purchases
from app.domains.suppliers.repository import SupplierRepository
from app.domains.users.database import AuthStore
from app.domains.users.dependencies import get_auth_store

T = TypeVar("T")

router = APIRouter(prefix="/suppliers", tags=["suppliers"])

UNAVAILABLE = {503: {"description": "La base de datos no respondió (`suppliers_unavailable`)"}}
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


@router.post(
    "",
    response_model=Supplier,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"description": "Ya existe un proveedor con ese nombre (`duplicate_supplier`)"},
        422: ERROR_RESPONSES[422],
        **UNAVAILABLE,
    },
)
def create_supplier(
    data: SupplierCreate,
    repository: SupplierRepository = Depends(get_repository),
    recorded_by: str | None = Depends(get_recorder_id),
) -> Supplier:
    """Registra un proveedor nuevo y lo devuelve con su ID asignado por la base. Su tarifa inicial abre el historial."""
    try:
        with database_errors():
            return repository.create(data, recorded_by=recorded_by)
    except DuplicateSupplierError as error:
        raise ApiError(
            409,
            "duplicate_supplier",
            f"Ya existe un proveedor llamado «{error.name}». Actualízalo en lugar de crearlo.",
        ) from None


@router.get("", response_model=list[Supplier], responses={422: ERROR_RESPONSES[422], **UNAVAILABLE})
def list_suppliers(
    country: Country | None = Query(None, description='Filtra por país: "Colombia" o "USA"'),
    category: Category | None = Query(None, description="Filtra por categoría de producto"),
    repository: SupplierRepository = Depends(get_repository),
) -> list[Supplier]:
    """Lista los proveedores. Sin parámetros devuelve todos; los filtros se pueden combinar."""
    with database_errors():
        return repository.list(country=country, category=category)


# Antes de /{supplier_id}, para que "purchases" no se interprete como un ID.
@router.get(
    "/purchases",
    response_model=PurchasesSummary,
    responses={422: {"description": "Período no válido (`invalid_period` o `invalid_request`)"}, **UNAVAILABLE},
)
def supplier_purchases(
    start: date | None = Query(None, description="Primer día (UTC), incluido; por defecto, 30 días antes de `end`"),
    end: date | None = Query(None, description="Último día (UTC), incluido; por defecto, hoy"),
    supplier_id: int | None = Query(None, description="Solo este proveedor del directorio"),
    session: Session = Depends(get_db),
) -> PurchasesSummary:
    """Compras consolidadas por proveedor en el período (entradas del inventario), con el gasto por moneda.

    Sin conversión entre COP y USD. Las entradas sin coste se cuentan, pero no suman gasto; las que no
    están unidas al directorio salen con el nombre registrado y `supplier_id` null.
    """
    try:
        first, last = period(start, end)
    except InvalidPeriod as error:
        raise ApiError(422, "invalid_period", str(error)) from None
    with database_errors():
        try:
            return purchases(session, first, last, supplier_id)
        except SQLAlchemyError as error:
            raise SuppliersUnavailable(error) from error


@router.get("/{supplier_id}", response_model=Supplier, responses=ERROR_RESPONSES)
def get_supplier(supplier_id: int, repository: SupplierRepository = Depends(get_repository)) -> Supplier:
    """Detalle de un proveedor."""
    with database_errors():
        return found(repository.get(supplier_id), supplier_id)


@router.patch("/{supplier_id}/rate", response_model=Supplier, responses=ERROR_RESPONSES)
def update_rate(
    supplier_id: int,
    data: RateUpdate,
    repository: SupplierRepository = Depends(get_repository),
    recorded_by: str | None = Depends(get_recorder_id),
) -> Supplier:
    """Actualiza la tarifa, registra en `updated_at` el timestamp exacto del cambio y lo añade al historial."""
    with database_errors():
        return found(repository.update_rate(supplier_id, data.rate_per_unit, recorded_by=recorded_by), supplier_id)


@router.get("/{supplier_id}/rate-history", response_model=list[RateChange], responses=ERROR_RESPONSES)
def rate_history(
    supplier_id: int,
    repository: SupplierRepository = Depends(get_repository),
    store: AuthStore = Depends(get_auth_store),
) -> list[RateChange]:
    """Historial de tarifas del proveedor, de la más reciente a la más antigua.

    Empieza con la copia desde TinyDB (la tarifa vigente entonces) o con el alta; TinyDB no guardaba las anteriores.
    `recorded_by_name` es el nombre del perfil de quien la registró (los usuarios siguen en TinyDB).
    """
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


@router.patch("/{supplier_id}/status", response_model=Supplier, responses=ERROR_RESPONSES)
def update_status(
    supplier_id: int, data: StatusUpdate, repository: SupplierRepository = Depends(get_repository)
) -> Supplier:
    """Activa o suspende un proveedor. No modifica `updated_at` (fecha de la última tarifa)."""
    with database_errors():
        return found(repository.update_status(supplier_id, data.status), supplier_id)


@router.delete("/{supplier_id}", response_model=Supplier, responses=ERROR_RESPONSES)
def delete_supplier(supplier_id: int, repository: SupplierRepository = Depends(get_repository)) -> Supplier:
    """Elimina un proveedor y lo devuelve. Solo para corregir datos erróneos: lo habitual es suspender."""
    with database_errors():
        return found(repository.delete(supplier_id), supplier_id)
