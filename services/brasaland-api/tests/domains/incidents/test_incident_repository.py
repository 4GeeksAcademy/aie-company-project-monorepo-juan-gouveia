"""Repositorio SQLModel del gestor de incidencias (PR 6)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app.domains.incidents.database import IncidentRow, IncidentSeedLogRow
from app.domains.incidents.exceptions import InvalidTransitionError
from app.domains.incidents.incident_repository import IncidentRepository
from app.domains.incidents.models import IncidentCreate, IncidentRecord, IncidentStatus

T0 = datetime(2026, 11, 8, 12, 0, tzinfo=UTC)


def new(**changes) -> IncidentCreate:
    data = {
        "title": "Freidora sin temperatura",
        "description": "La freidora 2 no pasa de 120 grados.",
        "category": "equipment_failure",
        "origin": "branch",
        "branch": "miami_doral",
    }
    return IncidentCreate(**{**data, **changes})


def record(status="resolved", **changes) -> IncidentRecord:
    return IncidentRecord(**new(**changes).model_dump(exclude={"status"}), status=status)


@pytest.fixture
def repository(incident_repository):
    return incident_repository


def test_create_assigns_id_and_equal_timestamps(repository):
    incident = repository.create(new(), now=T0)
    assert incident.id == 1
    assert incident.status == IncidentStatus.OPEN
    assert incident.created_at == incident.updated_at == T0
    assert repository.get(1) == incident


def test_get_missing_returns_none(repository):
    assert repository.get(99) is None


def test_empty_database_reads_do_not_fail(repository):
    assert repository.list() == []
    summary = repository.summary()
    assert summary.total == 0
    assert set(summary.by_status.values()) == {0}
    assert len(summary.by_category) == 8 and len(summary.by_origin) == 3 and len(summary.by_branch) == 15


def test_list_is_newest_first_and_filters_combine(repository):
    repository.create(new(branch="central", origin="internal"), now=T0)
    repository.create(new(category="pos_system"), now=T0 + timedelta(hours=1))
    repository.create(new(), now=T0 + timedelta(hours=2))

    assert [incident.id for incident in repository.list()] == [3, 2, 1]
    assert [incident.id for incident in repository.list(branch="miami_doral", category="equipment_failure")] == [3]
    assert [incident.id for incident in repository.list(origin="internal")] == [1]
    assert repository.list(status="resolved") == []


def test_update_status_follows_the_lifecycle(repository):
    repository.create(new(), now=T0)
    moved = repository.update_status(1, IncidentStatus.IN_PROGRESS, now=T0 + timedelta(minutes=5))
    assert moved.status == IncidentStatus.IN_PROGRESS
    assert moved.created_at == T0 and moved.updated_at == T0 + timedelta(minutes=5)
    assert repository.update_status(1, IncidentStatus.RESOLVED).status == IncidentStatus.RESOLVED


@pytest.mark.parametrize(
    ("path", "target"),
    [
        ([], IncidentStatus.RESOLVED),
        ([], IncidentStatus.OPEN),
        ([IncidentStatus.IN_PROGRESS], IncidentStatus.OPEN),
        ([IncidentStatus.IN_PROGRESS, IncidentStatus.RESOLVED], IncidentStatus.DISCARDED),
        ([IncidentStatus.DISCARDED], IncidentStatus.IN_PROGRESS),
    ],
)
def test_invalid_transitions_are_rejected_without_changes(repository, path, target):
    repository.create(new(), now=T0)
    for status in path:
        repository.update_status(1, status)
    before = repository.get(1)
    with pytest.raises(InvalidTransitionError):
        repository.update_status(1, target)
    assert repository.get(1) == before


def test_update_status_of_missing_incident_returns_none(repository):
    assert repository.update_status(5, IncidentStatus.IN_PROGRESS) is None


def test_summary_counts_every_breakdown(repository):
    repository.create(new())
    repository.create(new(category="supply_issue", branch="central", origin="internal"))
    repository.update_status(2, IncidentStatus.DISCARDED)

    summary = repository.summary()
    assert summary.total == 2
    assert summary.by_status[IncidentStatus.OPEN] == 1 and summary.by_status[IncidentStatus.DISCARDED] == 1
    assert summary.by_category["equipment_failure"] == 1 and summary.by_category["supply_issue"] == 1
    assert summary.by_origin["branch"] == 1 and summary.by_origin["internal"] == 1
    assert summary.by_branch["miami_doral"] == 1 and summary.by_branch["central"] == 1
    assert summary.by_branch["fort_lauderdale"] == 0


def test_seed_insert_is_idempotent_by_source_id(repository):
    created_at = datetime(2024, 1, 14, tzinfo=UTC)
    incident = repository.create_from_seed("BRS-000001", record(), created_at)
    assert incident.status == IncidentStatus.RESOLVED
    assert incident.created_at == incident.updated_at == created_at
    assert repository.is_seeded("BRS-000001")

    assert repository.create_from_seed("BRS-000001", record(), created_at) is None
    assert len(repository.list()) == 1
    # Mismo título y fecha con otro incident_id: es otro registro del CSV y se inserta.
    assert repository.create_from_seed("BRS-000002", record(), created_at) is not None


def test_seed_id_is_not_stored_in_the_incident(repository, inventory_engine):
    repository.create_from_seed("BRS-000001", record(), T0)
    assert "source_id" not in repository.get(1).model_dump()
    with Session(inventory_engine) as session:
        assert "BRS-000001" not in str([row.model_dump() for row in session.exec(select(IncidentRow)).all()])
        assert session.get(IncidentSeedLogRow, "BRS-000001").incident_id == 1


def test_ids_continue_when_another_process_inserted(repository, inventory_engine):
    # Simula el seed con la API arrancada: dos repositorios sobre la misma base.
    repository.create(new())
    script = IncidentRepository(inventory_engine)
    script.create_from_seed("BRS-000001", record(), T0)
    assert repository.create(new()).id == 3


def test_page_filters_counts_and_slices_in_the_database(repository):
    for day in range(5):
        repository.create(new(branch="central" if day % 2 else "miami_doral"), now=T0 + timedelta(days=day))

    page, total = repository.page(branch="miami_doral", limit=2, offset=1)

    assert total == 3
    assert [incident.id for incident in page] == [3, 1]
