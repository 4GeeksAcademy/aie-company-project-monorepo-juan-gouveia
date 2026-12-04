"""Catálogo de locales: la migración 004 y `GET /api/v1/locations`."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.domains.incidents.models import Branch
from app.domains.locations.models import LOCATIONS_METADATA
from app.domains.users.models import Role
from app.main import app
from tests.locations.helpers import migration_rows

# --- La migración 004 -----------------------------------------------------------------------------


def test_the_migration_has_the_fourteen_locations_in_order():
    assert [row["id"] for row in migration_rows()] == list(range(1, 15))


def test_the_codes_are_the_briefing_branches_in_order_without_central():
    # Los locales son las sedes del briefing del gestor de incidencias, en el orden de su tabla.
    branches = [branch.value for branch in Branch if branch is not Branch.CENTRAL]

    assert [row["code"] for row in migration_rows()] == branches


def test_every_incident_branch_is_a_location_or_central():
    codes = {row["code"] for row in migration_rows()}

    assert {branch.value for branch in Branch} == codes | {Branch.CENTRAL.value}


def test_locations_1_to_9_are_in_colombia_and_10_to_14_in_florida():
    rows = migration_rows()

    assert {(row["country"], row["currency"]) for row in rows[:9]} == {("CO", "COP")}
    assert {(row["country"], row["currency"]) for row in rows[9:]} == {("US", "USD")}


def test_every_location_has_a_display_name_and_a_city():
    assert all(row["name"].strip() and row["city"].strip() for row in migration_rows())
    assert migration_rows()[10]["name"] == "Miami Hialeah"


# --- GET /api/v1/locations ------------------------------------------------------------------------


@pytest.fixture
def admin_client(make_user):
    """Un admin ve los 14 locales (PR 10)."""
    _, headers = make_user("admin@brasaland.com", role=Role.ADMIN)
    with TestClient(app, headers=headers) as test_client:
        yield test_client


def test_lists_the_fourteen_locations_ordered_by_id(admin_client):
    response = admin_client.get("/api/v1/locations")

    assert response.status_code == 200
    assert response.json() == migration_rows()


def test_the_second_request_comes_from_the_cache(admin_client):
    first = admin_client.get("/api/v1/locations")
    second = admin_client.get("/api/v1/locations")

    assert first.headers["X-Cache"] == "MISS"
    assert second.headers["X-Cache"] == "HIT"
    assert second.json() == first.json()


def test_requires_a_token(api):
    response = api.get("/api/v1/locations")

    assert response.status_code == 401


def test_without_the_table_answers_503_and_asks_for_the_migration(admin_client, inventory_engine, caplog):
    LOCATIONS_METADATA.drop_all(inventory_engine)

    with caplog.at_level(logging.ERROR, logger="api.locations"):
        response = admin_client.get("/api/v1/locations")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "locations_unavailable"
    assert "004_locations.sql" in caplog.text


def test_a_failure_is_not_cached(admin_client, inventory_engine):
    LOCATIONS_METADATA.drop_all(inventory_engine)
    assert admin_client.get("/api/v1/locations").status_code == 503

    LOCATIONS_METADATA.create_all(inventory_engine)
    response = admin_client.get("/api/v1/locations")

    assert response.status_code == 200
    assert response.headers["X-Cache"] == "MISS"


# --- Solo los locales de los países que ve la cuenta (PR 10) -------------------------------------


def test_an_account_sees_only_the_locations_of_its_country(api, make_user):
    _, headers = make_user("cocina@brasaland.com", location_id=12)

    response = api.get("/api/v1/locations", headers=headers)

    assert [location["id"] for location in response.json()] == list(range(10, 15))


def test_a_manager_with_the_other_country_open_sees_every_location(api, make_user, admin_client):
    manager, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=1)
    admin_client.put(f"/api/v1/users/{manager.id}", json={"extra_countries": ["US"]})

    response = api.get("/api/v1/locations", headers=headers)

    assert response.json() == migration_rows()


def test_the_cache_never_serves_the_other_country(api, make_user, admin_client):
    _, headers = make_user("cocina@brasaland.com", location_id=1)
    assert len(admin_client.get("/api/v1/locations").json()) == 14

    response = api.get("/api/v1/locations", headers=headers)

    assert response.headers["X-Cache"] == "HIT"
    assert {location["country"] for location in response.json()} == {"CO"}
