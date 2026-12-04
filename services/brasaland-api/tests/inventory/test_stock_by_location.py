"""Stock y mínimos por local (PR 5, decisiones D1, D2, D3 y D6).

- `current_stock` sigue siendo el total del ingrediente (regla 1 del briefing); `stock_by_location`
  lo reparte por local, con el mínimo de cada uno.
- La regla del 400 compara con el stock del local de la salida: una cocina no consume lo que está en
  otro local.
- El mínimo es el de la unidad salvo que el local tenga uno configurado (`stock_thresholds`).
- La respuesta de la salida dice el stock del local antes y después y su mínimo.
"""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlmodel import func, select

from app.domains.inventory.models import IngredientExit
from app.domains.inventory.router import get_product
from app.domains.inventory.schemas import Country, IngredientExitCreated, MinSource
from app.domains.inventory.service import list_ingredients
from app.domains.inventory.thresholds import UNIT_MINIMUMS, StockThreshold
from tests.helpers import ALL_COUNTRIES, raises_api_error
from tests.inventory.helpers import USER_UUID

CENTRO = 1  # Medellín Centro (CO)
LAURELES = 2  # Medellín Laureles (CO)
DORAL = 10  # Miami Doral (US)


def exits(session) -> int:
    return session.exec(select(func.count()).select_from(IngredientExit)).one()


def configure(session, *, ingredient_id: int, location_id: int, min_quantity: float) -> None:
    session.add(
        StockThreshold(ingredient_id=ingredient_id, location_id=location_id, min_quantity=min_quantity, updated_by=USER_UUID)
    )
    session.commit()


def stocks(product) -> list[tuple[int, float]]:
    return [(item.location_id, item.stock) for item in product.stock_by_location]


# --- Regla del 400 por local -----------------------------------------------------------------


def test_an_exit_cannot_use_the_stock_of_another_location(add_ingredient, add_entry, add_exit, session):
    add_ingredient()
    add_entry(quantity=50.0, location_id=CENTRO)

    with raises_api_error(400, "insufficient_stock") as info:
        add_exit(quantity=3.0, location_id=LAURELES)

    assert info.value.message == (
        "Stock insuficiente para el ingrediente 'Falda de ternera' en Medellín Laureles. Disponible: 0, solicitado: 3."
    )
    assert exits(session) == 0
    assert get_product(1, visible=ALL_COUNTRIES, session=session).current_stock == 50.0


def test_each_location_consumes_its_own_stock(add_ingredient, add_entry, add_exit, session):
    add_ingredient()
    add_entry(quantity=50.0, location_id=CENTRO)
    add_entry(quantity=10.0, location_id=LAURELES)

    add_exit(quantity=10.0, location_id=LAURELES)
    with raises_api_error(400, "insufficient_stock"):
        add_exit(quantity=0.5, location_id=LAURELES)

    assert stocks(get_product(1, visible=ALL_COUNTRIES, session=session)) == [(CENTRO, 50.0), (LAURELES, 0.0)]


# --- Lecturas ---------------------------------------------------------------------------------


def test_without_location_the_breakdown_lists_the_locations_with_orders(add_ingredient, add_entry, add_exit, session):
    add_ingredient()
    add_ingredient(name="Yuca", sku="BRS-PROD-001", category="produce")
    add_entry(ingredient_id=1, quantity=20.0, location_id=LAURELES)
    add_entry(ingredient_id=1, quantity=30.0, location_id=CENTRO)
    add_exit(ingredient_id=1, quantity=5.0, location_id=CENTRO)

    beef, yuca = list_ingredients(session)

    assert beef.current_stock == 45.0
    assert stocks(beef) == [(CENTRO, 25.0), (LAURELES, 20.0)]
    assert stocks(yuca) == []


def test_with_location_only_its_country_and_its_stock_even_without_orders(add_ingredient, add_entry, session):
    add_ingredient()
    add_ingredient(name="Costilla de cerdo", sku="BRS-PORK-001", country="US")
    add_ingredient(name="Chimichurri", sku="BRS-SAUCE-001", unit="litro", category="sauce")
    add_entry(ingredient_id=1, quantity=50.0, location_id=CENTRO)

    products = list_ingredients(session, location_id=LAURELES)

    assert [product.sku for product in products] == ["BRS-BEEF-001", "BRS-SAUCE-001"]
    beef, sauce = products
    # El total no cambia con el filtro de local; el desglose trae solo Laureles, aunque no tenga órdenes.
    assert beef.current_stock == 50.0
    assert [item.model_dump() for item in beef.stock_by_location] == [
        {"location_id": LAURELES, "stock": 0.0, "min_quantity": 40.0, "min_source": MinSource.UNIT}
    ]
    assert sauce.stock_by_location[0].min_quantity == 25.0


def test_country_and_location_filters_combine(add_ingredient, session):
    add_ingredient()
    add_ingredient(name="Costilla de cerdo", sku="BRS-PORK-001", country="US")

    assert list_ingredients(session, Country.US, location_id=CENTRO) == []
    assert [product.sku for product in list_ingredients(session, location_id=DORAL)] == ["BRS-PORK-001"]


def test_one_product_at_a_location(add_ingredient, add_entry, session):
    add_ingredient()
    add_entry(quantity=12.0, location_id=CENTRO)

    assert stocks(get_product(1, location_id=CENTRO, visible=ALL_COUNTRIES, session=session)) == [(CENTRO, 12.0)]
    assert stocks(get_product(1, location_id=LAURELES, visible=ALL_COUNTRIES, session=session)) == [(LAURELES, 0.0)]


def test_a_location_of_another_country_or_unknown_is_422(add_ingredient, session):
    add_ingredient()

    with raises_api_error(422, "location_country_mismatch"):
        get_product(1, location_id=DORAL, visible=ALL_COUNTRIES, session=session)
    with raises_api_error(422, "unknown_location"):
        list_ingredients(session, location_id=99)


def test_negative_stock_from_the_global_rule_is_shown_as_it_is(add_ingredient, add_entry, session):
    # Decisión D2: antes del stock por local, una salida en Laureles podía usar el stock de Centro.
    # Esas órdenes se quedan como están y el desglose las muestra en negativo.
    add_ingredient()
    add_entry(quantity=50.0, location_id=CENTRO)
    session.add(
        IngredientExit(
            ingredient_id=1, quantity=5.0, reason="consumption", location_id=LAURELES,
            created_at=datetime(2026, 11, 20, tzinfo=UTC), user_uuid=USER_UUID,
        )
    )
    session.commit()

    product = get_product(1, visible=ALL_COUNTRIES, session=session)
    assert product.current_stock == 45.0
    assert stocks(product) == [(CENTRO, 50.0), (LAURELES, -5.0)]


# --- Mínimos ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("unit", "category", "expected"), [("kg", "meat", 40.0), ("litro", "sauce", 25.0), ("unidad", "packaging", 100.0)])
def test_without_configuration_the_minimum_is_the_one_of_the_unit(add_ingredient, session, unit, category, expected):
    add_ingredient(unit=unit, category=category)

    location = get_product(1, location_id=CENTRO, visible=ALL_COUNTRIES, session=session).stock_by_location[0]

    assert (location.min_quantity, location.min_source) == (expected, MinSource.UNIT)
    assert UNIT_MINIMUMS[unit] == expected


def test_a_configured_minimum_applies_only_to_its_location(add_ingredient, add_entry, session):
    add_ingredient()
    add_entry(quantity=50.0, location_id=CENTRO)
    add_entry(quantity=50.0, location_id=LAURELES)
    configure(session, ingredient_id=1, location_id=CENTRO, min_quantity=60.0)

    by_location = {item.location_id: item for item in get_product(1, visible=ALL_COUNTRIES, session=session).stock_by_location}

    assert (by_location[CENTRO].min_quantity, by_location[CENTRO].min_source) == (60.0, MinSource.CONFIGURED)
    assert (by_location[LAURELES].min_quantity, by_location[LAURELES].min_source) == (40.0, MinSource.UNIT)


def test_without_the_thresholds_table_reads_and_exits_are_503(add_ingredient, add_entry, add_exit, session):
    # En Supabase la tabla la crea la migración 008: sin ella, la API lo dice en vez de inventar mínimos.
    add_ingredient()
    add_entry(quantity=50.0)
    session.exec(text("DROP TABLE stock_thresholds"))
    session.commit()

    with raises_api_error(503, "stock_thresholds_unavailable"):
        list_ingredients(session)
    with raises_api_error(503, "stock_thresholds_unavailable"):
        add_exit(quantity=1.0)
    assert exits(session) == 0


# --- Respuesta de la salida (D6) ----------------------------------------------------------------


def test_the_exit_says_the_stock_of_its_location_before_and_after_and_its_minimum(add_ingredient, add_entry, add_exit):
    add_ingredient()
    add_entry(quantity=100.0, location_id=CENTRO)
    add_entry(quantity=45.0, location_id=LAURELES)

    exit_ = add_exit(quantity=8.0, location_id=LAURELES)

    assert isinstance(exit_, IngredientExitCreated)
    assert (exit_.location_stock_before, exit_.location_stock_after) == (45.0, 37.0)
    assert (exit_.min_quantity, exit_.min_source) == (40.0, MinSource.UNIT)


def test_the_exit_uses_the_minimum_configured_for_its_location(add_ingredient, add_entry, add_exit, session):
    add_ingredient()
    add_entry(quantity=70.0, location_id=CENTRO)
    configure(session, ingredient_id=1, location_id=CENTRO, min_quantity=60.0)

    exit_ = add_exit(quantity=15.0, location_id=CENTRO)

    assert (exit_.location_stock_before, exit_.location_stock_after) == (70.0, 55.0)
    assert (exit_.min_quantity, exit_.min_source) == (60.0, MinSource.CONFIGURED)


def test_decimal_exits_leave_no_float_noise_in_the_location_stock(add_ingredient, add_entry, add_exit):
    add_ingredient()
    add_entry(quantity=0.3)

    first = add_exit(quantity=0.1)
    second = add_exit(quantity=0.2)

    assert (first.location_stock_after, second.location_stock_before, second.location_stock_after) == (0.2, 0.2, 0.0)
