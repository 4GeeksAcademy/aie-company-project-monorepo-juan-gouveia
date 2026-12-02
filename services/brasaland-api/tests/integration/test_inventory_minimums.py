"""Mínimos de stock por local (PR 5, decisiones D3 y D5).

`PUT /api/v1/inventory/products/{id}/minimums/{location_id}` fija el mínimo de un ingrediente en un
local; `DELETE` lo quita y vuelve a regir el de su unidad. Los cambia un admin (cualquier local) o el
gerente de ese local; un usuario, nunca.
"""

import pytest
from sqlmodel import Session

from app.domains.inventory.thresholds import StockThreshold
from app.domains.users.models import Role
from tests.inventory.helpers import entry_data, exit_data, ingredient_data

INVENTORY = "/api/v1/inventory"
CENTRO = 1
LAURELES = 2
DORAL = 10


def minimum(ingredient_id: int = 1, location_id: int = CENTRO) -> str:
    return f"{INVENTORY}/products/{ingredient_id}/minimums/{location_id}"


@pytest.fixture
def admin(make_user):
    return make_user("admin@brasaland.com", role=Role.ADMIN)


@pytest.fixture
def admin_headers(admin):
    return admin[1]


@pytest.fixture
def beef(api, admin_headers):
    """Falda de ternera con 50 kg en Medellín Centro."""
    assert api.post(f"{INVENTORY}/products", json=ingredient_data(), headers=admin_headers).status_code == 201
    assert api.post(f"{INVENTORY}/orders/inbound", json=entry_data(quantity=50.0), headers=admin_headers).status_code == 201


# --- Fijar y quitar ---------------------------------------------------------------------------


def test_an_admin_sets_a_minimum_and_gets_the_stock_of_that_location(api, admin, beef, inventory_engine):
    user, headers = admin

    response = api.put(minimum(), json={"min_quantity": 60.0}, headers=headers)

    assert response.status_code == 200
    assert response.json() == {"location_id": CENTRO, "stock": 50.0, "min_quantity": 60.0, "min_source": "configured"}
    with Session(inventory_engine) as session:
        row = session.get(StockThreshold, (1, CENTRO))
        assert (row.min_quantity, row.updated_by) == (60.0, user.id)


def test_changing_a_minimum_again_updates_the_same_row(api, admin_headers, beef, inventory_engine):
    api.put(minimum(), json={"min_quantity": 60.0}, headers=admin_headers)
    response = api.put(minimum(), json={"min_quantity": 45.5}, headers=admin_headers)

    assert response.json()["min_quantity"] == 45.5
    with Session(inventory_engine) as session:
        assert session.get(StockThreshold, (1, CENTRO)).min_quantity == 45.5


def test_the_minimum_shows_in_the_products_and_applies_to_the_exit(api, admin_headers, beef):
    api.put(minimum(), json={"min_quantity": 60.0}, headers=admin_headers)

    product = api.get(f"{INVENTORY}/products/1", params={"location_id": CENTRO}, headers=admin_headers).json()
    exit_ = api.post(f"{INVENTORY}/orders/outbound", json=exit_data(quantity=1.0), headers=admin_headers).json()

    assert product["stock_by_location"][0]["min_quantity"] == 60.0
    assert (exit_["min_quantity"], exit_["min_source"]) == (60.0, "configured")


def test_deleting_a_minimum_goes_back_to_the_one_of_the_unit(api, admin_headers, beef):
    api.put(minimum(), json={"min_quantity": 60.0}, headers=admin_headers)

    response = api.delete(minimum(), headers=admin_headers)

    assert response.status_code == 200
    assert response.json() == {"location_id": CENTRO, "stock": 50.0, "min_quantity": 40.0, "min_source": "unit"}


def test_deleting_a_minimum_that_was_never_set_changes_nothing(api, admin_headers, beef):
    response = api.delete(minimum(location_id=LAURELES), headers=admin_headers)

    assert response.status_code == 200
    assert response.json() == {"location_id": LAURELES, "stock": 0.0, "min_quantity": 40.0, "min_source": "unit"}


def test_setting_a_minimum_clears_the_products_cache(api, admin_headers, beef):
    params = {"location_id": CENTRO}
    api.get(f"{INVENTORY}/products", params=params, headers=admin_headers)
    assert api.get(f"{INVENTORY}/products", params=params, headers=admin_headers).headers["X-Cache"] == "HIT"

    api.put(minimum(), json={"min_quantity": 60.0}, headers=admin_headers)
    refreshed = api.get(f"{INVENTORY}/products", params=params, headers=admin_headers)

    assert refreshed.headers["X-Cache"] == "MISS"
    assert refreshed.json()[0]["stock_by_location"][0]["min_quantity"] == 60.0


# --- Permisos ---------------------------------------------------------------------------------


def test_a_manager_changes_the_minimums_of_their_own_location(api, make_user, beef):
    _, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=CENTRO)

    assert api.put(minimum(), json={"min_quantity": 30.0}, headers=headers).status_code == 200
    assert api.delete(minimum(), headers=headers).status_code == 200


@pytest.mark.parametrize("method", ["put", "delete"])
def test_a_manager_cannot_change_another_location_or_without_one(api, make_user, beef, method):
    _, other = make_user("laureles@brasaland.com", role=Role.MANAGER, location_id=LAURELES)
    _, without = make_user("nuevo@brasaland.com", role=Role.MANAGER)
    body = {"json": {"min_quantity": 30.0}} if method == "put" else {}

    assert api.request(method, minimum(), headers=other, **body).json()["error"]["code"] == "location_not_allowed"
    assert api.request(method, minimum(), headers=without, **body).json()["error"]["code"] == "location_not_assigned"


@pytest.mark.parametrize("method", ["put", "delete"])
def test_a_user_never_changes_minimums_even_in_their_location(api, make_user, beef, method):
    _, headers = make_user("cocina@brasaland.com", role=Role.USER, location_id=CENTRO)
    body = {"json": {"min_quantity": 30.0}} if method == "put" else {}

    response = api.request(method, minimum(), headers=headers, **body)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


# --- Errores ----------------------------------------------------------------------------------


@pytest.mark.parametrize("body", [{"min_quantity": 0}, {"min_quantity": -5}, {"min_quantity": "10"}, {}, {"min_quantity": 10, "stock": 5}])
def test_an_invalid_minimum_is_422(api, admin_headers, beef, body):
    response = api.put(minimum(), json=body, headers=admin_headers)

    assert response.status_code == 422


@pytest.mark.parametrize("location_id", [0, 15])
def test_a_location_out_of_range_is_422(api, admin_headers, beef, location_id):
    response = api.put(minimum(location_id=location_id), json={"min_quantity": 10}, headers=admin_headers)

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "location_id"


def test_a_location_of_another_country_is_422(api, admin_headers, beef):
    response = api.put(minimum(location_id=DORAL), json={"min_quantity": 10}, headers=admin_headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "location_country_mismatch"


def test_a_missing_ingredient_is_404(api, admin_headers):
    response = api.put(minimum(ingredient_id=99), json={"min_quantity": 10}, headers=admin_headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ingredient_not_found"
