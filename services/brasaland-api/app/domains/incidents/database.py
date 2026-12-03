"""Base de datos del gestor de incidencias: tablas SQLModel en Supabase (PR 6).

Hasta el PR 6, las incidencias vivían en `storage/brasaland-db.json` (TinyDB). Ahora:

- `incidents`: las incidencias, con los campos y valores exactos del briefing.
- `incident_seed_log`: qué filas del CSV histórico ya se cargaron (`incident_id` del CSV → `id`). El
  briefing pide no guardar `incident_id` en la incidencia, pero el seed lo necesita para no duplicar:
  `title + created_at` no sirve, porque varias filas del CSV lo comparten.

**Registro propio**, como `locations` y `stock_thresholds`: el `create_all` de `init_db` no conoce
estos modelos. En Supabase las tablas las crea solo `migrations/009_suppliers_incidents.sql`, con RLS y
las listas de valores del briefing. Las pruebas las crean en SQLite con `INCIDENTS_METADATA`.

El analizador del CSV (`service.py`) no usa base de datos: su último análisis sigue en memoria.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import registry
from sqlmodel import Field, SQLModel

from app.domains.incidents.models import MAX_DESCRIPTION_LENGTH, MAX_TITLE_LENGTH

INCIDENTS_TABLE = "incidents"
SEED_LOG_TABLE = "incident_seed_log"


def utc_now() -> datetime:
    return datetime.now(UTC)


class IncidentsBase(SQLModel, registry=registry()):
    """Base con un registro (y un `metadata`) propio, fuera del `create_all` de `init_db`."""


INCIDENTS_METADATA = IncidentsBase.metadata


class IncidentRow(IncidentsBase, table=True):
    """Una incidencia. Los valores permitidos de cada campo están en la migración 009."""

    __tablename__ = INCIDENTS_TABLE

    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(max_length=MAX_TITLE_LENGTH)
    description: str = Field(max_length=MAX_DESCRIPTION_LENGTH)
    category: str
    status: str
    origin: str
    branch: str
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)


class IncidentSeedLogRow(IncidentsBase, table=True):
    """Una fila del CSV histórico ya cargada."""

    __tablename__ = SEED_LOG_TABLE

    source_id: str = Field(primary_key=True)
    incident_id: int = Field(foreign_key=f"{INCIDENTS_TABLE}.id", ondelete="CASCADE")
