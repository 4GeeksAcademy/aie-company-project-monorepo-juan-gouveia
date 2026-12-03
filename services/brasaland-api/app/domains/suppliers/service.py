"""Lo que otros dominios pueden pedir al directorio de proveedores (regla 2 de la propuesta, sección 2.5).

Solo lecturas sobre la sesión de quien llama, para que entren en su transacción. Las escrituras del
directorio siguen en `repository.py`.

- `inventory` resuelve el `supplier_id` de cada entrada por su nombre (PR 6, decisión 4).
- `procurement` pone el nombre del directorio a las compras consolidadas.

Los nombres se comparan sin distinguir mayúsculas ni espacios extremos, como el índice único de `suppliers`.
"""

from collections.abc import Iterable

from sqlmodel import Session, col, func, select

from app.domains.suppliers.database import SupplierRow


def supplier_id_for(session: Session, supplier_name: str) -> int | None:
    """El ID del proveedor del directorio con ese nombre, o None si no está."""
    statement = select(SupplierRow.id).where(func.lower(col(SupplierRow.name)) == supplier_name.strip().lower())
    return session.exec(statement).first()


def supplier_ids_by_name(session: Session) -> dict[str, int]:
    """Todo el directorio como {nombre en minúsculas y sin espacios extremos: ID}."""
    return {
        name.strip().lower(): supplier_id
        for supplier_id, name in session.exec(select(SupplierRow.id, SupplierRow.name))
    }


def supplier_names(session: Session, supplier_ids: Iterable[int]) -> dict[int, str]:
    """{ID: nombre} de los proveedores pedidos que existen en el directorio."""
    ids = set(supplier_ids)
    if not ids:
        return {}
    statement = select(SupplierRow.id, SupplierRow.name).where(col(SupplierRow.id).in_(ids))
    return dict(session.exec(statement).all())
