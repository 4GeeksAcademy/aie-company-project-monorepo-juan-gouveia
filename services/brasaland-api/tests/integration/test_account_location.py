"""El local de cada cuenta (PR 5, decisiones D4 y D7; brecha B10 del plan de telemetría).

- Un admin asigna el local con `PUT /users/{id}` (`location_id`); nadie más. Quitarlo (null) solo se puede
  a un admin o a una cuenta desactivada (PR 10: el país sale del local).
- `GET /auth/me` y `GET /users/{id}` lo devuelven.
- Gerentes y usuarios solo registran órdenes (entradas y salidas) de su local; sin local, ninguna. Un
  admin, en cualquier local. El 403 llega antes de mirar el ingrediente o el stock.
"""

import pytest

from app.domains.users.models import Role
from tests.inventory.helpers import entry_data, exit_data, ingredient_data

USERS = "/api/v1/users"
ME = "/api/v1/auth/me"
INVENTORY = "/api/v1/inventory"
CENTRO = 1
LAURELES = 2


@pytest.fixture
def admin_headers(make_user):
    _, headers = make_user("admin@brasaland.com", role=Role.ADMIN)
    return headers


@pytest.fixture
def beef(api, admin_headers):
    """Falda de ternera con 50 kg en Medellín Centro, registrada por un admin."""
    assert api.post(f"{INVENTORY}/products", json=ingredient_data(), headers=admin_headers).status_code == 201
    assert api.post(f"{INVENTORY}/orders/inbound", json=entry_data(quantity=50.0), headers=admin_headers).status_code == 201


# --- Asignar el local -------------------------------------------------------------------------


def test_an_admin_assigns_a_location_but_cannot_remove_it_from_an_active_manager(api, make_user, admin_headers):
    user, user_headers = make_user("ana@brasaland.com", role=Role.MANAGER)

    assigned = api.put(f"{USERS}/{user.id}", json={"location_id": 3}, headers=admin_headers)

    assert assigned.status_code == 200
    assert assigned.json()["location_id"] == 3
    assert api.get(ME, headers=user_headers).json()["location_id"] == 3
    assert api.get(f"{USERS}/{user.id}", headers=admin_headers).json()["location_id"] == 3

    removed = api.put(f"{USERS}/{user.id}", json={"location_id": None}, headers=admin_headers)

    assert removed.status_code == 422
    assert removed.json()["error"]["details"] == [
        {"field": "location_id", "message": "Una cuenta que no es de admin necesita un local: su país sale de él."}
    ]
    assert api.get(ME, headers=user_headers).json()["location_id"] == 3


def test_a_new_account_has_no_location(api, make_user):
    _, headers = make_user("nueva@brasaland.com")

    assert api.get(ME, headers=headers).json()["location_id"] is None


def test_nobody_but_an_admin_changes_a_location_not_even_their_own(api, make_user):
    manager, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=CENTRO)

    response = api.put(f"{USERS}/{manager.id}", json={"location_id": LAURELES}, headers=headers)

    assert response.status_code == 403
    assert "location_id" in response.json()["error"]["message"]
    assert api.get(ME, headers=headers).json()["location_id"] == CENTRO


@pytest.mark.parametrize("location_id", [0, 15, "3", 2.5])
def test_a_location_out_of_range_is_422(api, make_user, admin_headers, location_id):
    user, _ = make_user("ana@brasaland.com")

    response = api.put(f"{USERS}/{user.id}", json={"location_id": location_id}, headers=admin_headers)

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "location_id"


def test_other_fields_still_cannot_be_null(api, make_user, admin_headers):
    user, _ = make_user("ana@brasaland.com")

    response = api.put(f"{USERS}/{user.id}", json={"location_id": None, "role": None}, headers=admin_headers)

    assert response.status_code == 422
    assert "role" in str(response.json()["error"])


# --- Órdenes solo en el local de la cuenta ------------------------------------------------------


@pytest.mark.parametrize("role", [Role.MANAGER, Role.USER])
def test_an_account_records_orders_in_its_own_location(api, make_user, beef, role):
    _, headers = make_user("cocina@brasaland.com", role=role, location_id=CENTRO)

    entry = api.post(f"{INVENTORY}/orders/inbound", json=entry_data(quantity=5.0), headers=headers)
    exit_ = api.post(f"{INVENTORY}/orders/outbound", json=exit_data(quantity=2.0), headers=headers)

    assert (entry.status_code, exit_.status_code) == (201, 201)


@pytest.mark.parametrize("route", ["inbound", "outbound"])
def test_an_order_for_another_location_is_403(api, make_user, beef, route):
    _, headers = make_user("cocina@brasaland.com", role=Role.MANAGER, location_id=LAURELES)
    body = entry_data(location_id=CENTRO) if route == "inbound" else exit_data(location_id=CENTRO)

    response = api.post(f"{INVENTORY}/orders/{route}", json=body, headers=headers)

    assert response.status_code == 403
    assert response.json()["error"] == {
        "code": "location_not_allowed",
        "message": f"Tu cuenta solo puede trabajar con el local {LAURELES}.",
        "details": [{"field": "location_id", "message": f"Solo puedes usar el local {LAURELES}."}],
    }
    orders = api.get(f"{INVENTORY}/orders", headers=headers).json()
    assert (len(orders["inbound"]), len(orders["outbound"])) == (1, 0)


@pytest.mark.parametrize("route", ["inbound", "outbound"])
def test_an_account_without_location_records_no_orders(api, make_user, beef, route):
    _, headers = make_user("nueva@brasaland.com")
    body = entry_data() if route == "inbound" else exit_data()

    response = api.post(f"{INVENTORY}/orders/{route}", json=body, headers=headers)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "location_not_assigned"
    assert "Pide a un administrador" in response.json()["error"]["message"]


def test_the_403_comes_before_looking_at_the_ingredient(api, make_user):
    # Sin ingredientes en la base: un 403 no revela si el ingrediente existe.
    _, headers = make_user("cocina@brasaland.com", role=Role.MANAGER, location_id=LAURELES)

    response = api.post(f"{INVENTORY}/orders/outbound", json=exit_data(ingredient_id=99), headers=headers)

    assert response.status_code == 403


def test_an_admin_records_orders_in_any_location_even_without_one(api, admin_headers, beef):
    entry = api.post(f"{INVENTORY}/orders/inbound", json=entry_data(quantity=5.0, location_id=LAURELES), headers=admin_headers)

    assert entry.status_code == 201


def test_reading_the_inventory_is_not_limited_to_the_own_location(api, make_user, beef):
    # Las lecturas no se limitan al local de la cuenta, solo a su país (PR 10); las escrituras, al local.
    _, headers = make_user("nueva@brasaland.com", location_id=CENTRO)

    assert api.get(f"{INVENTORY}/products", params={"location_id": LAURELES}, headers=headers).status_code == 200
    assert api.get(f"{INVENTORY}/orders", headers=headers).status_code == 200
