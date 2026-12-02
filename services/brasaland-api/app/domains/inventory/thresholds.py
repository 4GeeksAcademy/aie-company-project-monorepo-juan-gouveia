"""Mínimos de stock por local (brecha B3 del plan de telemetría; PR 5, decisión D3).

El mínimo de un ingrediente en un local es el **de su unidad** (`UNIT_MINIMUMS`), salvo que alguien lo
haya cambiado para ese local: esas excepciones son las filas de `stock_thresholds`. Sin fila, vale el
de la unidad, así que un ingrediente nuevo tiene mínimo desde el primer día y la tabla solo guarda lo
que se configuró.

**Registro propio**, como `locations` y `telemetry_events`: el `create_all` de `init_db` no conoce este
modelo. En Supabase la tabla la crea solo `migrations/008_stock_thresholds.sql`, con RLS y sus claves
foráneas; así nunca existe abierta a la API REST de Supabase. Las pruebas la crean en SQLite con
`THRESHOLDS_METADATA`.

Si la tabla no existe (falta la migración) o la base falla, se lanza el 503 `stock_thresholds_unavailable`
y el log pide la migración, como hace el catálogo de locales.
"""

from datetime import datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import registry
from sqlmodel import Field, Session, SQLModel, col, select

from app.core.errors import ApiError
from app.core.logs import console_logger
from app.domains.inventory.models import USER_UUID_LENGTH, utc_now
from app.domains.inventory.schemas import MinSource, Unit

logger = console_logger("api.inventory")

TABLE_NAME = "stock_thresholds"

# Mínimo de cada unidad cuando el local no configuró otro. Son los umbrales de "stock bajo" que el
# backoffice usaba desde el Hito 5 (decisión F4), ahora definidos aquí: 40 kg, 25 litros, 100 unidades.
UNIT_MINIMUMS: dict[Unit, float] = {Unit.KG: 40.0, Unit.LITRO: 25.0, Unit.UNIDAD: 100.0}


class ThresholdsBase(SQLModel, registry=registry()):
    """Base con un registro (y un `metadata`) propio, fuera del `create_all` de `init_db`."""


THRESHOLDS_METADATA = ThresholdsBase.metadata


class StockThreshold(ThresholdsBase, table=True):
    """Mínimo configurado de un ingrediente en un local. Las restricciones están en la migración 008."""

    __tablename__ = TABLE_NAME

    ingredient_id: int = Field(primary_key=True)
    location_id: int = Field(primary_key=True)
    # En la unidad del ingrediente; siempre > 0.
    min_quantity: float
    updated_at: datetime = Field(default_factory=utc_now)
    # UUID (TinyDB) de quien lo cambió por última vez.
    updated_by: str = Field(max_length=USER_UUID_LENGTH)


def unit_minimum(unit: str) -> float:
    return UNIT_MINIMUMS[Unit(unit)]


def minimum_for(unit: str, configured: float | None) -> tuple[float, MinSource]:
    """El mínimo que rige y de dónde sale: el configurado para el local o, si no hay, el de la unidad."""
    if configured is None:
        return unit_minimum(unit), MinSource.UNIT
    return configured, MinSource.CONFIGURED


def unavailable(error: SQLAlchemyError) -> ApiError:
    """Registra el fallo (pidiendo la migración si falta la tabla) y devuelve el 503 para el cliente."""
    driver_error = getattr(error, "orig", None) or error
    detail = str(driver_error).strip()
    lowered = detail.lower()
    if TABLE_NAME in lowered and ("does not exist" in lowered or "no such table" in lowered):
        logger.error(
            "No se pudieron leer los mínimos de stock: falta la tabla stock_thresholds. "
            "Ejecuta services/brasaland-api/migrations/008_stock_thresholds.sql en Supabase."
        )
    else:
        first_line = detail.splitlines()[0] if detail else "sin detalle"
        logger.error(f"No se pudieron leer los mínimos de stock: {type(driver_error).__name__}: {first_line}")
    return ApiError(503, "stock_thresholds_unavailable", "No se pudieron cargar los mínimos de stock. Vuelve a intentarlo.")


def save_minimum(session: Session, *, ingredient_id: int, location_id: int, min_quantity: float, user_uuid: str) -> None:
    """Fija el mínimo de un ingrediente en un local (lo crea o lo cambia) y confirma la transacción."""
    try:
        row = session.get(StockThreshold, (ingredient_id, location_id))
        if row is None:
            row = StockThreshold(ingredient_id=ingredient_id, location_id=location_id, min_quantity=min_quantity, updated_by=user_uuid)
        else:
            row.min_quantity = min_quantity
            row.updated_at = utc_now()
            row.updated_by = user_uuid
        session.add(row)
        session.commit()
    except SQLAlchemyError as error:
        session.rollback()
        raise unavailable(error) from error


def delete_minimum(session: Session, *, ingredient_id: int, location_id: int) -> None:
    """Quita el mínimo configurado (vuelve a regir el de la unidad). Sin fila, no hace nada."""
    try:
        row = session.get(StockThreshold, (ingredient_id, location_id))
        if row is not None:
            session.delete(row)
            session.commit()
    except SQLAlchemyError as error:
        session.rollback()
        raise unavailable(error) from error


def configured_minimums(
    session: Session, *, ingredient_id: int | None = None, location_id: int | None = None
) -> dict[tuple[int, int], float]:
    """Los mínimos configurados, por (ingrediente, local); los filtros acotan la consulta. Una consulta."""
    query = select(StockThreshold)
    if ingredient_id is not None:
        query = query.where(col(StockThreshold.ingredient_id) == ingredient_id)
    if location_id is not None:
        query = query.where(col(StockThreshold.location_id) == location_id)
    try:
        rows = session.exec(query).all()
    except SQLAlchemyError as error:
        raise unavailable(error) from error
    return {(row.ingredient_id, row.location_id): row.min_quantity for row in rows}
