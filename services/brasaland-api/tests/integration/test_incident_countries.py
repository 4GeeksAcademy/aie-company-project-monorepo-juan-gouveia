"""Permisos por país en el gestor de incidencias (PR 10, decisiones 3, 5, D1 y D2).

- Un admin ve y registra en todas las sedes, también `central`.
- El resto, solo en las sedes de sus países visibles; `central`, nunca (403 `forbidden`, D1).
- Una incidencia o una sede de otro país responde 403 `country_not_allowed` con el texto fijado (D2).
- El resumen solo cuenta las sedes visibles y solo las lista a ellas.
"""

import pytest

from app.domains.users.models import Role

URL = "/api/v1/incidents"
USERS = "/api/v1/users"
MESSAGE = "Estás intentando ver información no correspondiente a tu región"
CENTRAL_MESSAGE = "Solo un administrador puede ver o registrar incidencias de central."


def incident(branch: str, origin: str = "branch") -> dict:
    return {
        "title": "Freidora sin temperatura",
        "description": "La freidora 2 no pasa de 120 grados.",
        "category": "equipment_failure",
        "origin": origin,
        "branch": branch,
    }


@pytest.fixture
def admin(make_user):
    return make_user("admin@brasaland.com", role=Role.ADMIN)[1]


@pytest.fixture
def co_user(make_user):
    """Usuario de Medellín Centro: solo las sedes de Colombia."""
    return make_user("cocina@brasaland.com", location_id=1)[1]


@pytest.fixture
def incidents(api, admin):
    """Una incidencia en Medellín Centro (1), otra en Miami Doral (2) y otra en central (3)."""
    for data in (incident("medellin_centro"), incident("miami_doral"), incident("central", origin="internal")):
        assert api.post(URL, json=data, headers=admin).status_code == 201


def assert_not_allowed(response) -> None:
    assert response.status_code == 403
    assert (response.json()["error"]["code"], response.json()["error"]["message"]) == ("country_not_allowed", MESSAGE)


def assert_central_forbidden(response) -> None:
    assert response.status_code == 403
    assert (response.json()["error"]["code"], response.json()["error"]["message"]) == ("forbidden", CENTRAL_MESSAGE)


# --- Lecturas -------------------------------------------------------------------------------------


def test_an_admin_sees_every_branch_including_central(api, admin, incidents):
    response = api.get(URL, headers=admin)

    assert sorted(item["branch"] for item in response.json()) == ["central", "medellin_centro", "miami_doral"]


def test_an_account_sees_only_the_branches_of_its_country(api, co_user, incidents):
    response = api.get(URL, headers=co_user)

    assert [item["branch"] for item in response.json()] == ["medellin_centro"]
    assert response.headers["X-Total-Count"] == "1"


def test_filtering_by_a_branch_of_another_country_is_403(api, co_user, incidents):
    assert_not_allowed(api.get(URL, params={"branch": "miami_doral"}, headers=co_user))


def test_filtering_by_central_is_only_for_admins(api, co_user, incidents):
    assert_central_forbidden(api.get(URL, params={"branch": "central"}, headers=co_user))


def test_an_incident_of_another_country_is_403(api, co_user, incidents):
    assert_not_allowed(api.get(f"{URL}/2", headers=co_user))
    assert api.get(f"{URL}/1", headers=co_user).status_code == 200


def test_an_incident_of_central_is_only_for_admins(api, admin, co_user, incidents):
    assert_central_forbidden(api.get(f"{URL}/3", headers=co_user))
    assert api.get(f"{URL}/3", headers=admin).status_code == 200


def test_the_summary_counts_and_lists_only_the_visible_branches(api, admin, co_user, incidents):
    everything = api.get(f"{URL}/summary", headers=admin).json()
    colombia = api.get(f"{URL}/summary", headers=co_user).json()

    assert (everything["total"], len(everything["by_branch"])) == (3, 15)
    assert colombia["total"] == 1
    assert colombia["by_origin"]["internal"] == 0
    assert len(colombia["by_branch"]) == 9
    assert "central" not in colombia["by_branch"] and "miami_doral" not in colombia["by_branch"]
    assert colombia["by_branch"]["medellin_centro"] == 1


def test_a_manager_with_the_other_country_open_sees_both_but_not_central(api, make_user, admin, incidents):
    manager, headers = make_user("gerente@brasaland.com", role=Role.MANAGER, location_id=1)
    assert api.put(f"{USERS}/{manager.id}", json={"extra_countries": ["US"]}, headers=admin).status_code == 200

    response = api.get(URL, headers=headers)

    assert sorted(item["branch"] for item in response.json()) == ["medellin_centro", "miami_doral"]


# --- Escrituras -----------------------------------------------------------------------------------


def test_an_account_registers_incidents_in_its_country(api, co_user):
    assert api.post(URL, json=incident("bogota_chapinero"), headers=co_user).status_code == 201


def test_registering_in_another_country_is_403(api, admin, co_user):
    assert_not_allowed(api.post(URL, json=incident("miami_doral"), headers=co_user))
    assert api.get(URL, headers=admin).json() == []


def test_only_admins_register_in_central(api, admin, co_user):
    assert_central_forbidden(api.post(URL, json=incident("central", origin="internal"), headers=co_user))
    assert api.post(URL, json=incident("central", origin="internal"), headers=admin).status_code == 201


@pytest.mark.parametrize(("incident_id", "check"), [(2, assert_not_allowed), (3, assert_central_forbidden)])
def test_changing_the_status_outside_the_visible_branches_is_403_and_changes_nothing(
    api, admin, co_user, incidents, incident_id, check
):
    check(api.patch(f"{URL}/{incident_id}/status", json={"status": "in_progress"}, headers=co_user))

    assert api.get(f"{URL}/{incident_id}", headers=admin).json()["status"] == "open"


def test_an_unknown_incident_is_still_404(api, co_user):
    assert api.get(f"{URL}/99", headers=co_user).status_code == 404
