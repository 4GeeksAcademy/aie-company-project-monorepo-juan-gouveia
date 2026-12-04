"""Endpoints de compras (PR 6). Solo traducen HTTP y delegan en `purchases.py`.

Si la base no responde (o falta la migración 009, que añade `supplier_id` a las entradas), responden
503 `purchases_unavailable`; el detalle solo va al log. Solo admin o gerente (matriz de permisos D6 del
PR 7b): la guarda se aplica al registrar el router en `app/main.py`, para que este dominio no importe otros
fuera de su `service.py` (prueba `tests/core/test_domain_boundaries.py`).

Permisos por país (PR 10): solo cuentan las entradas de ingredientes de los países visibles de la cuenta, que
`app/main.py` deja en `request.state` (`request_countries`).
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.core.countries import request_countries
from app.core.database import describe_database_error, get_db
from app.core.errors import ApiError
from app.core.logs import console_logger
from app.domains.procurement.purchases import InvalidPeriod, PurchasesSummary, period, purchases

logger = console_logger("api.procurement")

MIGRATION = "services/brasaland-api/migrations/009_suppliers_incidents.sql"

# La URL se nombra por recurso, no por dominio (propuesta, 3.1): /purchases, no /procurement/purchases.
router = APIRouter(prefix="/purchases", tags=["procurement"])


@router.get(
    "",
    response_model=PurchasesSummary,
    responses={
        403: {"description": "Solo administradores y gerentes (`forbidden`)"},
        422: {"description": "Período no válido (`invalid_period` o `invalid_request`)"},
        503: {"description": "La base de datos no respondió (`purchases_unavailable`)"},
    },
)
def get_purchases(
    request: Request,
    start: date | None = Query(None, description="Primer día (UTC), incluido; por defecto, 30 días antes de `end`"),
    end: date | None = Query(None, description="Último día (UTC), incluido; por defecto, hoy"),
    supplier_id: int | None = Query(None, description="Solo este proveedor del directorio"),
    session: Session = Depends(get_db),
) -> PurchasesSummary:
    """Compras consolidadas por proveedor en el período (entradas del inventario), con el gasto por moneda.

    Sin conversión entre COP y USD. Las entradas sin coste se cuentan, pero no suman gasto; las que no
    están unidas al directorio salen con el nombre registrado y `supplier_id` null.

    Solo las entradas de ingredientes de los países que ve la cuenta: un gerente, el suyo y los que le abrió
    un admin.
    """
    try:
        first, last = period(start, end)
    except InvalidPeriod as error:
        raise ApiError(422, "invalid_period", str(error)) from None
    try:
        return purchases(session, first, last, supplier_id, countries=request_countries(request))
    except SQLAlchemyError as error:
        reason, missing = describe_database_error(error, ("suppliers", "ingredient_entries"))
        hint = f" Ejecuta {MIGRATION} en Supabase si falta." if missing else ""
        logger.error(f"No se pudieron calcular las compras consolidadas: {reason}.{hint}")
        raise ApiError(
            503, "purchases_unavailable", "No se pudieron cargar las compras. Vuelve a intentarlo."
        ) from None
