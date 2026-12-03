"""Endpoints del directorio de proveedores. Solo traducen HTTP: validan los modelos Pydantic
(422 antes de tocar la base) y delegan en el repositorio.

Los endpoints son síncronos, como las sesiones de SQLModel; FastAPI los ejecuta en su pool de hilos.
Si la base no responde (o falta la migración 009), responden 503 `suppliers_unavailable`.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, Query, status

from app.core.errors import ApiError
from app.domains.suppliers.dependencies import get_repository
from app.domains.suppliers.exceptions import DuplicateSupplierError, SuppliersUnavailable, unavailable_response
from app.domains.suppliers.models import Category, Country, RateUpdate, StatusUpdate, Supplier, SupplierCreate
from app.domains.suppliers.repository import SupplierRepository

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


def found(supplier: Supplier | None, supplier_id: int) -> Supplier:
    if supplier is None:
        raise not_found(supplier_id)
    return supplier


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
    data: SupplierCreate, repository: SupplierRepository = Depends(get_repository)
) -> Supplier:
    """Registra un proveedor nuevo y lo devuelve con su ID asignado por la base."""
    try:
        with database_errors():
            return repository.create(data)
    except DuplicateSupplierError as error:
        raise ApiError(
            409, "duplicate_supplier", f"Ya existe un proveedor llamado «{error.name}». Actualízalo en lugar de crearlo."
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


@router.get("/{supplier_id}", response_model=Supplier, responses=ERROR_RESPONSES)
def get_supplier(supplier_id: int, repository: SupplierRepository = Depends(get_repository)) -> Supplier:
    """Detalle de un proveedor."""
    with database_errors():
        return found(repository.get(supplier_id), supplier_id)


@router.patch("/{supplier_id}/rate", response_model=Supplier, responses=ERROR_RESPONSES)
def update_rate(
    supplier_id: int, data: RateUpdate, repository: SupplierRepository = Depends(get_repository)
) -> Supplier:
    """Actualiza la tarifa y registra en `updated_at` el timestamp exacto del cambio."""
    with database_errors():
        return found(repository.update_rate(supplier_id, data.rate_per_unit), supplier_id)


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
