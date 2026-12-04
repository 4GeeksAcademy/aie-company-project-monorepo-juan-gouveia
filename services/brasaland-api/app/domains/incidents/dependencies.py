"""Piezas que los endpoints del dominio reciben por inyección de dependencias."""

from fastapi import Depends
from sqlmodel import Session

from app.core.countries import CountryCode
from app.core.database import get_db, get_engine
from app.domains.auth.dependencies import get_current_user, get_visible_countries
from app.domains.incidents.incident_repository import IncidentRepository
from app.domains.incidents.repository import LastAnalysisRepository
from app.domains.locations import service as locations_service
from app.domains.users.models import Role, User

# Analizador del CSV: una sola instancia por proceso; el "último análisis" es compartido por todas las peticiones.
_repository = LastAnalysisRepository()


def get_repository() -> LastAnalysisRepository:
    return _repository


def get_incident_repository(engine=Depends(get_engine)) -> IncidentRepository:
    """Repositorio del gestor sobre el motor SQLModel de la API (Supabase); las pruebas sustituyen `get_engine`.

    `engine` va sin anotación por lo mismo que en `get_db`: el tipo solo se importa para el análisis
    estático. El repositorio no guarda estado: cada operación abre y cierra su sesión.
    """
    return IncidentRepository(engine)


def get_visible_branches(
    user: User = Depends(get_current_user),
    countries: list[CountryCode] = Depends(get_visible_countries),
    session: Session = Depends(get_db),
) -> list[str] | None:
    """Las sedes que ve la cuenta en el gestor (PR 10): None (todas, también `central`) para un admin; para el
    resto, las de sus países visibles, sin `central`. 503 `locations_unavailable` si no se puede leer el
    catálogo de locales, que dice el país de cada sede."""
    if user.role == Role.ADMIN:
        return None
    try:
        branches = locations_service.branch_countries(session)
    except locations_service.LocationsUnavailable as error:
        raise locations_service.unavailable_response(error) from error
    return sorted(code for code, country in branches.items() if country in countries)
