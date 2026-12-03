"""Compras consolidadas por proveedor (PR 6, decisión 4): `GET /suppliers/purchases`.

Responde a lo que pide Compras en CONTEXT ("visibilidad consolidada de compras para facilitar
negociaciones centralizadas en ambos mercados"): cuánto se compró a cada proveedor en un período, con
las entradas del inventario.

- **Una fila por proveedor y moneda.** El gasto es la suma de `quantity × unit_cost` de sus entradas,
  en la moneda del ingrediente (COP en Colombia, USD en Estados Unidos). Las monedas no se suman entre
  sí: sin conversión, como el reporte semanal.
- **Entradas sin coste.** Las anteriores a la brecha B5 no tienen `unit_cost`: se cuentan aparte
  (`entries_without_cost`) y no suman gasto.
- **Entradas sin proveedor del directorio.** Si el nombre de la entrada no está en el directorio,
  `supplier_id` es NULL: salen en su propia fila, con el nombre tal como se registró, para que se vean.
- **Período:** de `start` a `end`, los dos incluidos, por fecha UTC de la entrada. Por defecto, los
  últimos 30 días. Como máximo, 366.
"""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta

from pydantic import BaseModel, Field
from sqlmodel import Session, col, func, select

from app.domains.inventory.models import Ingredient, IngredientEntry
from app.domains.suppliers.database import SupplierRow
from app.domains.suppliers.models import Currency

DEFAULT_DAYS = 30
MAX_DAYS = 366
# Moneda de cada mercado del inventario (país del ingrediente).
CURRENCY_BY_MARKET = {"CO": Currency.COP, "US": Currency.USD}


class PurchaseLine(BaseModel):
    supplier_id: int | None = Field(description="Proveedor del directorio; null si la entrada no está unida a él")
    supplier_name: str = Field(description="Nombre del directorio o, sin proveedor, el registrado en la entrada")
    currency: Currency = Field(description="Moneda del gasto (la del país del ingrediente)")
    entries: int = Field(description="Entradas del período")
    entries_without_cost: int = Field(description="Entradas sin coste por unidad (anteriores a B5): no suman gasto")
    spend: float = Field(description="Gasto del período: suma de cantidad × coste por unidad, en `currency`")
    last_entry_at: datetime = Field(description="Última entrada del período (UTC)")


class PurchasesSummary(BaseModel):
    start: date = Field(description="Primer día del período (UTC), incluido")
    end: date = Field(description="Último día del período (UTC), incluido")
    totals: dict[Currency, float] = Field(description="Gasto total por moneda; las dos monedas siempre presentes")
    suppliers: list[PurchaseLine] = Field(description="Por moneda y de mayor a menor gasto")


class InvalidPeriod(ValueError):
    """El período no es válido; el mensaje dice por qué."""


def period(start: date | None, end: date | None, today: date | None = None) -> tuple[date, date]:
    """Completa y valida el período: por defecto, los últimos 30 días hasta hoy (UTC)."""
    end = end or (today or datetime.now(UTC).date())
    start = start or end - timedelta(days=DEFAULT_DAYS - 1)
    if start > end:
        raise InvalidPeriod("La fecha de inicio no puede ser posterior a la de fin.")
    if (end - start).days + 1 > MAX_DAYS:
        raise InvalidPeriod(f"El período no puede pasar de {MAX_DAYS} días.")
    return start, end


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def purchases(session: Session, start: date, end: date, supplier_id: int | None = None) -> PurchasesSummary:
    """El resumen del período, en una consulta agrupada por proveedor, nombre y mercado."""
    since = datetime.combine(start, time.min, tzinfo=UTC)
    until = datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC)
    cost = col(IngredientEntry.quantity) * col(IngredientEntry.unit_cost)
    statement = (
        select(
            col(IngredientEntry.supplier_id),
            col(SupplierRow.name),
            col(IngredientEntry.supplier_name),
            col(Ingredient.country),
            func.count(),
            func.count(col(IngredientEntry.unit_cost)),
            func.coalesce(func.sum(cost), 0.0),
            func.max(col(IngredientEntry.created_at)),
        )
        .join(Ingredient, col(IngredientEntry.ingredient_id) == col(Ingredient.id))
        .outerjoin(SupplierRow, col(IngredientEntry.supplier_id) == col(SupplierRow.id))
        .where(col(IngredientEntry.created_at) >= since, col(IngredientEntry.created_at) < until)
        .group_by(
            col(IngredientEntry.supplier_id),
            col(SupplierRow.name),
            col(IngredientEntry.supplier_name),
            col(Ingredient.country),
        )
    )
    if supplier_id is not None:
        statement = statement.where(col(IngredientEntry.supplier_id) == supplier_id)

    # Una entrada unida a un proveedor puede llevar su nombre con otras mayúsculas: se juntan por ID.
    lines: dict[tuple, dict] = defaultdict(lambda: {"entries": 0, "with_cost": 0, "spend": 0.0, "last": None})
    for linked_id, directory_name, entry_name, market, entries, with_cost, spend, last in session.exec(statement).all():
        currency = CURRENCY_BY_MARKET[market]
        key = (linked_id, linked_id is None and entry_name.strip(), currency)
        line = lines[key]
        line["name"] = directory_name or entry_name.strip()
        line["entries"] += entries
        line["with_cost"] += with_cost
        line["spend"] += float(spend)
        line["last"] = max(filter(None, (line["last"], as_utc(last))))

    suppliers = [
        PurchaseLine(
            supplier_id=linked_id,
            supplier_name=line["name"],
            currency=currency,
            entries=line["entries"],
            entries_without_cost=line["entries"] - line["with_cost"],
            spend=round(line["spend"], 2),
            last_entry_at=line["last"],
        )
        for (linked_id, _, currency), line in lines.items()
    ]
    suppliers.sort(key=lambda line: (line.currency.value, -line.spend, line.supplier_name))
    totals = {currency: 0.0 for currency in Currency}
    for line in suppliers:
        totals[line.currency] = round(totals[line.currency] + line.spend, 2)
    return PurchasesSummary(start=start, end=end, totals=totals, suppliers=suppliers)
