"""Las tablas de Supabase quedan cerradas a su API REST (migraciones 002 a 009).

Supabase publica las tablas de `public` a los roles `anon` y `authenticated`. Cada tabla de la API
necesita RLS activado y los permisos de esos roles retirados en alguna migración; si se añade un
modelo nuevo sin hacerlo, esta prueba falla.
"""

import re
from pathlib import Path

from sqlmodel import SQLModel

import app.domains.inventory.models  # noqa: F401  (registra las tablas del inventario)
from app.domains.incidents.database import INCIDENTS_METADATA
from app.domains.incidents.models import Branch, IncidentCategory, IncidentOrigin, IncidentStatus
from app.domains.locations.models import LOCATIONS_METADATA
from app.domains.suppliers.database import SUPPLIERS_METADATA
from app.domains.suppliers.models import Category, Country, Currency, SupplierStatus
from app.domains.telemetry.models import TELEMETRY_METADATA

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def all_migrations() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(MIGRATIONS.glob("*.sql")))


def api_tables() -> set[str]:
    return (
        set(SQLModel.metadata.tables)
        | set(TELEMETRY_METADATA.tables)
        | set(LOCATIONS_METADATA.tables)
        | set(SUPPLIERS_METADATA.tables)
        | set(INCIDENTS_METADATA.tables)
    )


def test_every_api_table_has_row_level_security():
    sql = all_migrations()
    assert api_tables() == {
        "ingredients",
        "ingredient_entries",
        "ingredient_exits",
        "telemetry_events",
        "locations",
        "suppliers",
        "supplier_rate_history",
        "incidents",
        "incident_seed_log",
    }
    for table in api_tables():
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;" in sql, table


def test_every_api_table_is_revoked_from_the_supabase_rest_roles():
    revokes = [line for line in all_migrations().splitlines() if line.startswith("REVOKE ALL ON ")]
    for table in api_tables():
        assert any(table in line and line.endswith("FROM anon, authenticated;") for line in revokes), table


# Tablas que crean las migraciones, con su esquema si no es `public` (p. ej. `ops.job_runs`). Las de
# `reporting` y `ops` no son modelos de la API (las usan el pipeline y el script nocturno), así que las
# dos pruebas anteriores no las ven.
CREATE_TABLE = re.compile(r"^create table if not exists ([a-z_][a-z0-9_.]*)", re.IGNORECASE | re.MULTILINE)


def migration_tables() -> set[str]:
    return set(CREATE_TABLE.findall(all_migrations()))


def test_every_migration_table_is_closed_to_the_supabase_rest_roles():
    sql = all_migrations()
    revokes = [line for line in sql.splitlines() if line.startswith("REVOKE ALL ON ")]
    tables = migration_tables()
    assert {"telemetry_events", "locations", "reporting.pipeline_runs", "ops.job_runs", "ops.task_dead_letters"} <= tables
    for table in tables:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;" in sql, table
        assert f"REVOKE ALL ON {table} FROM anon, authenticated;" in revokes, table
        if "." in table:
            schema = table.split(".", 1)[0]
            assert f"REVOKE ALL ON SCHEMA {schema} FROM anon, authenticated;" in revokes, table


def job_runs_sql() -> str:
    return (MIGRATIONS / "006_job_runs.sql").read_text(encoding="utf-8")


def test_job_runs_status_values_are_the_ticket_ones():
    # Los cuatro estados del ticket #DEV-53, exactos y en el orden de la máquina de estados.
    assert "CHECK (status IN ('pending', 'processing', 'completed', 'failed'))" in job_runs_sql()


def test_job_runs_lock_is_the_processing_status():
    # El lock es el estado (decisión N9): un índice único parcial sobre processing, sin tabla ni columna
    # de lock aparte; y el índice de idempotencia por (job_name, target_date) que pide el ticket.
    sql = " ".join(job_runs_sql().split())
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_job_runs_one_processing ON ops.job_runs (job_name) WHERE status = 'processing';" in sql
    assert "CREATE INDEX IF NOT EXISTS idx_job_runs_job_name_target_date ON ops.job_runs (job_name, target_date);" in sql


def task_dead_letters_sql() -> str:
    return (MIGRATIONS / "007_task_dead_letters.sql").read_text(encoding="utf-8")


def test_task_dead_letters_reasons_are_the_decided_ones():
    # Los dos motivos de la decisión T9 y el task_id único que hace idempotente record_dead_letter (T8).
    sql = " ".join(task_dead_letters_sql().split())
    assert "CHECK (reason IN ('max_retries_exceeded', 'non_retryable'))" in sql
    assert "CONSTRAINT uq_task_dead_letters_task_id UNIQUE (task_id)" in sql


def test_task_worker_can_only_read_and_insert_the_dead_letters():
    # Sin UPDATE ni DELETE en la DLQ (T9), y ningún permiso sobre ops.job_runs (es del script nocturno).
    grants = [line for line in task_dead_letters_sql().splitlines() if line.startswith("GRANT ") and "task_worker" in line]
    assert "GRANT SELECT, INSERT ON ops.task_dead_letters TO task_worker;" in grants
    assert "GRANT SELECT ON public.telemetry_events TO task_worker;" in grants
    assert not any("UPDATE" in line or "DELETE" in line or "job_runs" in line for line in grants)


def suppliers_incidents_sql() -> str:
    return " ".join((MIGRATIONS / "009_suppliers_incidents.sql").read_text(encoding="utf-8").split())


def in_list(values) -> str:
    return "IN (" + ", ".join(f"'{value.value}'" for value in values) + ")"


def test_suppliers_and_incidents_checks_use_the_briefing_values():
    # Las listas de la 009 son exactamente los valores de los modelos (y del briefing), en su orden.
    sql = suppliers_incidents_sql()
    for enum in (Country, Currency, SupplierStatus, IncidentCategory, IncidentStatus, IncidentOrigin, Branch):
        assert in_list(enum) in sql.replace("( ", "(").replace(" )", ")"), enum.__name__


def test_supplier_categories_and_entry_link_are_in_the_migration():
    sql = suppliers_incidents_sql()
    # Las categorías se validan en la API (Category); la base exige una lista no vacía.
    assert len(Category) == 8
    assert "jsonb_array_length(categories) > 0" in sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS suppliers_name_unique ON suppliers (lower(name));" in sql
    assert "ALTER TABLE ingredient_entries ADD COLUMN IF NOT EXISTS supplier_id integer;" in sql
    assert "FOREIGN KEY (supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL;" in sql
    # Identidad "BY DEFAULT": la copia desde TinyDB conserva los IDs.
    assert sql.count("GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY") == 3
