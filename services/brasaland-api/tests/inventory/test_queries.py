"""Sin N+1 (decisión D5): los listados hacen un número fijo de consultas, haya las filas que haya.

Un listener de SQLAlchemy cuenta las sentencias SQL que llegan a la base. Solo las pruebas usan
SQLAlchemy directamente; el código de la API usa únicamente `sqlmodel`.
"""

import pytest
from sqlalchemy import event

from app.domains.inventory.router import get_product
from app.domains.inventory.schemas import OrderFilters
from app.domains.inventory.service import count_orders, list_ingredients, list_orders
from tests.helpers import ALL_COUNTRIES


@pytest.fixture
def query_counter(inventory_engine):
    """Devuelve una función que ejecuta `action` y cuenta las sentencias SQL que lanza."""

    def count(action) -> int:
        statements = []

        def record(_conn, _cursor, statement, *_args):
            statements.append(statement)

        event.listen(inventory_engine, "before_cursor_execute", record)
        try:
            action()
        finally:
            event.remove(inventory_engine, "before_cursor_execute", record)
        return len(statements)

    return count


@pytest.fixture
def populate(add_ingredient, add_entry, add_exit):
    """Crea `size` ingredientes, cada uno con 2 entradas y 1 salida."""

    def build(size: int) -> None:
        for number in range(1, size + 1):
            add_ingredient(name=f"Ingrediente {number}", sku=f"BRS-TEST-{number:03d}")
            add_entry(ingredient_id=number, quantity=10.0)
            add_entry(ingredient_id=number, quantity=5.0)
            add_exit(ingredient_id=number, quantity=3.0)

    return build


@pytest.mark.parametrize("size", [1, 20])
def test_products_list_query_count_does_not_grow(populate, session, query_counter, size):
    populate(size)

    # El total, el stock de cada local y los mínimos configurados: una consulta cada uno (PR 5).
    assert query_counter(lambda: list_ingredients(session)) == 3
    # Con local, una más para leer su país en el catálogo.
    assert query_counter(lambda: list_ingredients(session, location_id=1)) == 4
    assert {item.current_stock for item in list_ingredients(session)} == {12.0}


@pytest.mark.parametrize("size", [1, 20])
def test_orders_page_and_total_are_two_queries_for_any_number_of_orders(populate, session, query_counter, size):
    populate(size)
    session.expunge_all()  # Sin objetos en memoria: todo lo que se lea tiene que venir de la consulta.

    orders_count = query_counter(lambda: list_orders(session=session))
    total_count = query_counter(lambda: count_orders(session))
    orders = list_orders(session=session)

    # Entradas y salidas en una sola consulta (UNION ALL), más una para el total.
    assert (orders_count, total_count) == (1, 1)
    assert (len(orders.inbound), len(orders.outbound)) == (2 * size, size)
    assert {item.ingredient_sku for item in orders.inbound} == {f"BRS-TEST-{n:03d}" for n in range(1, size + 1)}
    assert count_orders(session) == 3 * size


@pytest.mark.parametrize("size", [1, 20])
def test_a_filtered_page_is_still_one_query(populate, session, query_counter, size):
    populate(size)
    filters = OrderFilters(type="inbound", q="test", ingredient_id=1)

    assert query_counter(lambda: list_orders(session, filters, limit=1, offset=1)) == 1
    assert query_counter(lambda: count_orders(session, filters)) == 1


def test_single_product_is_a_single_query(populate, session, query_counter):
    populate(3)

    assert query_counter(lambda: get_product(2, visible=ALL_COUNTRIES, session=session)) == 3
