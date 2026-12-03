"""Piezas que los endpoints del dominio reciben por inyección de dependencias."""

from fastapi import Depends

from app.core.database import get_engine
from app.domains.incidents.incident_repository import IncidentRepository
from app.domains.incidents.repository import LastAnalysisRepository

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
