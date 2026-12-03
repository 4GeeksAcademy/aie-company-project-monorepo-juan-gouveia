"""Unión de las entradas del inventario con el directorio de proveedores (PR 6, decisión 4).

Las entradas guardan `supplier_name`, el campo del briefing del Hito 5, y desde el PR 6 también
`supplier_id`. El backoffice elige el proveedor de una lista del directorio, así que el nombre coincide;
la API lo resuelve sin distinguir mayúsculas ni espacios extremos, como el índice único de `suppliers`.
Si el nombre no está en el directorio, `supplier_id` queda en NULL y la entrada se registra igual.

`link_entries` rellena las entradas anteriores (lo ejecuta `copy-tinydb`). Es idempotente: solo toca
las que no tienen `supplier_id`.
"""

from sqlmodel import Session, col, func, select, update

from app.domains.inventory.models import IngredientEntry
from app.domains.suppliers.database import SupplierRow


def name_key(name: str):
    """Clave de comparación en la base: `lower(btrim(name))`."""
    return func.lower(func.trim(name))


def supplier_id_for(session: Session, supplier_name: str) -> int | None:
    """El ID del proveedor del directorio con ese nombre, o None si no está."""
    statement = select(SupplierRow.id).where(func.lower(col(SupplierRow.name)) == supplier_name.strip().lower())
    return session.exec(statement).first()


def link_entries(session: Session) -> int:
    """Pone `supplier_id` a las entradas que no lo tienen y cuyo nombre está en el directorio.

    Una sentencia por proveedor (el directorio tiene unas decenas). No confirma la transacción: lo
    hace quien llama. Devuelve cuántas entradas se unieron.
    """
    linked = 0
    for supplier_id, name in session.exec(select(SupplierRow.id, SupplierRow.name)).all():
        result = session.exec(
            update(IngredientEntry)
            .where(col(IngredientEntry.supplier_id).is_(None))
            .where(name_key(col(IngredientEntry.supplier_name)) == name.strip().lower())
            .values(supplier_id=supplier_id)
        )
        linked += result.rowcount or 0
    return linked
