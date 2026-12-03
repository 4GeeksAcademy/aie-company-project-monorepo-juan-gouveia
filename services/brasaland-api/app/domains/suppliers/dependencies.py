"""Piezas que los endpoints del dominio reciben por inyección de dependencias."""

from fastapi import Depends

from app.core.database import get_engine
from app.domains.auth.dependencies import get_current_user
from app.domains.suppliers.repository import SupplierRepository
from app.domains.users.models import User


def get_repository(engine=Depends(get_engine)) -> SupplierRepository:
    """Repositorio sobre el motor SQLModel de la API (Supabase); las pruebas sustituyen `get_engine`.

    `engine` va sin anotación por lo mismo que en `get_db`: el tipo solo se importa para el análisis
    estático. El repositorio no guarda estado: cada operación abre y cierra su sesión.
    """
    return SupplierRepository(engine)


def get_recorder_id(user: User = Depends(get_current_user)) -> str:
    """ID (TinyDB) del usuario de la petición, para el historial de tarifas (`recorded_by`)."""
    return user.id
