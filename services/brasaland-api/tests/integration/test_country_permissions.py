"""Permisos por país en inventario, proveedores y compras (PR 10, decisiones 3 y D2).

- Las listas se limitan a los países que ve la cuenta: admin, los dos; gerente, el de su local más los que le
  abrió un admin; usuario, el de su local.
- Un recurso o un país de otro país pedido explícitamente responde 403 `country_not_allowed` con el texto
  fijado por el desarrollador.
- El país va en la clave de las cachés: una cuenta nunca recibe de la caché datos del otro país.

La API siembra los 15 proveedores del briefing al arrancar: «Carnes del Valle S.A.S.» es el 1 (Colombia) y
«Miami Meat Distributors LLC» el 9 (USA).
"""

import pytest

from app.domains.users.models import Role
from tests.inventory.helpers import entry_data, ingredient_data
from tests.suppliers.helpers import supplier_data

INVENTORY = "/api/v1/inventory"
SUPPLIERS = "/api/v1/suppliers"
PURCHASES = "/api/v1/purchases"
USERS = "/api/v1/users"
MESSAGE = "Estás intentando ver información no correspondiente a tu región"
MEDELLIN = 1  # CO
MIAMI = 10  # US
BEEF_CO = 1
BEEF_US = 2
CARNES_CO = 1
MIAMI_MEAT_US = 9


@pytest.fixture
def admin(make_user):
    _, headers = make_user("admin@brasaland.com", role=Role.ADMIN)
    return headers


@pytest.fixture
def co_manager(make_user):
    """Gerente de Medellín Centro: solo Colombia."""
    _, headers = make_user("gerente.co@brasaland.com", role=Role.MANAGER, location_id=MEDELLIN)
    return headers


@pytest.fixture
def us_user(make_user):
    """Usuario de un local de Florida: solo Estados Unidos."""
    _, headers = make_user("cocina.us@brasaland.com", location_id=MIAMI)
    return headers


@pytest.fixture
def stock(api, admin):
    """Falda de ternera (CO, 1) con una entrada en Medellín, y Beef skirt (US, 2) con una en Miami."""
    us = ingredient_data(name="Beef skirt", sku="BRS-BEEF-US1", country="US")
    for data in (ingredient_data(), us):
        assert api.post(f"{INVENTORY}/products", json=data, headers=admin).status_code == 201
    entries = (
        entry_data(supplier_name="Carnes del Valle S.A.S.", quantity=10.0, unit_cost=30000.0),
        entry_data(
            ingredient_id=BEEF_US, location_id=MIAMI, supplier_name="Miami Meat Distributors LLC", unit_cost=8.5
        ),
    )
    for data in entries:
        assert api.post(f"{INVENTORY}/orders/inbound", json=data, headers=admin).status_code == 201


def assert_not_allowed(response) -> None:
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "country_not_allowed"
    assert response.json()["error"]["message"] == MESSAGE


# --- Inventario -----------------------------------------------------------------------------------


def test_the_ingredient_list_shows_only_the_country_of_the_account(api, admin, co_manager, us_user, stock):
    assert [item["id"] for item in api.get(f"{INVENTORY}/products", headers=admin).json()] == [BEEF_CO, BEEF_US]
    assert [item["id"] for item in api.get(f"{INVENTORY}/products", headers=co_manager).json()] == [BEEF_CO]
    assert [item["id"] for item in api.get(f"{INVENTORY}/products", headers=us_user).json()] == [BEEF_US]


def test_the_ingredient_cache_never_serves_the_other_country(api, admin, co_manager, stock):
    assert api.get(f"{INVENTORY}/products", headers=admin).headers["X-Cache"] == "MISS"

    response = api.get(f"{INVENTORY}/products", headers=co_manager)

    assert [item["country"] for item in response.json()] == ["CO"]


@pytest.mark.parametrize("query", ["country=US", f"location_id={MIAMI}"])
def test_asking_for_another_country_or_its_location_is_403(api, co_manager, stock, query):
    assert_not_allowed(api.get(f"{INVENTORY}/products?{query}", headers=co_manager))


def test_an_ingredient_of_another_country_is_403(api, co_manager, stock):
    assert_not_allowed(api.get(f"{INVENTORY}/products/{BEEF_US}", headers=co_manager))
    assert api.get(f"{INVENTORY}/products/{BEEF_CO}", headers=co_manager).status_code == 200


def test_an_ingredient_that_does_not_exist_is_still_404(api, co_manager):
    assert api.get(f"{INVENTORY}/products/99", headers=co_manager).status_code == 404


def test_nobody_creates_an_ingredient_of_another_country(api, co_manager):
    us = ingredient_data(name="Beef skirt", sku="BRS-BEEF-US1", country="US")

    assert_not_allowed(api.post(f"{INVENTORY}/products", json=us, headers=co_manager))


def test_the_order_history_shows_only_the_country_of_the_account(api, admin, co_manager, us_user, stock):
    # El admin llena primero la caché con las dos órdenes.
    assert len(api.get(f"{INVENTORY}/orders", headers=admin).json()["inbound"]) == 2

    co = api.get(f"{INVENTORY}/orders", headers=co_manager)
    us = api.get(f"{INVENTORY}/orders", headers=us_user)

    assert [order["ingredient_id"] for order in co.json()["inbound"]] == [BEEF_CO]
    assert co.headers["X-Total-Count"] == "1"
    assert [order["ingredient_id"] for order in us.json()["inbound"]] == [BEEF_US]


def test_price_alerts_of_another_country_are_403(api, co_manager):
    response = api.get(f"{INVENTORY}/price-alerts?environment=development&country=US", headers=co_manager)

    assert_not_allowed(response)


def test_an_account_without_location_has_no_country(api, make_user, stock):
    # Una cuenta antigua, anterior a la regla del local obligatorio.
    _, headers = make_user("antigua@brasaland.com")

    response = api.get(f"{INVENTORY}/products", headers=headers)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "country_not_assigned"


def test_a_manager_with_the_other_country_open_sees_both(api, make_user, admin, stock):
    manager, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=MEDELLIN)
    assert api.put(f"{USERS}/{manager.id}", json={"extra_countries": ["US"]}, headers=admin).status_code == 200

    assert len(api.get(f"{INVENTORY}/products", headers=headers).json()) == 2
    assert api.get(f"{INVENTORY}/products/{BEEF_US}", headers=headers).status_code == 200
    assert len(api.get(f"{INVENTORY}/orders", headers=headers).json()["inbound"]) == 2


# --- Proveedores ----------------------------------------------------------------------------------


def test_the_directory_shows_only_the_country_of_the_account(api, admin, co_manager, us_user):
    countries = {
        name: {supplier["country"] for supplier in api.get(SUPPLIERS, headers=headers).json()}
        for name, headers in (("admin", admin), ("co", co_manager), ("us", us_user))
    }

    assert countries == {"admin": {"Colombia", "USA"}, "co": {"Colombia"}, "us": {"USA"}}


def test_filtering_the_directory_by_another_country_is_403(api, co_manager):
    assert_not_allowed(api.get(f"{SUPPLIERS}?country=USA", headers=co_manager))


@pytest.mark.parametrize("path", [f"{SUPPLIERS}/{MIAMI_MEAT_US}", f"{SUPPLIERS}/{MIAMI_MEAT_US}/rate-history"])
def test_reading_a_supplier_of_another_country_is_403(api, co_manager, path):
    assert_not_allowed(api.get(path, headers=co_manager))


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("patch", f"{SUPPLIERS}/{MIAMI_MEAT_US}/rate", {"rate_per_unit": 9.0}),
        ("patch", f"{SUPPLIERS}/{MIAMI_MEAT_US}/status", {"status": "suspended"}),
        ("delete", f"{SUPPLIERS}/{MIAMI_MEAT_US}", None),
    ],
)
def test_changing_a_supplier_of_another_country_is_403_and_changes_nothing(api, admin, co_manager, method, path, body):
    before = api.get(f"{SUPPLIERS}/{MIAMI_MEAT_US}", headers=admin).json()

    response = api.request(method.upper(), path, json=body, headers=co_manager)

    assert_not_allowed(response)
    assert api.get(f"{SUPPLIERS}/{MIAMI_MEAT_US}", headers=admin).json() == before


def test_registering_a_supplier_in_another_country_is_403(api, co_manager):
    data = supplier_data(name="Florida Produce", country="USA", currency="USD", rate_per_unit=4.0)

    assert_not_allowed(api.post(SUPPLIERS, json=data, headers=co_manager))


def test_a_manager_still_manages_the_suppliers_of_their_country(api, co_manager):
    response = api.patch(f"{SUPPLIERS}/{CARNES_CO}/status", json={"status": "suspended"}, headers=co_manager)

    assert response.status_code == 200


# --- Compras --------------------------------------------------------------------------------------


def test_purchases_count_only_the_country_of_the_account(api, admin, co_manager, stock):
    everything = api.get(PURCHASES, headers=admin).json()
    colombia = api.get(PURCHASES, headers=co_manager).json()

    assert {line["currency"] for line in everything["suppliers"]} == {"COP", "USD"}
    assert [line["supplier_id"] for line in colombia["suppliers"]] == [CARNES_CO]
    assert colombia["totals"] == {"COP": 300000.0, "USD": 0.0}


def test_a_user_still_cannot_see_purchases(api, us_user):
    response = api.get(PURCHASES, headers=us_user)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
