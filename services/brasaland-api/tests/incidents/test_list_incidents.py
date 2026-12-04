"""`GET /incidents`: la ruta `list_incidents`, su orden y sus filtros."""

from datetime import timedelta

import pytest
from fastapi import Response

from app.domains.incidents.manager_router import list_incidents
from app.domains.incidents.models import Branch, IncidentCategory, IncidentOrigin, IncidentStatus
from tests.incidents.helpers import T0


def listing(repository, status=None, origin=None, branch=None, category=None, limit=None, offset=0, response=None):
    return list_incidents(
        response=response or Response(),
        status=status,
        origin=origin,
        branch=branch,
        category=category,
        limit=limit,
        offset=offset,
        visible=None,
        repository=repository,
    )


def test_lin_f1_without_filters_returns_newest_first(repository, add_incident):
    oldest = add_incident(now=T0)
    newest = add_incident(now=T0 + timedelta(hours=2))
    middle = add_incident(now=T0 + timedelta(hours=1))

    assert [incident.id for incident in listing(repository)] == [newest.id, middle.id, oldest.id]


def test_lin_l1_same_instant_is_ordered_by_descending_id(repository, add_incident):
    first = add_incident(now=T0)
    second = add_incident(now=T0)

    assert [incident.id for incident in listing(repository)] == [second.id, first.id]


def test_lin_l1_four_filters_combined_return_only_full_matches(repository, add_incident):
    match = add_incident(status="in_progress", origin="customer", branch="miami_doral", category="customer_complaint")
    add_incident(status="open", origin="customer", branch="miami_doral", category="customer_complaint")
    add_incident(status="in_progress", origin="internal", branch="miami_doral", category="customer_complaint")
    add_incident(status="in_progress", origin="customer", branch="miami_kendall", category="customer_complaint")
    add_incident(status="in_progress", origin="customer", branch="miami_doral", category="pos_system")

    found = listing(
        repository,
        status=IncidentStatus.IN_PROGRESS,
        origin=IncidentOrigin.CUSTOMER,
        branch=Branch.MIAMI_DORAL,
        category=IncidentCategory.CUSTOMER_COMPLAINT,
    )

    assert [incident.id for incident in found] == [match.id]


def test_lin_l1_empty_database_returns_empty_list(repository):
    assert listing(repository) == []


@pytest.mark.parametrize(
    ("enum", "value"),
    [(IncidentStatus, "OPEN"), (IncidentStatus, "closed"), (IncidentOrigin, "phone"), (Branch, "medellin"),
     (IncidentCategory, "CUSTOMER_COMPLAINT")],
)
def test_lin_x1_filter_values_outside_the_briefing_or_legacy_are_rejected(enum, value):
    # FastAPI valida el parámetro con estos enums: un valor legacy o inventado no llega a la ruta.
    with pytest.raises(ValueError):
        enum(value)


# --- Paginación (limit, offset y X-Total-Count) ----------------------------------------------------


def ids_of(incidents):
    return [incident.id for incident in incidents]


def test_lin_p1_without_limit_returns_all_and_the_total(repository, add_incident):
    created = [add_incident(now=T0 + timedelta(minutes=n)) for n in range(3)]
    response = Response()

    assert ids_of(listing(repository, response=response)) == [c.id for c in reversed(created)]
    assert response.headers["X-Total-Count"] == "3"


def test_lin_p1_limit_and_offset_return_one_page_of_the_ordered_list(repository, add_incident):
    created = [add_incident(now=T0 + timedelta(minutes=n)) for n in range(5)]
    newest_first = [c.id for c in reversed(created)]
    response = Response()

    assert ids_of(listing(repository, limit=2, offset=0)) == newest_first[0:2]
    assert ids_of(listing(repository, limit=2, offset=2, response=response)) == newest_first[2:4]
    assert ids_of(listing(repository, limit=2, offset=4)) == newest_first[4:]
    # El total no depende de la página.
    assert response.headers["X-Total-Count"] == "5"


def test_lin_p1_total_counts_only_the_filtered_incidents(repository, add_incident):
    add_incident(status="in_progress")
    add_incident(status="in_progress")
    add_incident(status="open")
    response = Response()

    page = listing(repository, status=IncidentStatus.IN_PROGRESS, limit=1, response=response)

    assert len(page) == 1
    assert response.headers["X-Total-Count"] == "2"


def test_lin_p1_offset_past_the_end_is_an_empty_page_with_the_total(repository, add_incident):
    add_incident()
    response = Response()

    assert listing(repository, limit=50, offset=10, response=response) == []
    assert response.headers["X-Total-Count"] == "1"


def test_lin_p1_offset_without_limit_returns_the_rest(repository, add_incident):
    created = [add_incident(now=T0 + timedelta(minutes=n)) for n in range(3)]

    assert ids_of(listing(repository, offset=1)) == [created[1].id, created[0].id]
