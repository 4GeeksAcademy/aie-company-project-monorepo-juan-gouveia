"""Inventario por HTTP (Hito 5): contrato de las 6 rutas de `/api/v1/inventory`, más las alertas de precio (PR 4).

Comprueba lo que una prueba unitaria no ve: el registro del router bajo `/inventory`, la protección
con token, el `user_uuid` sacado del token de cada usuario, los códigos de estado, el formato
`{"error": {...}}` y que ninguna ruta permita modificar el stock directamente. La base es el SQLite
temporal de `inventory_engine`, vacío en cada prueba.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlmodel import Session

from app.domains.telemetry.models import TELEMETRY_METADATA, TelemetryEventRow
from app.domains.users.models import Role
from app.main import app
from tests.inventory.helpers import entry_data, exit_data, ingredient_data

BASE = "/api/v1/inventory"

INVENTORY_ROUTES = [
    ("get", f"{BASE}/products"),
    ("post", f"{BASE}/products"),
    ("get", f"{BASE}/products/1"),
    ("post", f"{BASE}/orders/inbound"),
    ("post", f"{BASE}/orders/outbound"),
    ("get", f"{BASE}/orders"),
    # Alertas de precio (PR 4): una lectura más, fuera del briefing del Hito 5, que no cambia el stock.
    ("get", f"{BASE}/price-alerts"),
    # Mínimos por local (PR 5, D5): fijar y quitar el mínimo de un local. Tampoco cambian el stock.
    ("put", f"{BASE}/products/1/minimums/1"),
    ("delete", f"{BASE}/products/1/minimums/1"),
]


def openapi_path(path: str) -> str:
    """La ruta de prueba con sus parámetros como los escribe OpenAPI."""
    return path.replace("/minimums/1", "/minimums/{location_id}").replace("/products/1", "/products/{ingredient_id}")


@pytest.fixture
def headers(make_user):
    # Un admin registra órdenes en cualquier local (PR 5, D4); los permisos por local van aparte.
    _, user_headers = make_user("operaciones@brasaland.com", role=Role.ADMIN)
    return user_headers


@pytest.fixture
def beef(api, headers):
    """Falda de ternera con 50 kg de stock (una entrada)."""
    assert api.post(f"{BASE}/products", json=ingredient_data(), headers=headers).status_code == 201
    assert api.post(f"{BASE}/orders/inbound", json=entry_data(quantity=50.0), headers=headers).status_code == 201


# --- Router y protección ---------------------------------------------------------------------


def test_router_exposes_the_six_briefing_routes_plus_alerts_and_minimums_and_none_to_edit_stock():
    # Desde el esquema OpenAPI: lo que la API publica, sea cual sea su organización interna de routers.
    routes = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path.startswith(BASE)
        for method in operations
    }
    assert routes == {(method.upper(), openapi_path(path)) for method, path in INVENTORY_ROUTES}


@pytest.mark.parametrize(("method", "path"), INVENTORY_ROUTES, ids=[f"{m.upper()} {p}" for m, p in INVENTORY_ROUTES])
def test_every_inventory_route_requires_a_token(api, method, path):
    response = api.request(method, path)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_stock_cannot_be_modified_directly(api, headers, beef, method):
    response = api.request(method, f"{BASE}/products/1", json={"current_stock": 999}, headers=headers)

    assert response.status_code == 405
    assert api.get(f"{BASE}/products/1", headers=headers).json()["current_stock"] == 50.0


# --- Ingredientes ----------------------------------------------------------------------------


def test_created_product_starts_at_zero_and_is_listed(api, headers):
    created = api.post(f"{BASE}/products", json=ingredient_data(), headers=headers)

    assert created.status_code == 201
    assert created.json() == {**ingredient_data(), "id": 1, "current_stock": 0.0, "stock_by_location": []}
    assert api.get(f"{BASE}/products", headers=headers).json() == [created.json()]
    assert api.get(f"{BASE}/products/1", headers=headers).json() == created.json()


def test_product_with_current_stock_in_body_is_rejected(api, headers):
    response = api.post(f"{BASE}/products", json=ingredient_data(current_stock=100), headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["details"] == [
        {"field": "current_stock", "message": "Este campo no está permitido; lo genera el sistema o no existe."}
    ]


def test_duplicate_sku_is_409(api, headers, beef):
    response = api.post(f"{BASE}/products", json=ingredient_data(name="Otra"), headers=headers)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_sku"


def test_location_filter_gives_the_stock_and_minimum_of_that_location(api, headers, beef):
    # PR 5 (D1): `current_stock` sigue siendo el total; el local va en `stock_by_location`.
    response = api.get(f"{BASE}/products", params={"location_id": 1}, headers=headers)
    single = api.get(f"{BASE}/products/1", params={"location_id": 2}, headers=headers)

    assert response.status_code == 200
    assert response.json()[0]["current_stock"] == 50.0
    assert response.json()[0]["stock_by_location"] == [
        {"location_id": 1, "stock": 50.0, "min_quantity": 40.0, "min_source": "unit"}
    ]
    assert single.json()["stock_by_location"] == [
        {"location_id": 2, "stock": 0.0, "min_quantity": 40.0, "min_source": "unit"}
    ]


@pytest.mark.parametrize("location_id", [0, 15, "uno"])
def test_location_filter_out_of_range_is_422(api, headers, location_id):
    for path in (f"{BASE}/products", f"{BASE}/products/1"):
        response = api.get(path, params={"location_id": location_id}, headers=headers)

        assert response.status_code == 422
        assert response.json()["error"]["details"][0]["field"] == "location_id"


def test_location_of_another_country_is_422_for_one_product(api, headers, beef):
    response = api.get(f"{BASE}/products/1", params={"location_id": 10}, headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "location_country_mismatch"


def test_exit_cannot_use_the_stock_of_another_location(api, headers, beef):
    # La carne está en Medellín Centro (local 1): Laureles (2) no puede consumirla.
    response = api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=3.0, location_id=2), headers=headers)

    assert response.status_code == 400
    assert response.json()["error"]["message"] == (
        "Stock insuficiente para el ingrediente 'Falda de ternera' en Medellín Laureles. Disponible: 0, solicitado: 3."
    )
    assert api.get(f"{BASE}/orders", headers=headers).json()["outbound"] == []


def test_openapi_documents_the_location_stock_contract():
    spec = app.openapi()
    products = spec["paths"][f"{BASE}/products"]["get"]
    outbound = spec["paths"][f"{BASE}/orders/outbound"]["post"]

    assert {param["name"] for param in products["parameters"]} == {"country", "location_id"}
    assert outbound["responses"]["201"]["content"]["application/json"]["schema"]["$ref"].endswith("IngredientExitCreated")
    assert "503" in outbound["responses"]


def test_country_filter_and_invalid_country(api, headers):
    api.post(f"{BASE}/products", json=ingredient_data(), headers=headers)
    api.post(f"{BASE}/products", json=ingredient_data(sku="BRS-PORK-001", country="US"), headers=headers)

    assert [item["sku"] for item in api.get(f"{BASE}/products?country=US", headers=headers).json()] == ["BRS-PORK-001"]
    assert api.get(f"{BASE}/products?country=Colombia", headers=headers).status_code == 422


def test_missing_product_is_404(api, headers):
    response = api.get(f"{BASE}/products/99", headers=headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ingredient_not_found"


# --- Órdenes ---------------------------------------------------------------------------------


def test_each_order_stores_the_uuid_of_the_user_who_sent_it(api, make_user, headers, beef):
    # Un usuario de cocina con el local de la carne (Medellín Centro).
    other, other_headers = make_user("cocina@brasaland.com", location_id=1)

    response = api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=2.0), headers=other_headers)

    assert response.status_code == 201
    assert response.json()["user_uuid"] == other.id
    orders = api.get(f"{BASE}/orders", headers=headers).json()
    assert orders["outbound"][0]["user_uuid"] == other.id
    assert orders["inbound"][0]["user_uuid"] != other.id


def test_user_uuid_in_body_is_rejected(api, headers, beef):
    response = api.post(f"{BASE}/orders/inbound", json=entry_data(user_uuid="otro-usuario"), headers=headers)

    assert response.status_code == 422
    assert [item["field"] for item in response.json()["error"]["details"]] == ["user_uuid"]


def test_exit_above_stock_is_400_with_message_and_writes_nothing(api, headers, beef):
    response = api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=60.0), headers=headers)

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "insufficient_stock",
            "message": "Stock insuficiente para el ingrediente 'Falda de ternera' en Medellín Centro. "
            "Disponible: 50, solicitado: 60.",
        }
    }
    assert api.get(f"{BASE}/orders", headers=headers).json()["outbound"] == []
    assert api.get(f"{BASE}/products/1", headers=headers).json()["current_stock"] == 50.0


def test_invalid_reason_is_422(api, headers, beef):
    response = api.post(f"{BASE}/orders/outbound", json=exit_data(reason="theft"), headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["details"] == [
        {"field": "reason", "message": "Debe ser uno de estos valores: 'consumption' o 'waste'."}
    ]


def test_order_of_missing_ingredient_is_404(api, headers):
    response = api.post(f"{BASE}/orders/inbound", json=entry_data(ingredient_id=99), headers=headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ingredient_not_found"


def test_orders_list_has_ingredient_data_and_only_schema_fields(api, headers, beef):
    api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=3.0, reason="waste"), headers=headers)

    orders = api.get(f"{BASE}/orders", headers=headers).json()
    entry, exit_ = orders["inbound"][0], orders["outbound"][0]
    common = {
        "id", "ingredient_id", "ingredient_name", "ingredient_sku", "ingredient_unit",
        "quantity", "location_id", "created_at", "user_uuid",
    }
    # Sin campos del modelo ORM (como la relación inversa `entries`) ni el ingrediente anidado:
    # solo la proyección plana del schema (docs/serialization-audit.md, D4).
    # supplier_id: unión con el directorio de proveedores (PR 6).
    assert set(entry) == common | {"supplier_name", "supplier_id", "unit_cost"}
    assert set(exit_) == common | {"reason", "waste_reason"}
    assert (entry["unit_cost"], exit_["waste_reason"]) == (38500.0, "expired")
    assert (entry["ingredient_id"], entry["ingredient_name"], entry["ingredient_sku"], entry["ingredient_unit"]) == (
        1, "Falda de ternera", "BRS-BEEF-001", "kg",
    )
    assert exit_["created_at"].endswith("Z")
    assert api.get(f"{BASE}/products/1", headers=headers).json()["current_stock"] == 47.0


def test_order_creation_returns_the_flat_projection(api, make_user, beef):
    user, user_headers = make_user("cocina@brasaland.com", location_id=1)

    response = api.post(f"{BASE}/orders/outbound", json=exit_data(quantity=2.0, reason="waste"), headers=user_headers)

    assert response.status_code == 201
    body = response.json()
    # Forma exacta de la confirmación (docs/serialization-audit.md, N5): sin objeto `ingredient` anidado.
    assert body == {
        "id": body["id"],
        "ingredient_id": 1,
        "ingredient_name": "Falda de ternera",
        "ingredient_sku": "BRS-BEEF-001",
        "ingredient_unit": "kg",
        "quantity": 2.0,
        "reason": "waste",
        "waste_reason": "expired",
        "location_id": exit_data()["location_id"],
        "created_at": body["created_at"],
        "user_uuid": user.id,
        # El stock del local y su mínimo (PR 5, D6): la carne tenía 50 kg y el mínimo del kg es 40.
        "location_stock_before": 50.0,
        "location_stock_after": 48.0,
        "min_quantity": 40.0,
        "min_source": "unit",
    }


# --- Brechas B5 y B6 del plan de telemetría: coste unitario y motivo de la merma ------------------


def test_inbound_order_requires_a_positive_unit_cost(api, headers, beef):
    data = entry_data()
    del data["unit_cost"]
    missing = api.post(f"{BASE}/orders/inbound", json=data, headers=headers)
    zero = api.post(f"{BASE}/orders/inbound", json=entry_data(unit_cost=0), headers=headers)

    assert missing.status_code == zero.status_code == 422
    assert {detail["field"] for detail in missing.json()["error"]["details"]} == {"unit_cost"}
    assert {detail["field"] for detail in zero.json()["error"]["details"]} == {"unit_cost"}


def test_inbound_order_returns_its_unit_cost(api, headers, beef):
    response = api.post(f"{BASE}/orders/inbound", json=entry_data(unit_cost=41250.5), headers=headers)

    assert response.status_code == 201
    assert response.json()["unit_cost"] == 41250.5


@pytest.mark.parametrize("waste_reason", ["expired", "kitchen_error", "theft_suspected"])
def test_waste_order_keeps_its_reason(api, headers, beef, waste_reason):
    response = api.post(
        f"{BASE}/orders/outbound", json=exit_data(reason="waste", waste_reason=waste_reason), headers=headers
    )

    assert response.status_code == 201
    assert response.json()["waste_reason"] == waste_reason


def test_waste_order_without_reason_is_422_and_writes_nothing(api, headers, beef):
    data = exit_data(reason="waste")
    del data["waste_reason"]

    response = api.post(f"{BASE}/orders/outbound", json=data, headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["details"] == [{"field": "waste_reason", "message": "Indica el motivo de la merma."}]
    assert api.get(f"{BASE}/orders", headers=headers).json()["outbound"] == []


def test_consumption_with_waste_reason_is_422(api, headers, beef):
    response = api.post(f"{BASE}/orders/outbound", json=exit_data(waste_reason="expired"), headers=headers)

    assert response.status_code == 422


def test_consumption_returns_null_waste_reason(api, headers, beef):
    response = api.post(f"{BASE}/orders/outbound", json=exit_data(), headers=headers)

    assert response.json()["waste_reason"] is None


def test_invalid_waste_reason_is_422(api, headers, beef):
    response = api.post(f"{BASE}/orders/outbound", json=exit_data(reason="waste", waste_reason="lost"), headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "waste_reason"


# --- Filtros y páginas de GET /orders (paginación, P1–P3) -------------------------------------


@pytest.fixture
def history(api, headers, beef):
    """Falda de ternera (1) y Chimichurri (2): 3 entradas y 2 salidas en total."""
    sauce = ingredient_data(name="Chimichurri", sku="BRS-SAUCE-001", unit="litro", category="sauce")
    assert api.post(f"{BASE}/products", json=sauce, headers=headers).status_code == 201
    for path, data in [
        ("inbound", entry_data(ingredient_id=2, quantity=20.0)),
        ("outbound", exit_data(quantity=5.0)),
        ("inbound", entry_data(quantity=10.0)),
        ("outbound", exit_data(ingredient_id=2, quantity=2.0, reason="waste")),
    ]:
        assert api.post(f"{BASE}/orders/{path}", json=data, headers=headers).status_code == 201


def size(body: dict) -> int:
    return len(body["inbound"]) + len(body["outbound"])


def test_orders_without_limit_return_everything_with_the_total(api, headers, history):
    response = api.get(f"{BASE}/orders", headers=headers)

    assert response.status_code == 200
    assert size(response.json()) == 5
    assert response.headers["X-Total-Count"] == "5"


def test_orders_pages_cover_every_order_once_with_the_same_total(api, headers, history):
    pages = [api.get(f"{BASE}/orders", params={"limit": 2, "offset": offset}, headers=headers) for offset in (0, 2, 4)]

    assert [size(page.json()) for page in pages] == [2, 2, 1]
    assert {page.headers["X-Total-Count"] for page in pages} == {"5"}
    seen = [(kind, item["id"]) for page in pages for kind in ("inbound", "outbound") for item in page.json()[kind]]
    assert len(set(seen)) == 5


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"type": "inbound"}, (3, 0)),
        ({"type": "outbound"}, (0, 2)),
        ({"q": "chimi"}, (1, 1)),
        ({"q": "BRS-BEEF"}, (2, 1)),
        ({"q": "  "}, (3, 2)),
        ({"ingredient_id": 1, "type": "inbound"}, (2, 0)),
        ({"ingredient_id": 99}, (0, 0)),
    ],
    ids=["type-inbound", "type-outbound", "q-name", "q-sku", "q-blank", "ingredient-inbound", "ingredient-unknown"],
)
def test_orders_filters_apply_to_the_body_and_the_total(api, headers, history, params, expected):
    response = api.get(f"{BASE}/orders", params=params, headers=headers)

    body = response.json()
    assert (len(body["inbound"]), len(body["outbound"])) == expected
    assert response.headers["X-Total-Count"] == str(sum(expected))


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"limit": 0}, "limit"),
        ({"limit": 201}, "limit"),
        ({"limit": "diez"}, "limit"),
        ({"offset": -1}, "offset"),
        ({"type": "transfer"}, "type"),
        ({"ingredient_id": 0}, "ingredient_id"),
        ({"q": "x" * 121}, "q"),
    ],
    ids=["limit-0", "limit-201", "limit-text", "offset-negative", "type-unknown", "ingredient-0", "q-too-long"],
)
def test_orders_invalid_params_are_422(api, headers, params, field):
    response = api.get(f"{BASE}/orders", params=params, headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert response.json()["error"]["details"][0]["field"] == field


def test_openapi_documents_the_orders_filters_and_total_count_header():
    operation = app.openapi()["paths"][f"{BASE}/orders"]["get"]

    assert {"X-Total-Count", "X-Cache"} <= operation["responses"]["200"]["headers"].keys()
    assert {param["name"] for param in operation["parameters"]} == {"type", "q", "ingredient_id", "limit", "offset"}


# --- Alertas de precio (PR 4) -------------------------------------------------------------------


@pytest.fixture
def price_alert(inventory_engine):
    """Una alerta de subida de la Falda de ternera, de hace un día, en desarrollo."""
    TELEMETRY_METADATA.create_all(inventory_engine)
    tags = {
        "order_id": 1,
        "location_id": 3,
        "country": "CO",
        "currency": "COP",
        "product_id": 1,
        "product_category": "proteína",
        "quantity": 20,
        "unit": "kg",
        "supplier_id": 2,
        "unit_cost": 44000,
        "historical_avg_unit_cost": 38200,
        "variance_pct": 15.18,
        "threshold_pct": 10,
        "history_window_days": 90,
        "history_sample_size": 3,
        "environment": "development",
    }
    event = TelemetryEventRow(
        id=uuid4(),
        timestamp=datetime.now(UTC) - timedelta(days=1),
        service="backoffice",
        event_type="ingredient_price_variance_detected",
        level="warn",
        tags=tags,
    )
    with Session(inventory_engine) as session:
        session.add(event)
        session.commit()


ALERTS = f"{BASE}/price-alerts"


@pytest.mark.parametrize("role", [Role.MANAGER, Role.ADMIN])
def test_price_alerts_are_for_managers_and_admins(api, make_user, beef, price_alert, role):
    _, user_headers = make_user(f"{role.value}@brasaland.com", role=role, location_id=1)

    response = api.get(ALERTS, params={"environment": "development"}, headers=user_headers)

    assert response.status_code == 200
    [alert] = response.json()
    assert (alert["product_name"], alert["supplier_name"], alert["variance_pct"]) == ("Falda de ternera", "Carnes del Valle S.A.", 15.18)


def test_price_alerts_are_forbidden_for_a_plain_user(api, make_user, price_alert):
    _, user_headers = make_user("cocina@brasaland.com", role=Role.USER)

    response = api.get(ALERTS, params={"environment": "development"}, headers=user_headers)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_price_alerts_default_to_rises_of_the_last_30_days(api, headers, price_alert):
    rises = api.get(ALERTS, params={"environment": "development"}, headers=headers).json()
    drops = api.get(ALERTS, params={"environment": "development", "direction": "down"}, headers=headers).json()
    other_env = api.get(ALERTS, params={"environment": "production"}, headers=headers).json()

    assert (len(rises), drops, other_env) == (1, [], [])


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({}, "environment"),
        ({"environment": "test"}, "environment"),
        ({"environment": "development", "days": 15}, "days"),
        ({"environment": "development", "direction": "sideways"}, "direction"),
        ({"environment": "development", "country": "MX"}, "country"),
    ],
    ids=["environment-missing", "environment-unknown", "days-15", "direction-unknown", "country-unknown"],
)
def test_price_alerts_invalid_params_are_422(api, headers, params, field):
    response = api.get(ALERTS, params=params, headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == field


@pytest.mark.parametrize("days", [7, 30, 90])
def test_price_alerts_accept_the_three_windows(api, headers, price_alert, days):
    response = api.get(ALERTS, params={"environment": "development", "days": days}, headers=headers)

    assert (response.status_code, len(response.json())) == (200, 1)


def test_openapi_documents_the_price_alerts_parameters():
    operation = app.openapi()["paths"][ALERTS]["get"]

    assert {param["name"] for param in operation["parameters"]} == {"environment", "days", "country", "direction"}
    assert "403" in operation["responses"]
