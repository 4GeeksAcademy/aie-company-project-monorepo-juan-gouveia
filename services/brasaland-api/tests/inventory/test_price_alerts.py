"""Alertas de precio (`inventory/price_alerts.py`, PR 4): lectura de `ingredient_price_variance_detected`.

Los eventos se guardan directamente en `telemetry_events` (el SQLite de `inventory_engine`), con los
`tags` que deja el receptor. Las entradas y los ingredientes se crean por las rutas del inventario.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event as sa_event
from sqlmodel import Session

from app.domains.inventory.price_alerts import list_price_alerts
from app.domains.inventory.schemas import Country, PriceAlertDirection, PriceAlertWindow, TelemetryEnvironment
from app.domains.telemetry.models import TELEMETRY_METADATA, TelemetryEventRow

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
DEV = TelemetryEnvironment.DEVELOPMENT


@pytest.fixture
def telemetry(inventory_engine):
    """Guarda eventos de variación de precio; cada uno, `days_ago` días antes de NOW."""
    TELEMETRY_METADATA.create_all(inventory_engine)

    def store(
        variance_pct: float,
        *,
        days_ago: float = 1,
        order_id: int = 1,
        product_id: int = 1,
        country: str = "CO",
        environment: str = "development",
        event_type: str = "ingredient_price_variance_detected",
        **changes,
    ) -> None:
        tags = {
            "order_id": order_id,
            "location_id": 3 if country == "CO" else 10,
            "country": country,
            "currency": "COP" if country == "CO" else "USD",
            "product_id": product_id,
            "product_category": "proteína",
            "quantity": 20,
            "unit": "kg",
            "supplier_id": 2,
            "unit_cost": 44000,
            "historical_avg_unit_cost": 38200,
            "variance_pct": variance_pct,
            "threshold_pct": 10,
            "history_window_days": 90,
            "history_sample_size": 3,
            "environment": environment,
            **changes,
        }
        with Session(inventory_engine) as session:
            session.add(
                TelemetryEventRow(
                    id=uuid.uuid4(),
                    timestamp=NOW - timedelta(days=days_ago),
                    service="backoffice",
                    event_type=event_type,
                    level="warn",
                    value=None,
                    tags=tags,
                )
            )
            session.commit()

    return store


@pytest.fixture
def beef_entry(add_ingredient, add_entry):
    """Falda de ternera (ingrediente 1) con una entrada (orden 1) de Carnes del Valle S.A."""
    add_ingredient()
    add_entry(supplier_name="Carnes del Valle S.A.")


def alerts(session, **filters):
    return list_price_alerts(session, environment=filters.pop("environment", DEV), now=NOW, **filters)


def test_an_alert_carries_the_event_data_and_the_names_of_its_product_and_supplier(beef_entry, telemetry, session):
    telemetry(15.18)

    [alert] = alerts(session)

    assert alert.model_dump() == {
        "order_id": 1,
        "timestamp": NOW - timedelta(days=1),
        "location_id": 3,
        "country": Country.CO,
        "currency": "COP",
        "product_id": 1,
        "product_name": "Falda de ternera",
        "product_sku": "BRS-BEEF-001",
        "unit": "kg",
        "supplier_id": 2,
        "supplier_name": "Carnes del Valle S.A.",
        "unit_cost": 44000.0,
        "historical_avg_unit_cost": 38200.0,
        "variance_pct": 15.18,
        "history_sample_size": 3,
    }


def test_by_default_only_rises_like_the_weekly_report(telemetry, session):
    telemetry(15.0, order_id=1)
    telemetry(-21.0, order_id=2)

    assert [alert.order_id for alert in alerts(session)] == [1]


@pytest.mark.parametrize(
    ("direction", "expected"),
    [(PriceAlertDirection.UP, [1]), (PriceAlertDirection.DOWN, [2]), (PriceAlertDirection.ALL, [1, 2])],
)
def test_direction_chooses_rises_drops_or_both(telemetry, session, direction, expected):
    telemetry(15.0, order_id=1, days_ago=1)
    telemetry(-21.0, order_id=2, days_ago=2)

    assert [alert.order_id for alert in alerts(session, direction=direction)] == expected


def test_newest_first(telemetry, session):
    telemetry(12.0, order_id=1, days_ago=5)
    telemetry(13.0, order_id=2, days_ago=1)
    telemetry(14.0, order_id=3, days_ago=3)

    assert [alert.order_id for alert in alerts(session)] == [2, 3, 1]


@pytest.mark.parametrize(("days", "expected"), [(PriceAlertWindow.WEEK, [1]), (PriceAlertWindow.MONTH, [1, 2]), (PriceAlertWindow.QUARTER, [1, 2, 3])])
def test_the_window_counts_back_from_now(telemetry, session, days, expected):
    telemetry(12.0, order_id=1, days_ago=6)
    telemetry(12.0, order_id=2, days_ago=29)
    telemetry(12.0, order_id=3, days_ago=89)
    telemetry(12.0, order_id=4, days_ago=91)

    assert [alert.order_id for alert in alerts(session, days=days)] == expected


def test_only_the_requested_environment(telemetry, session):
    telemetry(12.0, order_id=1, environment="development")
    telemetry(12.0, order_id=2, environment="production")

    assert [alert.order_id for alert in alerts(session)] == [1]
    assert [alert.order_id for alert in alerts(session, environment=TelemetryEnvironment.PRODUCTION)] == [2]


def test_country_filter(telemetry, session):
    telemetry(12.0, order_id=1, country="CO")
    telemetry(12.0, order_id=2, country="US")

    assert [alert.order_id for alert in alerts(session, country=Country.US)] == [2]
    assert len(alerts(session)) == 2


def test_other_events_are_ignored(telemetry, session):
    telemetry(12.0, order_id=1, event_type="inbound_order_created")

    assert alerts(session) == []


def test_an_alert_whose_entry_or_product_no_longer_exist_still_shows_without_names(telemetry, session):
    telemetry(12.0, order_id=99, product_id=77)

    [alert] = alerts(session)

    assert (alert.product_id, alert.product_name, alert.product_sku, alert.supplier_name) == (77, None, None, None)


def test_a_missing_supplier_id_is_null(telemetry, session):
    telemetry(12.0, supplier_id=None)

    assert alerts(session)[0].supplier_id is None


def test_an_event_with_invalid_tags_is_skipped_and_logged(telemetry, session, caplog):
    telemetry(12.0, order_id=1)
    telemetry(13.0, order_id=2, unit_cost="caro")
    caplog.set_level(logging.WARNING, logger="api.inventory")

    assert [alert.order_id for alert in alerts(session)] == [1]
    assert "tags no válidos" in caplog.text


@pytest.mark.parametrize("size", [1, 20])
def test_one_query_for_any_number_of_alerts(telemetry, session, inventory_engine, size):
    for number in range(1, size + 1):
        telemetry(12.0, order_id=number)
    statements = []

    def record(_conn, _cursor, statement, *_args):
        statements.append(statement)

    sa_event.listen(inventory_engine, "before_cursor_execute", record)
    try:
        assert len(alerts(session)) == size
    finally:
        sa_event.remove(inventory_engine, "before_cursor_execute", record)
    assert len(statements) == 1
