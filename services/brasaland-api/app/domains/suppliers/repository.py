"""Acceso a los proveedores guardados en Supabase (SQLModel, PR 6).

Es la única pieza que conoce la base: el router y el seeder trabajan con modelos Pydantic. Hasta el
PR 6 leía TinyDB; la interfaz pública no cambió, así que el router y el seed tampoco.

Desde el PR 6 guarda también el historial de tarifas (`supplier_rate_history`): una fila en el alta y
otra en cada cambio de tarifa, en la misma transacción que el proveedor.

Cada operación abre su propia sesión y la cierra al terminar. Un fallo de la base (por ejemplo, la
tabla no existe porque falta la migración 009) se convierte en `SuppliersUnavailable`, que el router
responde con 503.
"""

# Las anotaciones se evalúan en diferido: dentro de la clase, `list` es el método y no el tipo.
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, TypeVar

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import Session, col, func, select

from app.domains.suppliers.database import SupplierRateRow, SupplierRow
from app.domains.suppliers.exceptions import DuplicateSupplierError, SuppliersUnavailable
from app.domains.suppliers.models import Category, Country, RateChange, Supplier, SupplierCreate, SupplierStatus

if TYPE_CHECKING:
    from sqlalchemy import Engine

T = TypeVar("T")


def normalize_name(name: str) -> str:
    """Clave para comparar nombres: sin espacios extremos y sin distinguir mayúsculas."""
    return name.strip().casefold()


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """SQLite (pruebas) devuelve las fechas sin zona; Postgres, con ella. La API responde siempre en UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class SupplierRepository:
    def __init__(self, engine: Engine):
        self._engine = engine

    def close(self) -> None:
        """Nada que cerrar: cada operación cierra su sesión. Se conserva por compatibilidad con el seed."""

    # --- Lectura ---------------------------------------------------------------------------

    def list(self, country: Country | None = None, category: Category | None = None) -> list[Supplier]:
        """Todos los proveedores, por ID; los filtros se combinan (por ejemplo, carne en USA).

        La categoría se filtra después de leer: `categories` es una lista (jsonb) y el directorio
        tiene unas decenas de proveedores.
        """

        def query(session: Session) -> list[Supplier]:
            statement = select(SupplierRow).order_by(col(SupplierRow.id))
            if country is not None:
                statement = statement.where(col(SupplierRow.country) == Country(country).value)
            return [self._to_supplier(row) for row in session.exec(statement).all()]

        suppliers = self._run(query)
        if category is not None:
            suppliers = [supplier for supplier in suppliers if category in supplier.categories]
        return suppliers

    def get(self, supplier_id: int) -> Supplier | None:
        def query(session: Session) -> Supplier | None:
            row = session.get(SupplierRow, supplier_id)
            return None if row is None else self._to_supplier(row)

        return self._run(query)

    def find_by_name(self, name: str) -> Supplier | None:
        def query(session: Session) -> Supplier | None:
            row = self._row_by_name(session, name)
            return None if row is None else self._to_supplier(row)

        return self._run(query)

    def count(self) -> int:
        return self._run(lambda session: session.exec(select(func.count()).select_from(SupplierRow)).one())

    def is_empty(self) -> bool:
        return self.count() == 0

    # --- Escritura -------------------------------------------------------------------------

    def create(self, data: SupplierCreate, recorded_by: str | None = None) -> Supplier:
        """Guarda un proveedor nuevo y su primera tarifa en el historial; `updated_at` es la fecha de esa tarifa.

        El nombre se comprueba antes de escribir (409 con un mensaje claro), y el índice único de la
        migración 009 lo garantiza también si dos altas con el mismo nombre llegan a la vez.
        `recorded_by` es el usuario que la registra (None en el seed).
        """
        name = data.name

        def write(session: Session) -> Supplier:
            if self._row_by_name(session, name) is not None:
                raise DuplicateSupplierError(name)
            row = SupplierRow(**data.model_dump(mode="json"), updated_at=utc_now())
            session.add(row)
            try:
                # Primero el proveedor, para tener su ID: sin `Relationship`, el ORM no ordena las dos tablas.
                session.flush()
            except IntegrityError as error:
                session.rollback()
                raise DuplicateSupplierError(name) from error
            session.add(self._rate_row(row, recorded_by))
            session.commit()
            session.refresh(row)
            return self._to_supplier(row)

        return self._run(write)

    def update_rate(self, supplier_id: int, rate_per_unit: float, recorded_by: str | None = None) -> Supplier | None:
        """Cambia la tarifa, registra el timestamp exacto del cambio y lo añade al historial."""

        def write(session: Session) -> Supplier | None:
            row = self._locked_row(session, supplier_id)
            if row is None:
                return None
            row.rate_per_unit = rate_per_unit
            row.updated_at = utc_now()
            session.add(row)
            session.add(self._rate_row(row, recorded_by))
            session.commit()
            session.refresh(row)
            return self._to_supplier(row)

        return self._run(write)

    def rate_history(self, supplier_id: int) -> list[RateChange] | None:
        """Las tarifas del proveedor, de la más reciente a la más antigua; None si el proveedor no existe."""

        def query(session: Session) -> list[RateChange] | None:
            if session.get(SupplierRow, supplier_id) is None:
                return None
            statement = (
                select(SupplierRateRow)
                .where(col(SupplierRateRow.supplier_id) == supplier_id)
                .order_by(col(SupplierRateRow.recorded_at).desc(), col(SupplierRateRow.id).desc())
            )
            return [
                RateChange(
                    rate_per_unit=row.rate_per_unit,
                    currency=row.currency,
                    recorded_at=as_utc(row.recorded_at),
                    recorded_by=row.recorded_by,
                )
                for row in session.exec(statement).all()
            ]

        return self._run(query)

    def update_status(self, supplier_id: int, status: SupplierStatus) -> Supplier | None:
        """Activa o suspende. No toca `updated_at`, que es la fecha de la última tarifa."""
        # SupplierStatus(...) también rechaza un texto que no sea un estado del briefing.
        return self._update(supplier_id, status=SupplierStatus(status).value)

    def delete(self, supplier_id: int) -> Supplier | None:
        """Elimina y devuelve el proveedor; None si no existe."""

        def write(session: Session) -> Supplier | None:
            row = session.get(SupplierRow, supplier_id)
            if row is None:
                return None
            supplier = self._to_supplier(row)
            session.delete(row)
            session.commit()
            return supplier

        return self._run(write)

    # --- Internos --------------------------------------------------------------------------

    def _update(self, supplier_id: int, **changes) -> Supplier | None:
        def write(session: Session) -> Supplier | None:
            row = self._locked_row(session, supplier_id)
            if row is None:
                return None
            for field, value in changes.items():
                setattr(row, field, value)
            session.add(row)
            session.commit()
            session.refresh(row)
            return self._to_supplier(row)

        return self._run(write)

    @staticmethod
    def _locked_row(session: Session, supplier_id: int) -> SupplierRow | None:
        # FOR UPDATE: dos cambios a la vez sobre el mismo proveedor se aplican uno tras otro.
        return session.exec(select(SupplierRow).where(col(SupplierRow.id) == supplier_id).with_for_update()).first()

    @staticmethod
    def _rate_row(row: SupplierRow, recorded_by: str | None) -> SupplierRateRow:
        return SupplierRateRow(
            supplier_id=row.id,
            rate_per_unit=row.rate_per_unit,
            currency=row.currency,
            recorded_at=row.updated_at,
            recorded_by=recorded_by,
        )

    def _run(self, operation: Callable[[Session], T]) -> T:
        """Ejecuta la operación en una sesión propia; un fallo de la base es SuppliersUnavailable."""
        try:
            with Session(self._engine) as session:
                return operation(session)
        except SQLAlchemyError as error:
            raise SuppliersUnavailable(error) from error

    @staticmethod
    def _row_by_name(session: Session, name: str) -> SupplierRow | None:
        # lower() en la base, como el índice único; casefold() en Python cubre el resto de casos.
        key = normalize_name(name)
        candidates = session.exec(
            select(SupplierRow).where(func.lower(col(SupplierRow.name)) == name.strip().lower())
        ).all()
        return next((row for row in candidates if normalize_name(row.name) == key), None)

    @staticmethod
    def _to_supplier(row: SupplierRow) -> Supplier:
        return Supplier(
            id=row.id,
            name=row.name,
            country=row.country,
            categories=row.categories,
            rate_per_unit=row.rate_per_unit,
            currency=row.currency,
            status=row.status,
            contact_email=row.contact_email,
            notes=row.notes,
            updated_at=as_utc(row.updated_at),
        )
