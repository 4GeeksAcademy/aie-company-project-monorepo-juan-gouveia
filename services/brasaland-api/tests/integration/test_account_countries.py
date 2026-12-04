"""Cuentas y países (PR 10, permisos por país).

- El país de una cuenta es el de su local: aprobar exige local, y una cuenta activa que no es de admin no
  puede quedarse sin él. Desactivar una cuenta sin local sí se puede.
- Un admin puede abrir otros países a un gerente (`extra_countries`); a un `user`, nunca. Si la cuenta deja
  de ser gerente, se le quitan.
- `GET /auth/me` devuelve los países visibles: admin, todos; gerente, el de su local más los abiertos;
  usuario, el de su local.
"""

import pytest

from app.domains.auth.dependencies import visible_countries
from app.domains.users.models import Role, User

USERS = "/api/v1/users"
ME = "/api/v1/auth/me"
MEDELLIN = 1  # CO
MIAMI = 10  # US
LOCATION_REQUIRED = "Una cuenta que no es de admin necesita un local: su país sale de él."
ONLY_MANAGERS = "Solo un gerente puede ver otros países."


@pytest.fixture
def admin_headers(make_user):
    _, headers = make_user("admin@brasaland.com", role=Role.ADMIN)
    return headers


def rule_error(response) -> list[dict]:
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    return response.json()["error"]["details"]


# --- Países visibles en GET /auth/me ------------------------------------------------------------


def test_an_admin_sees_every_country_even_without_location(api, admin_headers):
    me = api.get(ME, headers=admin_headers).json()

    assert (me["countries"], me["extra_countries"]) == (["CO", "US"], [])


@pytest.mark.parametrize(("role", "location_id", "country"), [(Role.USER, MIAMI, "US"), (Role.MANAGER, MEDELLIN, "CO")])
def test_an_account_sees_the_country_of_its_location(api, make_user, role, location_id, country):
    _, headers = make_user("cocina@brasaland.com", role=role, location_id=location_id)

    assert api.get(ME, headers=headers).json()["countries"] == [country]


def test_a_manager_also_sees_the_countries_an_admin_opened(api, make_user, admin_headers):
    manager, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=MIAMI)

    response = api.put(f"{USERS}/{manager.id}", json={"extra_countries": ["CO"]}, headers=admin_headers)

    assert response.status_code == 200
    assert response.json()["extra_countries"] == ["CO"]
    me = api.get(ME, headers=headers).json()
    assert (me["countries"], me["extra_countries"]) == (["CO", "US"], ["CO"])


def test_extra_countries_are_stored_without_repeats_and_sorted(api, make_user, admin_headers):
    manager, _ = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=MEDELLIN)

    response = api.put(f"{USERS}/{manager.id}", json={"extra_countries": ["US", "CO", "US"]}, headers=admin_headers)

    assert response.json()["extra_countries"] == ["CO", "US"]


def test_an_empty_list_closes_the_other_countries(api, make_user, admin_headers):
    manager, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=MEDELLIN)
    api.put(f"{USERS}/{manager.id}", json={"extra_countries": ["US"]}, headers=admin_headers)

    api.put(f"{USERS}/{manager.id}", json={"extra_countries": []}, headers=admin_headers)

    assert api.get(ME, headers=headers).json()["countries"] == ["CO"]


def test_visible_countries_ignores_extra_countries_of_a_user():
    # Defensa en profundidad: el servicio ya no deja guardarlos, pero un dato antiguo no abre nada.
    user = User(
        id="u-1",
        email="ana@brasaland.com",
        hashed_password="x",
        is_active=True,
        role=Role.USER,
        location_id=MEDELLIN,
        extra_countries=["US"],
        created_at="2026-12-04T12:00:00+00:00",
    )

    assert visible_countries(user, {MEDELLIN: "CO", MIAMI: "US"}) == ["CO"]


# --- Otros países: solo para gerentes, y solo los abre un admin ----------------------------------


@pytest.mark.parametrize("value", [["XX"], "US", None])
def test_extra_countries_must_be_a_list_of_known_countries(api, make_user, admin_headers, value):
    manager, _ = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=MEDELLIN)

    response = api.put(f"{USERS}/{manager.id}", json={"extra_countries": value}, headers=admin_headers)

    assert response.status_code == 422
    assert "extra_countries" in str(response.json()["error"])


def test_a_user_account_cannot_get_other_countries(api, make_user, admin_headers):
    user, headers = make_user("cocina@brasaland.com", location_id=MEDELLIN)

    response = api.put(f"{USERS}/{user.id}", json={"extra_countries": ["US"]}, headers=admin_headers)

    assert rule_error(response) == [{"field": "extra_countries", "message": ONLY_MANAGERS}]
    assert api.get(ME, headers=headers).json()["countries"] == ["CO"]


def test_a_manager_cannot_open_countries_for_themselves(api, make_user):
    manager, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=MEDELLIN)

    response = api.put(f"{USERS}/{manager.id}", json={"extra_countries": ["US"]}, headers=headers)

    assert response.status_code == 403
    assert "extra_countries" in response.json()["error"]["message"]


def test_a_manager_demoted_to_user_loses_the_other_countries(api, make_user, admin_headers):
    manager, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=MEDELLIN)
    api.put(f"{USERS}/{manager.id}", json={"extra_countries": ["US"]}, headers=admin_headers)

    response = api.put(f"{USERS}/{manager.id}", json={"role": "user"}, headers=admin_headers)

    assert response.json()["extra_countries"] == []
    assert api.get(ME, headers=headers).json()["countries"] == ["CO"]


def test_promoting_and_opening_a_country_in_one_request_works(api, make_user, admin_headers):
    user, _ = make_user("cocina@brasaland.com", location_id=MEDELLIN)

    response = api.put(f"{USERS}/{user.id}", json={"role": "manager", "extra_countries": ["US"]}, headers=admin_headers)

    assert response.status_code == 200
    assert (response.json()["role"], response.json()["extra_countries"]) == ("manager", ["US"])


# --- El local es obligatorio --------------------------------------------------------------------


def test_promoting_an_account_without_location_is_refused(api, make_user, admin_headers):
    # Una cuenta antigua sin local: cualquier cambio de rol, estado o país le pide uno.
    user, _ = make_user("antigua@brasaland.com")

    response = api.put(f"{USERS}/{user.id}", json={"role": "manager"}, headers=admin_headers)

    assert rule_error(response) == [{"field": "location_id", "message": LOCATION_REQUIRED}]


def test_an_account_without_location_can_still_change_its_password(api, make_user):
    user, headers = make_user("antigua@brasaland.com")

    response = api.put(f"{USERS}/{user.id}", json={"password": "otra-clave-segura"}, headers=headers)

    assert response.status_code == 200


def test_an_account_without_location_can_be_deactivated(api, make_user, admin_headers):
    user, _ = make_user("antigua@brasaland.com")

    response = api.put(f"{USERS}/{user.id}", json={"is_active": False}, headers=admin_headers)

    assert response.status_code == 200
    assert response.json()["is_active"] is False


def test_an_admin_can_remove_the_location_of_an_admin(api, make_user, admin_headers):
    other, _ = make_user("otra-admin@brasaland.com", role=Role.ADMIN, location_id=MEDELLIN)

    response = api.put(f"{USERS}/{other.id}", json={"location_id": None}, headers=admin_headers)

    assert response.status_code == 200
    assert response.json()["location_id"] is None


def test_an_admin_without_location_cannot_be_demoted_without_giving_one(api, make_user, admin_headers):
    other, _ = make_user("otra-admin@brasaland.com", role=Role.ADMIN)

    refused = api.put(f"{USERS}/{other.id}", json={"role": "manager"}, headers=admin_headers)
    accepted = api.put(f"{USERS}/{other.id}", json={"role": "manager", "location_id": MIAMI}, headers=admin_headers)

    assert rule_error(refused) == [{"field": "location_id", "message": LOCATION_REQUIRED}]
    assert accepted.status_code == 200
