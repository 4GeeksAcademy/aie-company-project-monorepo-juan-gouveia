"""Permisos por rol en proveedores y compras (matriz D6 del PR 7b).

El directorio y el historial de tarifas son de consulta para cualquier cuenta con sesión. Dar de alta, cambiar
la tarifa o el estado, borrar y ver las compras consolidadas son de admin o gerente.
"""

import pytest

from app.domains.users.models import Role

# De Colombia, el país de las cuentas de prueba (Medellín Centro; PR 10).
SUPPLIER = {
    "name": "Proveedor de Prueba",
    "country": "Colombia",
    "categories": ["lacteos"],
    "rate_per_unit": 3200.0,
    "currency": "COP",
    "status": "active",
}

READS = [
    ("get", "/api/v1/suppliers", {}),
    ("get", "/api/v1/suppliers/1", {}),
    ("get", "/api/v1/suppliers/1/rate-history", {}),
]
MANAGER_ONLY = [
    ("post", "/api/v1/suppliers", {"json": SUPPLIER}),
    ("patch", "/api/v1/suppliers/1/rate", {"json": {"rate_per_unit": 28600}}),
    ("patch", "/api/v1/suppliers/1/status", {"json": {"status": "suspended"}}),
    ("delete", "/api/v1/suppliers/2", {}),
    ("get", "/api/v1/purchases", {}),
]


def ids(routes):
    return [f"{method.upper()} {path}" for method, path, _ in routes]


@pytest.mark.parametrize(("method", "path", "kwargs"), READS, ids=ids(READS))
def test_any_account_can_read_the_directory(api, auth_headers, method, path, kwargs):
    assert getattr(api, method)(path, headers=auth_headers, **kwargs).status_code == 200


@pytest.mark.parametrize(("method", "path", "kwargs"), MANAGER_ONLY, ids=ids(MANAGER_ONLY))
def test_role_user_is_forbidden_and_changes_nothing(api, auth_headers, manager_headers, method, path, kwargs):
    before = api.get("/api/v1/suppliers", headers=manager_headers).json()

    response = getattr(api, method)(path, headers=auth_headers, **kwargs)

    assert response.status_code == 403
    assert response.json()["error"] == {
        "code": "forbidden",
        "message": "Solo un administrador o un gerente puede hacer esta operación.",
    }
    assert api.get("/api/v1/suppliers", headers=manager_headers).json() == before


@pytest.mark.parametrize("role", [Role.MANAGER, Role.ADMIN])
@pytest.mark.parametrize(("method", "path", "kwargs"), MANAGER_ONLY, ids=ids(MANAGER_ONLY))
def test_managers_and_admins_are_allowed(api, make_user, role, method, path, kwargs):
    # En Medellín Centro: los proveedores de las rutas son de Colombia (PR 10).
    _, headers = make_user(f"{role}@brasaland.com", role=role, location_id=1)

    response = getattr(api, method)(path, headers=headers, **kwargs)

    assert response.status_code in {200, 201}, response.json()
