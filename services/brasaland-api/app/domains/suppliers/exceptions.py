"""Errores del dominio de proveedores. El router los traduce a respuestas HTTP."""

from app.core.database import describe_database_error
from app.core.errors import ApiError
from app.core.logs import console_logger

logger = console_logger("api.suppliers")

MIGRATION = "services/brasaland-api/migrations/009_suppliers_incidents.sql"


class DuplicateSupplierError(Exception):
    """Ya existe un proveedor con ese nombre (sin distinguir mayúsculas ni espacios extremos)."""

    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


class SuppliersUnavailable(Exception):
    """La base no respondió (o falta la tabla). El router responde 503 `suppliers_unavailable`."""

    def __init__(self, error: Exception):
        self.reason, self.missing_table = describe_database_error(error, ("suppliers", "supplier_rate_history"))
        super().__init__(self.reason)


def unavailable_response(error: SuppliersUnavailable) -> ApiError:
    """Registra el fallo (pidiendo la migración si falta la tabla) y devuelve el 503 para el cliente."""
    if error.missing_table:
        logger.error(
            f"No se pudo usar el directorio de proveedores: faltan sus tablas. Ejecuta {MIGRATION} en Supabase."
        )
    else:
        logger.error(f"No se pudo usar el directorio de proveedores: {error.reason}")
    return ApiError(
        503, "suppliers_unavailable", "No se pudo cargar el directorio de proveedores. Vuelve a intentarlo."
    )
