"""Filtros y páginas de `GET /inventory/orders` en el servicio (paginación, decisiones P1–P3).

La página se calcula sobre entradas y salidas juntas, por fecha descendente; cada lista de la
respuesta lleva su parte. `count_orders` da el total filtrado para `X-Total-Count`.
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.domains.inventory import models
from app.domains.inventory.models import IngredientEntry, IngredientExit
from app.domains.inventory.schemas import OrderFilters, fold_text
from app.domains.inventory.service import count_orders, list_orders

START = datetime(2026, 11, 14, 8, tzinfo=UTC)


@pytest.fixture
def clock(monkeypatch):
    """Cada orden nueva se registra una hora después de la anterior; `clock.freeze()` repite la hora."""

    class Clock:
        now = START
        frozen = False

        def __call__(self) -> datetime:
            value = self.now
            if not self.frozen:
                self.now += timedelta(hours=1)
            return value

        def freeze(self) -> None:
            self.frozen = True

    fake = Clock()
    monkeypatch.setattr(models, "utc_now", fake)
    # default_factory guarda la función al definir el modelo: se sustituye también ahí.
    for model in (IngredientEntry, IngredientExit):
        monkeypatch.setattr(model.model_fields["created_at"], "default_factory", fake)
    return fake


@pytest.fixture
def history(clock, add_ingredient, add_entry, add_exit):
    """Seis órdenes alternadas de dos ingredientes, de la más antigua (08:00) a la más reciente (13:00).

    Orden de la más reciente a la más antigua: salida 3, entrada 3, salida 2, entrada 2, salida 1, entrada 1.
    """
    add_ingredient()  # 1: Falda de ternera, BRS-BEEF-001
    add_ingredient(name="Chimichurri", sku="BRS-SAUCE-001", unit="litro", category="sauce")  # 2
    add_entry(ingredient_id=1, quantity=50.0)  # entrada 1, 08:00
    add_exit(ingredient_id=1, quantity=5.0)  # salida 1, 09:00
    add_entry(ingredient_id=2, quantity=20.0)  # entrada 2, 10:00
    add_exit(ingredient_id=2, quantity=2.0, reason="waste")  # salida 2, 11:00
    add_entry(ingredient_id=1, quantity=30.0)  # entrada 3, 12:00
    add_exit(ingredient_id=1, quantity=1.0)  # salida 3, 13:00


def ids(orders) -> tuple[list[int], list[int]]:
    return [item.id for item in orders.inbound], [item.id for item in orders.outbound]


def test_without_limit_returns_everything_and_the_total(history, session):
    orders = list_orders(session)

    assert ids(orders) == ([3, 2, 1], [3, 2, 1])
    assert count_orders(session) == 6


def test_a_page_is_cut_from_entries_and_exits_together(history, session):
    # Global: salida 3, entrada 3, [salida 2, entrada 2, salida 1], entrada 1.
    orders = list_orders(session, limit=3, offset=2)

    assert ids(orders) == ([2], [2, 1])
    assert count_orders(session) == 6


def test_walking_the_pages_returns_every_order_once(history, session):
    seen = []
    for offset in range(0, 6, 4):
        page = list_orders(session, limit=4, offset=offset)
        seen += [("in", item.id) for item in page.inbound] + [("out", item.id) for item in page.outbound]

    assert sorted(seen) == sorted([("in", n) for n in (1, 2, 3)] + [("out", n) for n in (1, 2, 3)])


def test_offset_past_the_end_is_an_empty_page_with_the_total(history, session):
    assert ids(list_orders(session, limit=10, offset=6)) == ([], [])
    assert count_orders(session) == 6


def test_offset_without_limit_returns_the_rest(history, session):
    assert ids(list_orders(session, offset=4)) == ([1], [1])


def test_same_time_puts_entries_first_and_the_highest_id_first(clock, add_ingredient, add_entry, add_exit, session):
    clock.freeze()
    add_ingredient()
    add_entry(quantity=50.0)
    add_exit(quantity=1.0)
    add_entry(quantity=10.0)

    first = list_orders(session, limit=2)
    second = list_orders(session, limit=2, offset=2)

    assert (ids(first), ids(second)) == (([2, 1], []), ([], [1]))


def test_type_keeps_only_entries_or_only_exits(history, session):
    inbound = OrderFilters(type="inbound")
    outbound = OrderFilters(type="outbound")

    assert ids(list_orders(session, inbound)) == ([3, 2, 1], [])
    assert ids(list_orders(session, outbound, limit=2)) == ([], [3, 2])
    assert (count_orders(session, inbound), count_orders(session, outbound)) == (3, 3)


@pytest.mark.parametrize("q", ["chimi", "CHIMICHURRI", "sauce-001", "brs-sauce"])
def test_q_searches_name_or_sku_ignoring_case(history, session, q):
    filters = OrderFilters(q=q)

    assert ids(list_orders(session, filters)) == ([2], [2])
    assert count_orders(session, filters) == 2


def test_q_treats_wildcards_as_text(history, session):
    filters = OrderFilters(q="%")

    assert ids(list_orders(session, filters)) == ([], [])
    assert count_orders(session, filters) == 0


def test_ingredient_id_and_type_give_the_entries_of_one_product(history, session):
    filters = OrderFilters(type="inbound", ingredient_id=1)

    orders = list_orders(session, filters)

    assert ids(orders) == ([3, 1], [])
    assert {item.supplier_name for item in orders.inbound} == {"Carnes del Valle S.A."}
    assert count_orders(session, filters) == 2


def test_filters_combine(history, session):
    filters = OrderFilters(type="outbound", q="ternera", ingredient_id=1)

    assert ids(list_orders(session, filters, limit=1)) == ([], [3])
    assert count_orders(session, filters) == 2


def test_unknown_ingredient_is_an_empty_list_not_an_error(history, session):
    filters = OrderFilters(ingredient_id=99)

    assert ids(list_orders(session, filters)) == ([], [])
    assert count_orders(session, filters) == 0


def test_each_order_keeps_only_the_fields_of_its_type(history, session):
    orders = list_orders(session, limit=2)

    assert orders.outbound[0].model_dump().keys() >= {"reason", "waste_reason"}
    assert "supplier_name" not in orders.outbound[0].model_dump()
    assert orders.inbound[0].unit_cost == 38500.0
    assert list_orders(session, OrderFilters(type="outbound")).outbound[1].waste_reason == "expired"


# --- Búsqueda sin tildes (el historial del backoffice buscaba así en el navegador) -------------


@pytest.fixture
def accented(clock, add_ingredient, add_entry):
    """Plátano maduro (1) y Ñame (2), una entrada de cada uno."""
    add_ingredient(name="Plátano maduro", sku="BRS-PROD-001", unit="kg", category="produce")
    add_ingredient(name="Ñame", sku="BRS-PROD-002", unit="kg", category="produce")
    add_entry(ingredient_id=1, quantity=10.0)
    add_entry(ingredient_id=2, quantity=10.0)


@pytest.mark.parametrize(
    ("q", "expected"),
    [("platano", [1]), ("PLATANO MAD", [1]), ("plátano", [1]), ("name", [2]), ("ñame", [2]), ("maduro", [1])],
)
def test_q_ignores_accents_on_both_sides(accented, session, q, expected):
    filters = OrderFilters(q=q)

    assert ids(list_orders(session, filters))[0] == expected
    assert count_orders(session, filters) == len(expected)


@pytest.mark.parametrize(("text", "folded"), [("Plátano", "platano"), ("ÑAME", "name"), ("Pingüino", "pinguino"), ("BRS-01", "brs-01")])
def test_fold_text_removes_accents_and_case(text, folded):
    assert fold_text(text) == folded


def test_accents_share_the_cache_key():
    assert OrderFilters(q="Plátano").cache_key() == OrderFilters(q="platano").cache_key()
