"""Base de datos del directorio de proveedores: tablas SQLModel en Supabase (PR 6).

Conserva el nombre de la consigna (`database.py`, "inicialización de la base"). Hasta el PR 6 abría
TinyDB (`storage/brasaland-db.json`); ahora define las tablas de Supabase:

- `suppliers`: el directorio, con los campos y valores exactos del briefing.
- `supplier_rate_history`: cada tarifa del proveedor (la del alta y cada `PATCH /rate`), para el
  historial de precios que pide Compras.

**Registro propio**, como `locations` y `stock_thresholds`: el `create_all` de `init_db` no conoce
estos modelos. En Supabase las tablas las crea solo `migrations/009_suppliers_incidents.sql`, con RLS,
sus restricciones y el índice único del nombre. Las pruebas las crean en SQLite con
`SUPPLIERS_METADATA`.

Estas clases no salen de la API: los endpoints responden con los modelos Pydantic de `models.py`.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import registry
from sqlmodel import JSON, Field, Index, SQLModel, text

from app.core.storage import (
    BRASALAND_DB_PATH_ENV as DB_PATH_ENV,
)
from app.core.storage import (
    DEFAULT_BRASALAND_DB_PATH as DEFAULT_DB_PATH,
)
from app.core.storage import (
    get_brasaland_db_path as get_db_path,
)
from app.core.storage import (
    open_db,
)

SUPPLIERS_TABLE = "suppliers"
RATE_HISTORY_TABLE = "supplier_rate_history"
# UUID (TinyDB) de quien registró una tarifa.
USER_UUID_LENGTH = 36


def utc_now() -> datetime:
    return datetime.now(UTC)


class SuppliersBase(SQLModel, registry=registry()):
    """Base con un registro (y un `metadata`) propio, fuera del `create_all` de `init_db`."""


SUPPLIERS_METADATA = SuppliersBase.metadata


class SupplierRow(SuppliersBase, table=True):
    """Un proveedor del directorio. Las restricciones (país, moneda, estado…) están en la migración 009."""

    __tablename__ = SUPPLIERS_TABLE
    # El mismo índice que la migración 009: un nombre no se repite, sin distinguir mayúsculas. La API ya lo
    # comprueba (409), y la base lo garantiza también con dos altas a la vez.
    __table_args__ = (Index("suppliers_name_unique", text("lower(name)"), unique=True),)

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=120)
    country: str
    # Lista de categorías del briefing; jsonb en Supabase.
    categories: list[str] = Field(sa_type=JSON)
    rate_per_unit: float
    currency: str
    status: str
    contact_email: str | None = None
    notes: str | None = Field(default=None, max_length=1000)
    # Fecha (UTC) de la última tarifa; el cambio de estado no la toca.
    updated_at: datetime = Field(default_factory=utc_now)


class SupplierRateRow(SuppliersBase, table=True):
    """Una tarifa registrada de un proveedor."""

    __tablename__ = RATE_HISTORY_TABLE

    id: int | None = Field(default=None, primary_key=True)
    supplier_id: int = Field(foreign_key=f"{SUPPLIERS_TABLE}.id", index=True, ondelete="CASCADE")
    rate_per_unit: float
    currency: str
    recorded_at: datetime = Field(default_factory=utc_now)
    # NULL en la copia desde TinyDB y en el seed.
    recorded_by: str | None = Field(default=None, max_length=USER_UUID_LENGTH)


# Hasta F2 (repositorio sobre SQLModel), el repositorio TinyDB sigue usando estos nombres.
__all__ = [
    "DB_PATH_ENV",
    "DEFAULT_DB_PATH",
    "RATE_HISTORY_TABLE",
    "SUPPLIERS_METADATA",
    "SUPPLIERS_TABLE",
    "SupplierRateRow",
    "SupplierRow",
    "get_db_path",
    "open_db",
]
