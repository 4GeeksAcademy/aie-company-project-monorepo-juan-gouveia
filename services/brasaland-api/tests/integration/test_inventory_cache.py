"""Caché de `GET /inventory/products` y `GET /inventory/orders` por HTTP (tarea de caching, D1).

Comprueba lo que importa del lado del cliente: que la segunda lectura sale de la caché con la misma
respuesta, que cada escritura confirmada la limpia (y una rechazada no), que la caché no salta la
autenticación, que la respuesta no depende del usuario y que el TTL es lo único que corrige una
escritura hecha fuera de la API.
"""

import pytest
from sqlmodel import Session

from app.domains.inventory import service
from app.domains.inventory.cache import ORDERS_TTL_SECONDS, PRODUCTS_TTL_SECONDS, orders_cache, products_cache
from app.domains.inventory.models import IngredientEntry, IngredientExit
from app.domains.users.models import Role
from tests.inventory.helpers import entry_data, exit_data, ingredient_data

BASE = "/api/v1/inventory"
PRODUCTS = f"{BASE}/products"
ORDERS = f"{BASE}/orders"


@pytest.fixture
def headers(make_user):
    # Un admin registra órdenes en cualquier local (PR 5, D4); los permisos por local van aparte.
    _, user_headers = make_user("operaciones@brasaland.com", role=Role.ADMIN)
    return user_headers


@pytest.fixture
def beef(api, headers):
    """Falda de ternera (CO) con 50 kg de stock."""
    assert api.post(PRODUCTS, json=ingredient_data(), headers=headers).status_code == 201
    assert api.post(f"{BASE}/orders/inbound", json=entry_data(quantity=50.0), headers=headers).status_code == 201


def stock(api, headers) -> float:
    response = api.get(PRODUCTS, headers=headers)
    return response.json()[0]["current_stock"]


@pytest.mark.parametrize("path", [PRODUCTS, ORDERS])
def test_la_segunda_lectura_sale_de_la_cache_con_la_misma_respuesta(api, headers, beef, path):
    first = api.get(path, headers=headers)
    second = api.get(path, headers=headers)

    assert (first.status_code, second.status_code) == (200, 200)
    assert (first.headers["X-Cache"], second.headers["X-Cache"]) == ("MISS", "HIT")
    assert first.headers["content-type"] == "application/json"
    assert second.content == first.content


def test_el_json_cacheado_es_el_del_contrato(api, headers, beef, inventory_engine):
    products = api.get(PRODUCTS, headers=headers).json()
    orders = api.get(ORDERS, headers=headers).json()

    with Session(inventory_engine) as session:
        assert products == [item.model_dump(mode="json") for item in service.list_ingredients(session)]
        assert orders == service.list_orders(session).model_dump(mode="json")


def test_cada_filtro_de_pais_tiene_su_propia_entrada(api, headers, beef):
    api.post(PRODUCTS, json=ingredient_data(sku="BRS-PORK-001", name="Costilla de cerdo", country="US"), headers=headers)

    colombia = api.get(PRODUCTS, params={"country": "CO"}, headers=headers)
    usa = api.get(PRODUCTS, params={"country": "US"}, headers=headers)

    assert [item["sku"] for item in colombia.json()] == ["BRS-BEEF-001"]
    assert [item["sku"] for item in usa.json()] == ["BRS-PORK-001"]
    assert (colombia.headers["X-Cache"], usa.headers["X-Cache"]) == ("MISS", "MISS")


def test_cada_local_tiene_su_propia_entrada(api, headers, beef):
    # PR 5: el stock de cada local es distinto, así que `location_id` forma parte de la clave.
    centro = api.get(PRODUCTS, params={"location_id": 1}, headers=headers)
    laureles = api.get(PRODUCTS, params={"location_id": 2}, headers=headers)
    centro_again = api.get(PRODUCTS, params={"location_id": 1}, headers=headers)

    assert centro.json()[0]["stock_by_location"][0]["stock"] == 50.0
    assert laureles.json()[0]["stock_by_location"][0]["stock"] == 0.0
    assert [r.headers["X-Cache"] for r in (centro, laureles, centro_again)] == ["MISS", "MISS", "HIT"]


def test_una_entrada_limpia_las_dos_caches(api, headers, beef):
    api.get(PRODUCTS, headers=headers)
    api.get(ORDERS, headers=headers)

    api.post(f"{BASE}/orders/inbound", json=entry_data(quantity=10.0), headers=headers)

    products = api.get(PRODUCTS, headers=headers)
    orders = api.get(ORDERS, headers=headers)
    assert (products.headers["X-Cache"], orders.headers["X-Cache"]) == ("MISS", "MISS")
    assert products.json()[0]["current_stock"] == 60.0
    assert len(orders.json()["inbound"]) == 2


def test_una_salida_limpia_la_cache_y_el_stock_se_ve_al_momento(api, headers, beef):
    assert stock(api, headers) == 50.0

    api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=20.0), headers=headers)

    assert stock(api, headers) == 30.0
    assert len(api.get(ORDERS, headers=headers).json()["outbound"]) == 1


def test_crear_un_ingrediente_limpia_la_cache(api, headers, beef):
    api.get(PRODUCTS, headers=headers)

    api.post(PRODUCTS, json=ingredient_data(sku="BRS-SAUCE-001", name="Chimichurri", unit="litro", category="sauce"), headers=headers)

    response = api.get(PRODUCTS, headers=headers)
    assert response.headers["X-Cache"] == "MISS"
    assert len(response.json()) == 2


def test_una_salida_rechazada_no_toca_la_cache(api, headers, beef):
    api.get(PRODUCTS, headers=headers)

    rejected = api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=999.0), headers=headers)

    assert rejected.status_code == 400
    assert api.get(PRODUCTS, headers=headers).headers["X-Cache"] == "HIT"


def test_la_validacion_de_stock_no_usa_la_cache(api, headers, beef, inventory_engine):
    # El stock cacheado dice 50, pero alguien consumió 45 fuera de la API: la salida se valida con
    # la base (5 disponibles), nunca con la caché.
    assert stock(api, headers) == 50.0
    with Session(inventory_engine) as session:
        session.add(IngredientExit(ingredient_id=1, quantity=45.0, reason="consumption", location_id=1, user_uuid="x"))
        session.commit()

    response = api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=10.0), headers=headers)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "insufficient_stock"


def test_la_cache_no_salta_la_autenticacion(api, headers, beef):
    assert api.get(PRODUCTS, headers=headers).status_code == 200
    assert api.get(ORDERS, headers=headers).status_code == 200

    assert api.get(PRODUCTS).status_code == 401
    assert api.get(ORDERS).status_code == 401


def test_la_respuesta_no_depende_del_usuario(api, headers, beef, make_user):
    # La clave es compartida porque ningún dato de la respuesta depende de quién pregunta, solo de los
    # países que ve (PR 10, en la clave): otro admin recibe exactamente lo mismo que recibiría sin caché.
    _, other_headers = make_user("compras@brasaland.com", role=Role.ADMIN)
    mine = api.get(ORDERS, headers=headers)

    theirs = api.get(ORDERS, headers=other_headers)

    assert theirs.headers["X-Cache"] == "HIT"
    assert theirs.content == mine.content


@pytest.mark.parametrize(
    ("path", "cache", "ttl"),
    [(PRODUCTS, products_cache, PRODUCTS_TTL_SECONDS), (ORDERS, orders_cache, ORDERS_TTL_SECONDS)],
    ids=["products-60s", "orders-300s"],
)
def test_una_escritura_fuera_de_la_api_solo_se_ve_al_expirar_el_ttl(
    api, headers, beef, inventory_engine, monkeypatch, path, cache, ttl
):
    now = [0.0]
    monkeypatch.setattr(cache, "_clock", lambda: now[0])
    before = api.get(path, headers=headers).content
    with Session(inventory_engine) as session:
        session.add(IngredientEntry(ingredient_id=1, quantity=5.0, supplier_name="Script", location_id=2, user_uuid="x"))
        session.commit()

    now[0] = ttl - 1
    assert api.get(path, headers=headers).content == before  # intercambio aceptado: dato desactualizado

    now[0] = ttl
    refreshed = api.get(path, headers=headers)
    assert refreshed.headers["X-Cache"] == "MISS"
    assert refreshed.content != before


# --- Caché por parámetros de GET /orders (paginación, P2) ------------------------------------


def test_cada_pagina_y_filtro_de_ordenes_tiene_su_propia_entrada(api, headers, beef):
    first_page = api.get(ORDERS, params={"limit": 1}, headers=headers)
    second_page = api.get(ORDERS, params={"limit": 1, "offset": 1}, headers=headers)
    inbound = api.get(ORDERS, params={"type": "inbound"}, headers=headers)
    first_again = api.get(ORDERS, params={"limit": 1}, headers=headers)

    assert [r.headers["X-Cache"] for r in (first_page, second_page, inbound, first_again)] == ["MISS", "MISS", "MISS", "HIT"]
    assert first_again.content == first_page.content


def test_un_acierto_devuelve_tambien_el_total(api, headers, beef):
    first = api.get(ORDERS, params={"limit": 1}, headers=headers)
    second = api.get(ORDERS, params={"limit": 1}, headers=headers)

    assert second.headers["X-Cache"] == "HIT"
    assert first.headers["X-Total-Count"] == second.headers["X-Total-Count"] == "1"


def test_la_busqueda_comparte_entrada_sin_importar_mayusculas_ni_espacios(api, headers, beef):
    api.get(ORDERS, params={"q": "Ternera"}, headers=headers)

    assert api.get(ORDERS, params={"q": " TERNERA "}, headers=headers).headers["X-Cache"] == "HIT"


def test_una_escritura_limpia_todas_las_paginas_y_actualiza_el_total(api, headers, beef):
    pages = [{"limit": 1}, {"limit": 1, "type": "inbound"}, {"ingredient_id": 1}]
    for params in pages:
        api.get(ORDERS, params=params, headers=headers)

    api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=1.0), headers=headers)

    after = [api.get(ORDERS, params=params, headers=headers) for params in pages]
    assert [r.headers["X-Cache"] for r in after] == ["MISS", "MISS", "MISS"]
    assert [r.headers["X-Total-Count"] for r in after] == ["2", "1", "2"]


def test_la_busqueda_comparte_entrada_con_y_sin_tildes(api, headers):
    platano = ingredient_data(name="Plátano maduro", sku="BRS-PROD-001", unit="kg", category="produce")
    assert api.post(PRODUCTS, json=platano, headers=headers).status_code == 201
    api.post(f"{BASE}/orders/inbound", json=entry_data(quantity=5.0), headers=headers)

    first = api.get(ORDERS, params={"q": "plátano"}, headers=headers)
    second = api.get(ORDERS, params={"q": "PLATANO"}, headers=headers)

    assert (first.headers["X-Cache"], second.headers["X-Cache"]) == ("MISS", "HIT")
    assert first.headers["X-Total-Count"] == second.headers["X-Total-Count"] == "1"
