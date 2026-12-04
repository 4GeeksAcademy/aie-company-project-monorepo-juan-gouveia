"""Acceso a las incidencias del gestor guardadas en Supabase (SQLModel, PR 6).

Es la única pieza del gestor que conoce la base: el router y el seed trabajan con modelos Pydantic.
Hasta el PR 6 leía TinyDB; la interfaz pública se mantiene y añade `page`, que filtra, cuenta y pagina
en la base (con TinyDB se leía todo y se cortaba en Python).

Tablas (`database.py`, migración 009):
- `incidents`: las incidencias.
- `incident_seed_log`: qué filas del CSV histórico ya se cargaron (`incident_id` del CSV → `id`).

Cada operación abre su propia sesión. Un fallo de la base (por ejemplo, falta la migración 009) se
convierte en `IncidentsUnavailable`, que el router responde con 503.
"""

# Las anotaciones se evalúan en diferido: dentro de la clase, `list` es el método y no el tipo.
from __future__ import annotations

from collections.abc import Callable, Collection
from datetime import UTC, datetime
from typing import TYPE_CHECKING, TypeVar

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, col, func, select

from app.domains.incidents.database import IncidentRow, IncidentSeedLogRow
from app.domains.incidents.exceptions import IncidentsUnavailable, InvalidTransitionError
from app.domains.incidents.models import (
    TRANSITIONS,
    Branch,
    Incident,
    IncidentCategory,
    IncidentCreate,
    IncidentOrigin,
    IncidentRecord,
    IncidentStatus,
    IncidentSummary,
)

if TYPE_CHECKING:
    from sqlalchemy import Engine

T = TypeVar("T")


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """SQLite (pruebas) devuelve las fechas sin zona; Postgres, con ella. La API responde siempre en UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class IncidentRepository:
    def __init__(self, engine: Engine):
        self._engine = engine

    def close(self) -> None:
        """Nada que cerrar: cada operación cierra su sesión. Se conserva por compatibilidad con el seed."""

    # --- Lectura ---------------------------------------------------------------------------

    def list(
        self,
        status: IncidentStatus | None = None,
        origin: IncidentOrigin | None = None,
        branch: Branch | None = None,
        category: IncidentCategory | None = None,
    ) -> list[Incident]:
        """Incidencias de la más reciente a la más antigua; los filtros se combinan."""
        incidents, _ = self.page(status=status, origin=origin, branch=branch, category=category)
        return incidents

    def page(
        self,
        status: IncidentStatus | None = None,
        origin: IncidentOrigin | None = None,
        branch: Branch | None = None,
        category: IncidentCategory | None = None,
        limit: int | None = None,
        offset: int = 0,
        branches: Collection[str] | None = None,
    ) -> tuple[list[Incident], int]:
        """Una página del listado y el total que cumple los filtros (dos consultas). Con `branches`, solo las
        de esas sedes (las que ve la cuenta, PR 10)."""
        filters = {"status": status, "origin": origin, "branch": branch, "category": category}
        # str(): admite el enum o su valor en texto, como hacía TinyDB.
        conditions = [
            col(getattr(IncidentRow, field)) == str(value) for field, value in filters.items() if value is not None
        ]
        if branches is not None:
            conditions.append(col(IncidentRow.branch).in_(list(branches)))

        def query(session: Session) -> tuple[list[Incident], int]:
            total = session.exec(select(func.count()).select_from(IncidentRow).where(*conditions)).one()
            statement = (
                select(IncidentRow)
                .where(*conditions)
                .order_by(col(IncidentRow.created_at).desc(), col(IncidentRow.id).desc())
                .offset(offset)
            )
            if limit is not None:
                statement = statement.limit(limit)
            return [self._to_incident(row) for row in session.exec(statement).all()], total

        return self._run(query)

    def get(self, incident_id: int) -> Incident | None:
        def query(session: Session) -> Incident | None:
            row = session.get(IncidentRow, incident_id)
            return None if row is None else self._to_incident(row)

        return self._run(query)

    def summary(self, branches: Collection[str] | None = None) -> IncidentSummary:
        """Totales por estado, categoría, origen y sede, con todos los valores aunque estén en 0.

        Con `branches` (las sedes que ve la cuenta, PR 10), solo cuentan las incidencias de esas sedes, y el
        desglose por sede solo las lista a ellas.
        """
        conditions = [] if branches is None else [col(IncidentRow.branch).in_(list(branches))]
        branch_values = list(Branch) if branches is None else [value for value in Branch if value.value in branches]

        def count_by(session: Session, field: str, values) -> dict:
            column = col(getattr(IncidentRow, field))
            counts = dict(session.exec(select(column, func.count()).where(*conditions).group_by(column)).all())
            return {value: counts.get(value.value, 0) for value in values}

        def query(session: Session) -> IncidentSummary:
            return IncidentSummary(
                total=session.exec(select(func.count()).select_from(IncidentRow).where(*conditions)).one(),
                by_status=count_by(session, "status", IncidentStatus),
                by_category=count_by(session, "category", IncidentCategory),
                by_origin=count_by(session, "origin", IncidentOrigin),
                by_branch=count_by(session, "branch", branch_values),
            )

        return self._run(query)

    def is_seeded(self, source_id: str) -> bool:
        """True si la fila del CSV con ese `incident_id` ya se cargó."""
        return self._run(lambda session: session.get(IncidentSeedLogRow, source_id) is not None)

    def count(self) -> int:
        return self._run(lambda session: session.exec(select(func.count()).select_from(IncidentRow)).one())

    # --- Escritura -------------------------------------------------------------------------

    def create(self, data: IncidentCreate, now: datetime | None = None) -> Incident:
        """Guarda una incidencia nueva; `created_at` y `updated_at` son la hora actual en UTC."""
        moment = now or utc_now()

        def write(session: Session) -> Incident:
            row = self._new_row(data, moment)
            session.add(row)
            session.commit()
            session.refresh(row)
            return self._to_incident(row)

        return self._run(write)

    def create_from_seed(self, source_id: str, data: IncidentRecord, created_at: datetime) -> Incident | None:
        """Carga una fila del CSV histórico. Devuelve None, sin insertar nada, si ya se había cargado.

        La incidencia y su fila del log se escriben en la misma transacción. Si otro proceso carga la
        misma fila a la vez, la clave primaria del log lo impide y no queda nada duplicado.
        """

        def write(session: Session) -> Incident | None:
            if session.get(IncidentSeedLogRow, source_id) is not None:
                return None
            row = self._new_row(data, created_at)
            session.add(row)
            session.flush()
            session.add(IncidentSeedLogRow(source_id=source_id, incident_id=row.id))
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return None
            session.refresh(row)
            return self._to_incident(row)

        return self._run(write)

    def update_status(self, incident_id: int, status: IncidentStatus, now: datetime | None = None) -> Incident | None:
        """Cambia solo el estado (y `updated_at`). None si no existe; InvalidTransitionError si el
        ciclo de vida no permite el cambio."""
        target = IncidentStatus(status)

        def write(session: Session) -> Incident | None:
            # FOR UPDATE: dos cambios a la vez se aplican uno tras otro y el segundo ve el estado nuevo.
            statement = select(IncidentRow).where(col(IncidentRow.id) == incident_id).with_for_update()
            row = session.exec(statement).first()
            if row is None:
                return None
            current = IncidentStatus(row.status)
            allowed = TRANSITIONS[current]
            if target not in allowed:
                raise InvalidTransitionError(current, target, allowed)
            row.status = target.value
            row.updated_at = now or utc_now()
            session.add(row)
            session.commit()
            session.refresh(row)
            return self._to_incident(row)

        return self._run(write)

    # --- Internos --------------------------------------------------------------------------

    def _run(self, operation: Callable[[Session], T]) -> T:
        """Ejecuta la operación en una sesión propia; un fallo de la base es IncidentsUnavailable."""
        try:
            with Session(self._engine) as session:
                return operation(session)
        except SQLAlchemyError as error:
            raise IncidentsUnavailable(error) from error

    @staticmethod
    def _new_row(data: IncidentCreate | IncidentRecord, moment: datetime) -> IncidentRow:
        return IncidentRow(**data.model_dump(mode="json"), created_at=moment, updated_at=moment)

    @staticmethod
    def _to_incident(row: IncidentRow) -> Incident:
        return Incident(
            id=row.id,
            title=row.title,
            description=row.description,
            category=row.category,
            status=row.status,
            origin=row.origin,
            branch=row.branch,
            created_at=as_utc(row.created_at),
            updated_at=as_utc(row.updated_at),
        )
