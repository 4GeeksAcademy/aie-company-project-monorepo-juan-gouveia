"""Unión del inventario con el directorio de proveedores (PR 6, decisión 4), por HTTP.

- Las entradas guardan el `supplier_id` del proveedor cuyo nombre coincide (sin distinguir mayúsculas).
- El historial de tarifas: el alta y cada `PATCH /rate`, con quién la registró.
- `GET /suppliers/purchases`: compras consolidadas por proveedor y moneda en un período.

La API siembra los 15 proveedores del briefing al arrancar: «Carnes del Valle S.A.S.» es el 1 (Colombia,
carne) y «Miami Meat Distributors LLC» el 9 (USA, carne).
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app.domains.inventory.models import IngredientEntry
from app.domains.suppliers.database import SupplierRateRow
from app.domains.suppliers.links import link_entries
from app.domains.users.models import Role
from tests.inventory.helpers import entry_data, ingredient_data

INVENTORY = "/api/v1/inventory"
SUPPLIERS = "/api/v1/suppliers"
CARNES = "Carnes del Valle S.A.S."
MIAMI = "Miami Meat Distributors LLC"


@pytest.fixture
def admin(make_user):
    user, headers = make_user("compras@brasaland.com", role=Role.ADMIN, name="Equipo de Compras")
    return user, headers


@pytest.fixture
def headers(admin):
    return admin[1]


@pytest.fixture
def products(api, headers):
    """Falda de ternera en Colombia (1) y Beef skirt en Estados Unidos (2)."""
    assert api.post(f"{INVENTORY}/products", json=ingredient_data(), headers=headers).status_code == 201
    us = ingredient_data(name="Beef skirt", sku="BRS-BEEF-US1", country="US")
    assert api.post(f"{INVENTORY}/products", json=us, headers=headers).status_code == 201


def add_entry(api, headers, **changes) -> dict:
    response = api.post(f"{INVENTORY}/orders/inbound", json=entry_data(**changes), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


# --- supplier_id en las entradas -----------------------------------------------------------------


def test_an_entry_from_a_directory_supplier_stores_its_id(api, headers, products):
    entry = add_entry(api, headers, supplier_name="  carnes del valle s.a.s. ")

    assert entry["supplier_id"] == 1
    assert entry["supplier_name"] == "carnes del valle s.a.s."
    listed = api.get(f"{INVENTORY}/orders", headers=headers).json()["inbound"][0]
    assert listed["supplier_id"] == 1


def test_an_entry_from_an_unknown_supplier_is_kept_without_id(api, headers, products):
    entry = add_entry(api, headers, supplier_name="Proveedor de paso")

    assert entry["supplier_id"] is None


def test_link_entries_fills_only_the_entries_without_id(api, headers, products, inventory_engine):
    add_entry(api, headers, supplier_name=CARNES)
    with Session(inventory_engine) as session:
        session.add(
            IngredientEntry(ingredient_id=1, quantity=5, supplier_name=CARNES.upper(), location_id=1, user_uuid="u")
        )
        session.add(IngredientEntry(ingredient_id=1, quantity=5, supplier_name="Otro", location_id=1, user_uuid="u"))
        session.commit()

        assert link_entries(session) == 1
        session.commit()
        assert link_entries(session) == 0
        ids = [entry.supplier_id for entry in session.exec(select(IngredientEntry).order_by(IngredientEntry.id))]
    assert ids == [1, 1, None]


# --- Historial de tarifas --------------------------------------------------------------------------


def test_rate_history_starts_with_the_creation_and_adds_each_change(api, admin):
    user, headers = admin
    payload = {
        "name": "Lácteos del Norte",
        "country": "Colombia",
        "categories": ["lacteos"],
        "rate_per_unit": 4200.0,
        "currency": "COP",
        "status": "active",
    }
    created = api.post(SUPPLIERS, json=payload, headers=headers).json()
    api.patch(f"{SUPPLIERS}/{created['id']}/rate", json={"rate_per_unit": 4500.0}, headers=headers)
    api.patch(f"{SUPPLIERS}/{created['id']}/status", json={"status": "suspended"}, headers=headers)

    history = api.get(f"{SUPPLIERS}/{created['id']}/rate-history", headers=headers).json()

    assert [
        (item["rate_per_unit"], item["currency"], item["recorded_by"], item["recorded_by_name"]) for item in history
    ] == [
        (4500.0, "COP", user.id, "Equipo de Compras"),
        (4200.0, "COP", user.id, "Equipo de Compras"),
    ]
    assert history[0]["recorded_at"] >= history[1]["recorded_at"]


def test_seeded_suppliers_have_their_first_rate_without_author(api, headers, inventory_engine):
    history = api.get(f"{SUPPLIERS}/1/rate-history", headers=headers).json()

    assert [(item["rate_per_unit"], item["recorded_by"], item["recorded_by_name"]) for item in history] == [
        (28500.0, None, None)
    ]
    with Session(inventory_engine) as session:
        assert len(session.exec(select(SupplierRateRow)).all()) == 15


def test_rate_history_shows_no_name_when_the_profile_has_none(api, make_user):
    user, headers = make_user("sin-nombre@brasaland.com", role=Role.ADMIN)
    api.patch(f"{SUPPLIERS}/1/rate", json={"rate_per_unit": 29000.0}, headers=headers)

    [latest, _] = api.get(f"{SUPPLIERS}/1/rate-history", headers=headers).json()

    assert (latest["recorded_by"], latest["recorded_by_name"]) == (user.id, None)


def test_rate_history_of_an_unknown_supplier_is_404(api, headers):
    response = api.get(f"{SUPPLIERS}/999/rate-history", headers=headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "supplier_not_found"


def test_deleting_a_supplier_deletes_its_history(api, headers, inventory_engine):
    api.patch(f"{SUPPLIERS}/2/rate", json={"rate_per_unit": 28000.0}, headers=headers)
    assert api.delete(f"{SUPPLIERS}/2", headers=headers).status_code == 200

    with Session(inventory_engine) as session:
        assert session.exec(select(SupplierRateRow).where(SupplierRateRow.supplier_id == 2)).all() == []


# --- Compras consolidadas --------------------------------------------------------------------------


def test_purchases_group_spend_by_supplier_and_currency(api, headers, products):
    add_entry(api, headers, supplier_name=CARNES, quantity=10.0, unit_cost=30000.0)
    add_entry(api, headers, supplier_name=CARNES.lower(), quantity=5.0, unit_cost=32000.0)
    add_entry(api, headers, supplier_name="Proveedor de paso", quantity=2.0, unit_cost=25000.0)
    add_entry(api, headers, ingredient_id=2, location_id=10, supplier_name=MIAMI, quantity=20.0, unit_cost=8.5)

    body = api.get(f"{SUPPLIERS}/purchases", headers=headers).json()

    assert body["totals"] == {"COP": 510000.0, "USD": 170.0}
    lines = [
        (line["supplier_id"], line["supplier_name"], line["currency"], line["entries"], line["spend"])
        for line in body["suppliers"]
    ]
    assert lines == [
        (1, CARNES, "COP", 2, 460000.0),
        (None, "Proveedor de paso", "COP", 1, 50000.0),
        (9, MIAMI, "USD", 1, 170.0),
    ]
    today = datetime.now(UTC).date()
    assert (body["start"], body["end"]) == ((today - timedelta(days=29)).isoformat(), today.isoformat())


def test_purchases_count_entries_without_cost_apart(api, headers, products, inventory_engine):
    with Session(inventory_engine) as session:
        session.add(
            IngredientEntry(
                ingredient_id=1, quantity=4, supplier_name=CARNES, supplier_id=1, location_id=1, user_uuid="u"
            )
        )
        session.commit()
    add_entry(api, headers, supplier_name=CARNES, quantity=1.0, unit_cost=30000.0)

    [line] = api.get(f"{SUPPLIERS}/purchases", headers=headers).json()["suppliers"]

    assert (line["entries"], line["entries_without_cost"], line["spend"]) == (2, 1, 30000.0)


def test_purchases_filter_by_period_and_supplier(api, headers, products, inventory_engine):
    old = datetime.now(UTC) - timedelta(days=60)
    with Session(inventory_engine) as session:
        session.add(
            IngredientEntry(
                ingredient_id=1,
                quantity=1,
                unit_cost=1000,
                supplier_name=CARNES,
                supplier_id=1,
                location_id=1,
                user_uuid="u",
                created_at=old,
            )
        )
        session.commit()
    add_entry(api, headers, supplier_name=CARNES, quantity=1.0, unit_cost=30000.0)
    add_entry(api, headers, ingredient_id=2, location_id=10, supplier_name=MIAMI, quantity=1.0, unit_cost=8.0)

    default = api.get(f"{SUPPLIERS}/purchases", params={"supplier_id": 1}, headers=headers).json()
    start = (old - timedelta(days=1)).date().isoformat()
    wide = api.get(f"{SUPPLIERS}/purchases", params={"supplier_id": 1, "start": start}, headers=headers).json()

    assert [(line["supplier_id"], line["spend"]) for line in default["suppliers"]] == [(1, 30000.0)]
    assert [(line["supplier_id"], line["spend"]) for line in wide["suppliers"]] == [(1, 31000.0)]
    assert wide["totals"]["USD"] == 0.0


@pytest.mark.parametrize(
    "params",
    [{"start": "2026-12-03", "end": "2026-12-01"}, {"start": "2024-01-01", "end": "2026-12-01"}],
    ids=["start-after-end", "longer-than-366-days"],
)
def test_purchases_reject_an_invalid_period(api, headers, params):
    response = api.get(f"{SUPPLIERS}/purchases", params=params, headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_period"


def test_purchases_with_no_entries_are_empty_with_both_currencies(api, headers):
    body = api.get(f"{SUPPLIERS}/purchases", headers=headers).json()

    assert body["suppliers"] == []
    assert body["totals"] == {"COP": 0.0, "USD": 0.0}


def test_purchases_require_a_token(api):
    assert api.get(f"{SUPPLIERS}/purchases").status_code == 401
