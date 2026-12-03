"""`copy-tinydb`: copia de proveedores e incidencias de TinyDB a Supabase (PR 6, decisión 3).

Usa la base SQLite temporal de `inventory_engine`, que ya tiene las tablas de la migración 009.
"""

import json
from datetime import UTC, datetime

import pytest
from sqlmodel import Session, create_engine, select

from app.core.copy_tinydb import main
from app.domains.incidents.database import IncidentRow, IncidentSeedLogRow
from app.domains.suppliers.database import SupplierRateRow, SupplierRow

SUPPLIER = {
    "name": "Carnes del Valle",
    "country": "Colombia",
    "categories": ["carne"],
    "rate_per_unit": 18500.0,
    "currency": "COP",
    "status": "active",
    "contact_email": "ventas@carnesdelvalle.co",
    "notes": None,
    "updated_at": "2026-11-03T10:00:00+00:00",
}
MIAMI = {
    **SUPPLIER,
    "name": "Miami Meat",
    "country": "USA",
    "currency": "USD",
    "rate_per_unit": 6.5,
    "status": "suspended",
    "contact_email": None,
    "updated_at": "2026-11-04T12:30:00+00:00",
}
INCIDENT = {
    "title": "Nevera sin frío",
    "description": "La nevera de carnes no enfría desde la mañana.",
    "category": "equipment_failure",
    "status": "resolved",
    "origin": "customer",
    "branch": "medellin_centro",
    "created_at": "2026-10-01T00:00:00+00:00",
    "updated_at": "2026-10-01T00:00:00+00:00",
}


def write_source(tmp_path, suppliers=None, incidents=None, seed_log=None):
    path = tmp_path / "brasaland-db.json"
    data = {
        "suppliers": suppliers if suppliers is not None else {"1": SUPPLIER, "3": MIAMI},
        "incidents": incidents if incidents is not None else {"1": INCIDENT, "2": {**INCIDENT, "status": "open"}},
        "incident_seed_log": seed_log if seed_log is not None else {"1": {"source_id": "INC-001", "incident_id": 1}},
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def rows(engine, model):
    with Session(engine) as session:
        return session.exec(select(model)).all()


def utc(value: datetime) -> datetime:
    # SQLite devuelve las fechas sin zona; Postgres, con ella.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def test_copies_suppliers_incidents_and_seed_log_keeping_ids_and_dates(tmp_path, inventory_engine, capsys):
    assert main(["--from", str(write_source(tmp_path))], engine=inventory_engine) == 0

    suppliers = {row.id: row for row in rows(inventory_engine, SupplierRow)}
    assert set(suppliers) == {1, 3}
    assert suppliers[3].name == "Miami Meat"
    assert suppliers[3].categories == ["carne"]
    assert suppliers[3].status == "suspended"
    assert utc(suppliers[1].updated_at) == datetime(2026, 11, 3, 10, tzinfo=UTC)

    incidents = {row.id: row for row in rows(inventory_engine, IncidentRow)}
    assert set(incidents) == {1, 2}
    assert incidents[2].status == "open"
    assert utc(incidents[1].created_at) == datetime(2026, 10, 1, tzinfo=UTC)

    assert [(row.source_id, row.incident_id) for row in rows(inventory_engine, IncidentSeedLogRow)] == [("INC-001", 1)]
    output = capsys.readouterr().out
    assert "Proveedores: 2 copiados, 0 ya estaban; 2 en la base." in output
    assert "Incidencias: 2 copiados, 0 ya estaban; 2 en la base." in output
    assert "Log del seed de incidencias: 1 copiados, 0 ya estaban; 1 en la base." in output


def test_starts_the_rate_history_with_the_current_rate(tmp_path, inventory_engine):
    main(["--from", str(write_source(tmp_path))], engine=inventory_engine)

    history = sorted(rows(inventory_engine, SupplierRateRow), key=lambda row: row.supplier_id)
    assert [(row.supplier_id, row.rate_per_unit, row.currency, row.recorded_by) for row in history] == [
        (1, 18500.0, "COP", None),
        (3, 6.5, "USD", None),
    ]
    assert utc(history[1].recorded_at) == datetime(2026, 11, 4, 12, 30, tzinfo=UTC)


def test_is_idempotent(tmp_path, inventory_engine, capsys):
    source = str(write_source(tmp_path))
    main(["--from", source], engine=inventory_engine)
    capsys.readouterr()

    assert main(["--from", source], engine=inventory_engine) == 0

    assert len(rows(inventory_engine, SupplierRow)) == 2
    assert len(rows(inventory_engine, SupplierRateRow)) == 2
    assert len(rows(inventory_engine, IncidentRow)) == 2
    assert "Proveedores: 0 copiados, 2 ya estaban; 2 en la base." in capsys.readouterr().out


def test_new_rows_continue_after_the_copied_ids(tmp_path, inventory_engine):
    main(["--from", str(write_source(tmp_path))], engine=inventory_engine)

    with Session(inventory_engine) as session:
        supplier = SupplierRow(**{**SUPPLIER, "name": "Nuevo", "updated_at": datetime.now(UTC)})
        session.add(supplier)
        session.commit()
        assert supplier.id == 4


def test_an_invalid_record_copies_nothing(tmp_path, inventory_engine, capsys):
    bad = {**MIAMI, "currency": "COP"}
    source = write_source(tmp_path, suppliers={"1": SUPPLIER, "3": bad})

    assert main(["--from", str(source)], engine=inventory_engine) == 1

    assert rows(inventory_engine, SupplierRow) == []
    assert rows(inventory_engine, IncidentRow) == []
    assert "El proveedor 3 no es válido" in capsys.readouterr().err


def test_a_seed_log_row_without_its_incident_copies_nothing(tmp_path, inventory_engine, capsys):
    source = write_source(tmp_path, seed_log={"1": {"source_id": "INC-009", "incident_id": 9}})

    assert main(["--from", str(source)], engine=inventory_engine) == 1

    assert rows(inventory_engine, SupplierRow) == []
    assert "apunta a la incidencia 9" in capsys.readouterr().err


def test_a_name_taken_by_another_id_copies_nothing(tmp_path, inventory_engine, capsys):
    # El índice único del nombre (migración 009) rechaza la copia a mitad: no queda nada escrito.
    with Session(inventory_engine) as session:
        session.add(SupplierRow(**{**SUPPLIER, "id": 7, "name": "CARNES DEL VALLE", "updated_at": datetime.now(UTC)}))
        session.commit()

    assert main(["--from", str(write_source(tmp_path))], engine=inventory_engine) == 1

    assert [row.id for row in rows(inventory_engine, SupplierRow)] == [7]
    assert rows(inventory_engine, IncidentRow) == []
    assert "Un nombre de proveedor ya existe en la base con otro ID" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (None, "No existe el archivo"),
        ("{no es json", "no es un JSON válido"),
        ("[]", "no tiene el formato de TinyDB"),
        ('{"suppliers": []}', "La tabla suppliers"),
    ],
)
def test_a_bad_source_file_copies_nothing(tmp_path, inventory_engine, capsys, content, message):
    path = tmp_path / "brasaland-db.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert main(["--from", str(path)], engine=inventory_engine) == 1

    assert message in capsys.readouterr().err
    assert rows(inventory_engine, SupplierRow) == []


def test_missing_tables_ask_for_the_migration(tmp_path, capsys):
    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")

    assert main(["--from", str(write_source(tmp_path))], engine=engine) == 1

    assert "Aplica antes migrations/009_suppliers_incidents.sql" in capsys.readouterr().err
    engine.dispose()


def test_missing_tables_in_the_source_are_empty(tmp_path, inventory_engine, capsys):
    path = tmp_path / "brasaland-db.json"
    path.write_text('{"suppliers": {"1": ' + json.dumps(SUPPLIER) + "}}", encoding="utf-8")

    assert main(["--from", str(path)], engine=inventory_engine) == 0

    assert len(rows(inventory_engine, SupplierRow)) == 1
    assert "Incidencias: 0 copiados, 0 ya estaban; 0 en la base." in capsys.readouterr().out


def test_links_existing_inventory_entries_to_the_copied_suppliers(tmp_path, inventory_engine, capsys):
    from app.domains.inventory.models import Ingredient, IngredientEntry

    with Session(inventory_engine) as session:
        session.add(Ingredient(name="Falda", sku="BRS-1", unit="kg", category="meat", country="CO"))
        session.flush()
        for name in ("carnes del valle", "Proveedor de paso"):
            session.add(IngredientEntry(ingredient_id=1, quantity=1, supplier_name=name, location_id=1, user_uuid="u"))
        session.commit()

    assert main(["--from", str(write_source(tmp_path))], engine=inventory_engine) == 0

    with Session(inventory_engine) as session:
        linked = [entry.supplier_id for entry in session.exec(select(IngredientEntry).order_by(IngredientEntry.id))]
    assert linked == [1, None]
    assert "Entradas del inventario unidas a su proveedor: 1." in capsys.readouterr().out
