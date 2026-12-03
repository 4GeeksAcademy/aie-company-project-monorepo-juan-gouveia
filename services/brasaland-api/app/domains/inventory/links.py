"""Unión de las entradas del inventario con el directorio de proveedores (PR 6, decisión 4).

Las entradas guardan `supplier_name`, el campo del briefing del Hito 5, y desde el PR 6 también
`supplier_id`. El backoffice elige el proveedor de una lista del directorio, así que el nombre coincide;
se resuelve sin distinguir mayúsculas ni espacios extremos, como el índice único de `suppliers`. Si el
nombre no está en el directorio, `supplier_id` queda en NULL y la entrada se registra igual.

`link_entries` rellena las entradas anteriores (lo ejecutan `copy-tinydb`, `seed-inventory` y
`scripts/seed_volume.py`). Vive en `inventory` porque escribe en su tabla (regla 1 de la propuesta,
sección 2.5); los IDs los pide a `suppliers.service` (regla 2). Es idempotente: solo toca las entradas
que no tienen `supplier_id`.
"""

from sqlmodel import Session, col, func, update

from app.domains.inventory.models import IngredientEntry
from app.domains.suppliers.service import supplier_ids_by_name


def link_entries(session: Session) -> int:
    """Pone `supplier_id` a las entradas que no lo tienen y cuyo nombre está en el directorio.

    Una sentencia por proveedor (el directorio tiene unas decenas). No confirma la transacción: lo
    hace quien llama. Devuelve cuántas entradas se unieron.
    """
    linked = 0
    for name, supplier_id in supplier_ids_by_name(session).items():
        result = session.exec(
            update(IngredientEntry)
            .where(col(IngredientEntry.supplier_id).is_(None))
            .where(func.lower(func.trim(col(IngredientEntry.supplier_name))) == name)
            .values(supplier_id=supplier_id)
        )
        linked += result.rowcount or 0
    return linked
