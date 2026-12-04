"""Caché de las dos lecturas caras del inventario (tarea de caching, decisión D1).

- `GET /inventory/products`: cada petición es una ida y vuelta a Supabase (~100 ms) y es la lectura
  más frecuente (lista de ingredientes, formulario de salida y panel de stock).
- `GET /inventory/orders`: sin `limit` devuelve el historial completo; con ~21 000 órdenes tarda
  ~1,3 s (consulta, modelos, validación y 5,8 MB de JSON). Se guarda cada combinación de filtros y
  página por separado, con su total (`X-Total-Count`).

Se guarda el JSON ya serializado, no los modelos: un acierto solo envía bytes.

Las dos respuestas no dependen del usuario (el backoffice marca las órdenes propias en el navegador),
así que la clave no lo lleva. Sí dependen de los países que ve la cuenta (PR 10): el router fija el país
antes de pedir la caché, y la clave lo incluye (`products_key` y `OrderFilters.cache_key`), así que una
cuenta nunca recibe de la caché datos del otro país.

Invalidación: cualquier escritura del inventario cambia el stock o el historial, así que
`service.py` llama a `invalidate_inventory()` justo después de cada `commit`. El TTL cubre lo que
esa invalidación no ve: escrituras de otros procesos (scripts de semilla, panel de Supabase).
"""

from app.core.cache import TTLCache
from app.domains.inventory.schemas import OrderFilters

# Stock: se consulta justo antes de registrar una salida. Si alguien escribe fuera de la API, el
# usuario podría ver hasta 60 s un stock desactualizado; la salida no se rompe por eso, porque la
# API vuelve a calcular el stock en la base, con bloqueo, y responde 400 si no alcanza.
PRODUCTS_TTL_SECONDS = 60
# Historial: es de consulta y no decide nada. Que una orden escrita fuera de la API tarde hasta
# 5 minutos en aparecer no tiene consecuencias, y cada recarga evitada ahorra ~1,3 s.
ORDERS_TTL_SECONDS = 300

# Historial: una entrada por combinación de filtros y página. `q` es texto libre, así que el número
# de claves no está acotado; el tope retira las más antiguas para que la memoria no crezca sin fin.
ORDERS_MAX_ENTRIES = 256

products_cache: TTLCache[bytes] = TTLCache(PRODUCTS_TTL_SECONDS)
# Guarda el JSON de la página y el total para `X-Total-Count`.
orders_cache: TTLCache[tuple[bytes, int]] = TTLCache(ORDERS_TTL_SECONDS, max_entries=ORDERS_MAX_ENTRIES)


def products_key(country: str | None, location_id: int | None = None) -> str:
    """Una entrada por filtro: país (todos, CO o US) y local (todos o uno, PR 5)."""
    return f"products:{country or 'all'}:{location_id or 'all'}"


def orders_key(filters: OrderFilters, limit: int | None, offset: int) -> str:
    """Una entrada por filtros y página."""
    return f"orders:{filters.cache_key()}&limit={limit or ''}&offset={offset}"


def invalidate_inventory() -> None:
    """Limpia las dos cachés: se llama tras cada escritura confirmada del inventario."""
    products_cache.invalidate()
    orders_cache.invalidate()
