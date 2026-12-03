"""`uv run --env-file .env copy-tinydb [--from <ruta>]`: copia proveedores e incidencias de TinyDB a Supabase (PR 6).

Hasta el PR 6, el directorio de proveedores y el gestor de incidencias guardaban sus datos en
`storage/brasaland-db.json` (TinyDB). Este comando los copia, una sola vez, a las tablas que crea
`migrations/009_suppliers_incidents.sql`:

- **Conserva los IDs y las fechas.** La telemetría ya guardada (`supplier_id` de las entradas y de las
  alertas de precio) apunta a los IDs de TinyDB. Después ajusta las secuencias de Postgres para que el
  siguiente alta continúe tras el último ID.
- **Es idempotente.** Una fila que ya está (mismo ID, o misma `source_id` en el log del seed) no se
  toca. Se puede repetir sin duplicar nada.
- **Valida cada registro** con los modelos de la API antes de escribir. Si alguno no es válido, o si
  un nombre de proveedor choca con otro ya guardado, no escribe nada (una sola transacción) y termina
  con código 1.
- **Empieza el historial de tarifas:** por cada proveedor copiado, una fila con su tarifa vigente y la
  fecha de su última actualización. TinyDB no guardaba las anteriores.
- **Une las entradas del inventario con el directorio** (decisión 4): pone `supplier_id` a las entradas
  que no lo tienen y cuyo `supplier_name` está en el directorio (`inventory/links.py`).
- **No modifica el JSON.** Comprobados los totales, se mueve a `storage/backups/` a mano.

Lee el JSON con `json`, sin TinyDB: la API ya no lo usa para datos de negocio. Usuarios y perfiles
siguen en TinyDB (`storage/auth-db.json`) y este comando no los toca.
"""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, func, select, text

from app.core.config import ConfigError
from app.core.database import get_engine
from app.domains.incidents.database import INCIDENTS_TABLE, SEED_LOG_TABLE, IncidentRow, IncidentSeedLogRow
from app.domains.incidents.models import Incident
from app.domains.inventory.links import link_entries
from app.domains.suppliers.database import SUPPLIERS_TABLE, SupplierRateRow, SupplierRow
from app.domains.suppliers.models import Supplier

SERVICE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = SERVICE_ROOT / "storage" / "brasaland-db.json"


class CopyError(Exception):
    """Un problema con el archivo o con sus datos; el mensaje dice qué corregir."""


@dataclass
class TableResult:
    copied: int = 0
    existing: int = 0
    total_in_db: int = 0


@dataclass
class CopyResult:
    suppliers: TableResult
    incidents: TableResult
    seed_log: TableResult
    linked_entries: int = 0


def _error(message: str) -> None:
    """Los errores van a stderr; stdout queda para el resultado."""
    print(message, file=sys.stderr)


def load_source(path: Path) -> dict[str, dict[str, dict]]:
    """Las tablas del archivo TinyDB: {tabla: {doc_id: documento}}. Una tabla que falta, vacía."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise CopyError(f"No existe el archivo {path}.") from error
    except (OSError, UnicodeDecodeError) as error:
        raise CopyError(f"No se pudo leer {path}: {error}") from error
    except json.JSONDecodeError as error:
        raise CopyError(f"{path} no es un JSON válido (línea {error.lineno}).") from error
    if not isinstance(data, dict):
        raise CopyError(f"{path} no tiene el formato de TinyDB (un objeto con una clave por tabla).")
    tables = {}
    for name in (SUPPLIERS_TABLE, INCIDENTS_TABLE, SEED_LOG_TABLE):
        table = data.get(name, {})
        if not isinstance(table, dict):
            raise CopyError(f"La tabla {name} de {path} no tiene el formato de TinyDB.")
        tables[name] = table
    return tables


def _doc_id(table: str, key: str) -> int:
    if not key.isdigit():
        raise CopyError(f"La tabla {table} tiene un ID que no es un número: {key!r}.")
    return int(key)


def _validated_suppliers(documents: dict[str, dict]) -> list[Supplier]:
    suppliers = []
    for key, document in documents.items():
        try:
            suppliers.append(Supplier.model_validate({**document, "id": _doc_id(SUPPLIERS_TABLE, key)}))
        except ValidationError as error:
            raise CopyError(f"El proveedor {key} no es válido: {error.errors()[0]['msg']}") from error
    return sorted(suppliers, key=lambda supplier: supplier.id)


def _validated_incidents(documents: dict[str, dict]) -> list[Incident]:
    incidents = []
    for key, document in documents.items():
        try:
            incidents.append(Incident.model_validate({**document, "id": _doc_id(INCIDENTS_TABLE, key)}))
        except ValidationError as error:
            raise CopyError(f"La incidencia {key} no es válida: {error.errors()[0]['msg']}") from error
    return sorted(incidents, key=lambda incident: incident.id)


def _validated_seed_log(documents: dict[str, dict], incident_ids: set[int]) -> list[tuple[str, int]]:
    rows = []
    for key, document in documents.items():
        source_id, incident_id = document.get("source_id"), document.get("incident_id")
        if not isinstance(source_id, str) or not source_id or not isinstance(incident_id, int):
            raise CopyError(f"La fila {key} de {SEED_LOG_TABLE} no tiene source_id e incident_id válidos.")
        if incident_id not in incident_ids:
            raise CopyError(
                f"La fila {key} de {SEED_LOG_TABLE} apunta a la incidencia {incident_id}, que no está en el archivo."
            )
        rows.append((source_id, incident_id))
    return rows


def _supplier_row(supplier: Supplier) -> SupplierRow:
    data = supplier.model_dump(mode="json")
    data["updated_at"] = supplier.updated_at
    return SupplierRow(**data)


def _incident_row(incident: Incident) -> IncidentRow:
    data = incident.model_dump(mode="json")
    data["created_at"], data["updated_at"] = incident.created_at, incident.updated_at
    return IncidentRow(**data)


def _count(session: Session, model) -> int:
    return session.exec(select(func.count()).select_from(model)).one()


def _reset_sequences(session: Session) -> None:
    """En Postgres, el siguiente ID de cada tabla continúa tras el último (las copias fijan el ID a mano).

    En SQLite (pruebas) no hace falta: el siguiente ID ya es el máximo más uno.
    """
    if session.get_bind().dialect.name != "postgresql":
        return
    for table in (SUPPLIERS_TABLE, INCIDENTS_TABLE):
        session.connection().execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"COALESCE((SELECT max(id) FROM {table}), 1), (SELECT max(id) FROM {table}) IS NOT NULL)"
            )
        )


def copy(tables: dict[str, dict[str, dict]], session: Session) -> CopyResult:
    """Copia lo que falte y confirma la transacción. CopyError o SQLAlchemyError dejan la base como estaba."""
    suppliers = _validated_suppliers(tables[SUPPLIERS_TABLE])
    incidents = _validated_incidents(tables[INCIDENTS_TABLE])
    seed_log = _validated_seed_log(tables[SEED_LOG_TABLE], {incident.id for incident in incidents})
    result = CopyResult(TableResult(), TableResult(), TableResult())

    copied_suppliers = []
    for supplier in suppliers:
        if session.get(SupplierRow, supplier.id) is not None:
            result.suppliers.existing += 1
            continue
        session.add(_supplier_row(supplier))
        copied_suppliers.append(supplier)
    result.suppliers.copied = len(copied_suppliers)
    # Los proveedores se escriben antes que su historial (clave foránea): sin `Relationship`, el ORM no
    # sabe ordenar las dos tablas en el mismo flush.
    session.flush()
    for supplier in copied_suppliers:
        session.add(
            SupplierRateRow(
                supplier_id=supplier.id,
                rate_per_unit=supplier.rate_per_unit,
                currency=supplier.currency.value,
                recorded_at=supplier.updated_at,
            )
        )
    session.flush()

    for incident in incidents:
        if session.get(IncidentRow, incident.id) is not None:
            result.incidents.existing += 1
            continue
        session.add(_incident_row(incident))
        result.incidents.copied += 1
    session.flush()

    for source_id, incident_id in seed_log:
        if session.get(IncidentSeedLogRow, source_id) is not None:
            result.seed_log.existing += 1
            continue
        session.add(IncidentSeedLogRow(source_id=source_id, incident_id=incident_id))
        result.seed_log.copied += 1
    session.flush()

    _reset_sequences(session)
    result.linked_entries = link_entries(session)
    result.suppliers.total_in_db = _count(session, SupplierRow)
    result.incidents.total_in_db = _count(session, IncidentRow)
    result.seed_log.total_in_db = _count(session, IncidentSeedLogRow)
    session.commit()
    return result


def _report(result: CopyResult) -> None:
    for label, table in (
        ("Proveedores", result.suppliers),
        ("Incidencias", result.incidents),
        ("Log del seed de incidencias", result.seed_log),
    ):
        print(f"{label}: {table.copied} copiados, {table.existing} ya estaban; {table.total_in_db} en la base.")
    print(f"Entradas del inventario unidas a su proveedor: {result.linked_entries}.")


def main(argv: list[str] | None = None, engine=None) -> int:
    """Devuelve el código de salida: 0 si termina bien y 1 si hay un error (sin cambios en la base)."""
    parser = argparse.ArgumentParser(
        prog="copy-tinydb", description="Copia proveedores e incidencias de TinyDB a Supabase."
    )
    parser.add_argument("--from", dest="source", type=Path, default=DEFAULT_SOURCE, help="Archivo TinyDB de origen")
    args = parser.parse_args(argv)
    source = args.source.expanduser().resolve()

    try:
        tables = load_source(source)
        engine = engine or get_engine()
        with Session(engine) as session:
            try:
                result = copy(tables, session)
            except (CopyError, SQLAlchemyError):
                session.rollback()
                raise
    except CopyError as error:
        _error(f"{error} No se copió nada.")
        return 1
    except ConfigError as error:
        _error(f"{error} Ejecuta el comando con --env-file .env.")
        return 1
    except SQLAlchemyError as error:
        driver_error = getattr(error, "orig", None) or error
        first_line = (str(driver_error).strip().splitlines() or ["sin detalle"])[0]
        hint = ""
        if "does not exist" in first_line or "no such table" in first_line:
            hint = " Aplica antes migrations/009_suppliers_incidents.sql en Supabase."
        elif "unique" in first_line.lower() or "duplicate" in first_line.lower():
            hint = " Un nombre de proveedor ya existe en la base con otro ID; revísalo antes de repetir la copia."
        _error(f"La base rechazó la copia ({type(driver_error).__name__}: {first_line}). No se copió nada.{hint}")
        return 1

    print(f"Origen: {source}")
    _report(result)
    return 0


def run() -> None:
    sys.exit(main())


if __name__ == "__main__":
    run()
