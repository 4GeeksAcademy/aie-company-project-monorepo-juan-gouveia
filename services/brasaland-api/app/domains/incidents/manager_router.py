"""Endpoints del gestor de incidencias centralizado. Solo traducen HTTP; los datos los guarda
incident_repository.py y el ciclo de vida está en models.py (TRANSITIONS).

- Los errores de validación responden 400 con el campo problemático (`BadRequestValidationRoute`).
- Las lecturas no fallan con la base vacía: lista vacía y métricas en 0.
- Los endpoints son síncronos, como las sesiones de SQLModel; FastAPI los ejecuta en su pool de hilos.
- Si la base no responde (o falta la migración 009), responden 503 `incidents_unavailable`.
- Permisos por país (PR 10): un admin ve y registra en todas las sedes; el resto, solo en las sedes de sus
  países visibles (`get_visible_branches`). `central` solo la ven y la registran los admins (D1). Una sede, o
  una incidencia, de otro país responde 403 `country_not_allowed`; `central`, 403 `forbidden`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.countries import country_not_allowed
from app.core.errors import ApiError, BadRequestValidationRoute
from app.domains.incidents.dependencies import get_incident_repository, get_visible_branches
from app.domains.incidents.exceptions import IncidentsUnavailable, InvalidTransitionError, unavailable_response
from app.domains.incidents.incident_repository import IncidentRepository
from app.domains.incidents.models import (
    Branch,
    Incident,
    IncidentCategory,
    IncidentCreate,
    IncidentListItem,
    IncidentOrigin,
    IncidentStatus,
    IncidentSummary,
    StatusUpdate,
)

router = APIRouter(prefix="/incidents", tags=["incident-manager"], route_class=BadRequestValidationRoute)

INVALID_REQUEST = {400: {"description": "Entrada inválida (`invalid_request`, con `details` por campo)"}}
UNAVAILABLE = {503: {"description": "La base de datos no respondió (`incidents_unavailable`)"}}
NOT_FOUND = {404: {"description": "No existe ninguna incidencia con ese ID (`incident_not_found`)"}}
BRANCH_FORBIDDEN = {
    403: {
        "description": "La sede es de un país que la cuenta no ve (`country_not_allowed`) o es `central`, que solo "
        "ven los admins (`forbidden`)"
    }
}
CENTRAL_ONLY_ADMINS = "Solo un administrador puede ver o registrar incidencias de central."
TOTAL_COUNT = {
    "X-Total-Count": {
        "description": "Incidencias que cumplen los filtros, sin contar `limit` ni `offset`",
        "schema": {"type": "integer"},
    }
}
# Tope de `limit`: el backoffice pide páginas de 50.
MAX_PAGE_SIZE = 200


@contextmanager
def database_errors() -> Iterator[None]:
    """Un fallo de la base es un 503; el detalle solo va al log."""
    try:
        yield
    except IncidentsUnavailable as error:
        raise unavailable_response(error) from None


def found(incident: Incident | None, incident_id: int) -> Incident:
    if incident is None:
        raise ApiError(404, "incident_not_found", f"No existe ninguna incidencia con el ID {incident_id}.")
    return incident


def ensure_branch_visible(branch: str, visible: list[str] | None) -> None:
    """403 si la cuenta no ve la sede: `forbidden` para `central` (solo admins, D1), `country_not_allowed` para
    una sede de otro país. `visible` None es un admin: todas."""
    if visible is None or branch in visible:
        return
    if branch == Branch.CENTRAL.value:
        raise ApiError(403, "forbidden", CENTRAL_ONLY_ADMINS)
    raise country_not_allowed()


def visible_incident(repository: IncidentRepository, incident_id: int, visible: list[str] | None) -> Incident:
    """La incidencia: 404 si no existe, 403 si es de una sede que la cuenta no ve."""
    with database_errors():
        incident = found(repository.get(incident_id), incident_id)
    ensure_branch_visible(incident.branch.value, visible)
    return incident


def transition_error(error: InvalidTransitionError) -> ApiError:
    if not error.allowed:
        message = f"La incidencia está en {error.current.value}, un estado final: ya no puede cambiar."
    else:
        options = " o ".join(state.value for state in error.allowed)
        message = f"Desde {error.current.value} solo se puede pasar a {options}."
    return ApiError(400, "invalid_transition", message)


@router.post(
    "",
    response_model=Incident,
    status_code=status.HTTP_201_CREATED,
    responses={**INVALID_REQUEST, **BRANCH_FORBIDDEN, **UNAVAILABLE},
)
def create_incident(
    data: IncidentCreate,
    visible: list[str] | None = Depends(get_visible_branches),
    repository: IncidentRepository = Depends(get_incident_repository),
) -> Incident:
    """Registra una incidencia nueva. Empieza siempre en `open`; `id`, `created_at` y `updated_at` los genera el sistema.
    Solo en una sede que la cuenta ve; `central`, solo un admin (PR 10, D1)."""
    ensure_branch_visible(data.branch.value, visible)
    with database_errors():
        return repository.create(data)


@router.get(
    "",
    response_model=list[IncidentListItem],
    responses={
        200: {"description": "Página de incidencias", "headers": TOTAL_COUNT},
        **INVALID_REQUEST,
        **BRANCH_FORBIDDEN,
        **UNAVAILABLE,
    },
)
def list_incidents(
    response: Response,
    status: IncidentStatus | None = Query(None, description="Filtra por estado"),
    origin: IncidentOrigin | None = Query(None, description="Filtra por origen"),
    branch: Branch | None = Query(None, description="Filtra por sede"),
    category: IncidentCategory | None = Query(None, description="Filtra por categoría"),
    limit: Annotated[
        int | None, Query(ge=1, le=MAX_PAGE_SIZE, description="Máximo de incidencias; sin él, todas")
    ] = None,
    offset: Annotated[int, Query(ge=0, description="Incidencias que se saltan antes de la página")] = 0,
    visible: list[str] | None = Depends(get_visible_branches),
    repository: IncidentRepository = Depends(get_incident_repository),
) -> list[IncidentListItem]:
    """Lista las incidencias, de la más reciente a la más antigua. Los filtros se pueden combinar.

    Cada fila trae lo que muestra el listado; `updated_at` solo está en el detalle (GET /incidents/{id}).
    Sin `limit` devuelve todas; con `limit` y `offset`, solo esa página. La cabecera `X-Total-Count`
    lleva siempre el total que cumple los filtros.

    Solo las de las sedes que ve la cuenta (PR 10); filtrar por una sede que no ve responde 403.
    """
    if branch is not None:
        ensure_branch_visible(branch.value, visible)
    with database_errors():
        page, total = repository.page(
            status=status,
            origin=origin,
            branch=branch,
            category=category,
            limit=limit,
            offset=offset,
            branches=visible,
        )
    response.headers["X-Total-Count"] = str(total)
    return [incident.to_list_item() for incident in page]


# Antes de /{incident_id}, para que "summary" no se interprete como un ID.
@router.get("/summary", response_model=IncidentSummary, responses=UNAVAILABLE)
def incident_summary(
    visible: list[str] | None = Depends(get_visible_branches),
    repository: IncidentRepository = Depends(get_incident_repository),
) -> IncidentSummary:
    """Totales por estado, categoría, origen y sede. Incluye todos los valores, también los que están en 0.

    Solo cuentan las incidencias de las sedes que ve la cuenta, y `by_branch` solo lista esas sedes (PR 10).
    """
    with database_errors():
        return repository.summary(branches=visible)


@router.get(
    "/{incident_id}",
    response_model=Incident,
    responses={**INVALID_REQUEST, **BRANCH_FORBIDDEN, **NOT_FOUND, **UNAVAILABLE},
)
def get_incident(
    incident_id: int,
    visible: list[str] | None = Depends(get_visible_branches),
    repository: IncidentRepository = Depends(get_incident_repository),
) -> Incident:
    """Detalle de una incidencia."""
    return visible_incident(repository, incident_id, visible)


@router.patch(
    "/{incident_id}/status",
    response_model=Incident,
    responses={
        400: {
            "description": "Entrada inválida (`invalid_request`) o transición no permitida por el ciclo de vida "
            "(`invalid_transition`)"
        },
        **BRANCH_FORBIDDEN,
        **NOT_FOUND,
        **UNAVAILABLE,
    },
)
def update_incident_status(
    incident_id: int,
    data: StatusUpdate,
    visible: list[str] | None = Depends(get_visible_branches),
    repository: IncidentRepository = Depends(get_incident_repository),
) -> Incident:
    """Cambia solo el estado. open → in_progress | discarded; in_progress → resolved | discarded; resolved y discarded son finales.
    Solo en las sedes que ve la cuenta; `central`, solo un admin (PR 10, D1)."""
    visible_incident(repository, incident_id, visible)
    try:
        with database_errors():
            incident = repository.update_status(incident_id, data.status)
    except InvalidTransitionError as error:
        raise transition_error(error) from None
    return found(incident, incident_id)
