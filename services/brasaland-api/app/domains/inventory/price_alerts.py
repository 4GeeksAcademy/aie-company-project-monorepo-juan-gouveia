"""Alertas de precio del inventario (PR 4): los eventos `ingredient_price_variance_detected`.

La regla que decide si una entrada es una alerta (más del 10 % frente a la media de 90 días del mismo
producto y proveedor, con al menos 3 entradas) la aplica el backoffice al registrar la entrada, y el
evento queda en `telemetry_events` (decisión D1 del plan). Aquí solo se leen esos eventos, los mismos
que cuenta el KPI `price_alert_events_count` del reporte semanal: los dos números cuadran.

- **Entorno:** cada backoffice pide los eventos de su entorno (`tags.environment`, decisión D6), como
  el pipeline del reporte: las pruebas en desarrollo no se mezclan con los datos reales.
- **Sentido:** `up` son las subidas (`variance_pct > 0`), como el KPI; `down`, las bajadas; `all`, todas.
- **Nombres:** el evento solo trae ids. Una consulta con `LEFT JOIN` añade el nombre y el SKU del
  ingrediente (`product_id`) y el proveedor tal como se registró en la entrada (`order_id`); si la fila
  ya no existe, la alerta sale igual, sin ese nombre.
- **Sin caché:** una alerta tiene que verse en cuanto se registra la entrada. Con 90 días como máximo,
  el volumen es pequeño y no se pagina.

Solo se usa lo que exporta `sqlmodel` (`select`, `col`): los accesos a `tags` (`tags["clave"].as_float()`)
se traducen a `json_extract` en SQLite y a `->>` en PostgreSQL.
"""

import logging
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlmodel import Session, col, select

from app.domains.inventory.models import Ingredient, IngredientEntry
from app.domains.inventory.schemas import (
    Country,
    PriceAlertDirection,
    PriceAlertRead,
    PriceAlertWindow,
    TelemetryEnvironment,
)
from app.domains.telemetry.models import TelemetryEventRow

logger = logging.getLogger("api.inventory")

EVENT_TYPE = "ingredient_price_variance_detected"

# Propiedades del evento que pasan tal cual a la respuesta (las demás salen de las tablas unidas).
EVENT_FIELDS = (
    "order_id",
    "location_id",
    "country",
    "currency",
    "product_id",
    "unit",
    "supplier_id",
    "unit_cost",
    "historical_avg_unit_cost",
    "variance_pct",
    "history_sample_size",
)


def list_price_alerts(
    session: Session,
    *,
    environment: TelemetryEnvironment,
    days: PriceAlertWindow = PriceAlertWindow.MONTH,
    country: Country | None = None,
    direction: PriceAlertDirection = PriceAlertDirection.UP,
    now: datetime | None = None,
) -> list[PriceAlertRead]:
    """Alertas de precio de los últimos `days` días, de la más reciente a la más antigua. Una consulta."""
    since = (now or datetime.now(UTC)) - timedelta(days=int(days))
    tags = col(TelemetryEventRow.tags)
    variance = tags["variance_pct"].as_float()
    query = (
        select(TelemetryEventRow, col(Ingredient.name), col(Ingredient.sku), col(IngredientEntry.supplier_name))
        .join(IngredientEntry, col(IngredientEntry.id) == tags["order_id"].as_integer(), isouter=True)
        .join(Ingredient, col(Ingredient.id) == tags["product_id"].as_integer(), isouter=True)
        .where(col(TelemetryEventRow.event_type) == EVENT_TYPE)
        .where(col(TelemetryEventRow.timestamp) >= since)
        .where(tags["environment"].as_string() == environment.value)
        .order_by(col(TelemetryEventRow.timestamp).desc())
    )
    if country is not None:
        query = query.where(tags["country"].as_string() == country.value)
    if direction == PriceAlertDirection.UP:
        query = query.where(variance > 0)
    elif direction == PriceAlertDirection.DOWN:
        query = query.where(variance < 0)

    alerts = []
    for event, product_name, product_sku, supplier_name in session.exec(query).all():
        alert = _to_alert(event, product_name, product_sku, supplier_name)
        if alert is not None:
            alerts.append(alert)
    return alerts


def _to_alert(
    event: TelemetryEventRow, product_name: str | None, product_sku: str | None, supplier_name: str | None
) -> PriceAlertRead | None:
    """La alerta de un evento, o None si sus `tags` no son válidos: un evento mal guardado no debe
    impedir que Lucía vea el resto. El receptor ya valida cada evento contra su esquema, así que es
    un caso excepcional, y queda en el log."""
    try:
        return PriceAlertRead(
            **{field: event.tags.get(field) for field in EVENT_FIELDS},
            timestamp=event.timestamp,
            product_name=product_name,
            product_sku=product_sku,
            supplier_name=supplier_name,
        )
    except ValidationError as error:
        logger.warning("Alerta de precio ignorada: el evento %s tiene tags no válidos (%s campos).", event.id, error.error_count())
        return None
