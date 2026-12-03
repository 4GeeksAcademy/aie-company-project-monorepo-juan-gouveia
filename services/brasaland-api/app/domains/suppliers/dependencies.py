"""Piezas que los endpoints del dominio reciben por inyección de dependencias."""

from fastapi import Depends

from app.core.database import get_engine
from app.domains.suppliers.repository import SupplierRepository


def get_repository(engine=Depends(get_engine)) -> SupplierRepository:
    """Repositorio sobre el motor SQLModel de la API (Supabase); las pruebas sustituyen `get_engine`.

    `engine` va sin anotación por lo mismo que en `get_db`: el tipo solo se importa para el análisis
    estático. El repositorio no guarda estado: cada operación abre y cierra su sesión.
    """
    return SupplierRepository(engine)
