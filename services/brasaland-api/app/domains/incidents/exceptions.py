"""Errores del dominio de incidentes.

Los errores del archivo CSV están en el paquete compartido (`brasaland_shared.incidents.exceptions`),
porque también los usan los scripts; aquí se reexportan para el router del analizador.
El router los traduce a respuestas HTTP con mensajes en español.
"""

from app.core.database import describe_database_error
from app.core.errors import ApiError
from app.core.logs import console_logger
from brasaland_shared.incidents.exceptions import (
    EmptyFileError,
    IncidentFileError,
    InvalidEncodingError,
    MalformedCsvError,
    MissingColumnsError,
    NoRecordsError,
)

__all__ = [
    "EmptyFileError",
    "IncidentFileError",
    "IncidentsUnavailable",
    "InvalidEncodingError",
    "InvalidTransitionError",
    "MalformedCsvError",
    "MissingColumnsError",
    "NoRecordsError",
]

logger = console_logger("api.incidents")


class InvalidTransitionError(ValueError):
    """Cambio de estado que el ciclo de vida del gestor de incidencias no permite."""

    def __init__(self, current, target, allowed):
        self.current = current
        self.target = target
        self.allowed = allowed
        super().__init__(f"Invalid transition: {current} -> {target}")


MIGRATION = "services/brasaland-api/migrations/009_suppliers_incidents.sql"


class IncidentsUnavailable(Exception):
    """La base no respondió (o falta la tabla). El router responde 503 `incidents_unavailable`."""

    def __init__(self, error: Exception):
        self.reason, self.missing_table = describe_database_error(error, ("incidents", "incident_seed_log"))
        super().__init__(self.reason)


def unavailable_response(error: IncidentsUnavailable) -> ApiError:
    """Registra el fallo (pidiendo la migración si falta la tabla) y devuelve el 503 para el cliente."""
    if error.missing_table:
        logger.error(f"No se pudo usar el gestor de incidencias: faltan sus tablas. Ejecuta {MIGRATION} en Supabase.")
    else:
        logger.error(f"No se pudo usar el gestor de incidencias: {error.reason}")
    return ApiError(503, "incidents_unavailable", "No se pudieron cargar las incidencias. Vuelve a intentarlo.")
