"""Reglas de negocio del inventario sobre una sesión SQLModel (Supabase en producción).

- **El stock nunca se almacena:** `current_stock = SUMA(entradas) − SUMA(salidas)` por ingrediente,
  calculado por la base de datos en cada lectura. Ninguna función modifica un stock directamente:
  la única forma de cambiarlo es registrar una orden.
- **Stock por local (PR 5, D1):** `current_stock` sigue siendo el total del ingrediente (la fórmula
  de la regla 1 del briefing), y `stock_by_location` lo reparte por `location_id` con el mínimo de
  cada local (`thresholds.py`). Lo operativo es por local: una cocina no puede consumir lo que está en
  otro local. Revierte la decisión D7 del Hito 5 en la regla 2.
- **Sin stock negativo en el local:** una salida que supere el stock de su local se rechaza con 400
  `insufficient_stock` antes de escribir nada. Los negativos anteriores al stock por local, cuando la
  regla comparaba con el total, se dejan y se muestran (decisión D2).
- **Local y país:** cada orden comprueba su `location_id` en el catálogo `locations`: un local solo
  registra ingredientes de su país (422 `location_country_mismatch` en el campo `location_id`).
- **Trazabilidad:** cada orden guarda el `user_uuid` del usuario autenticado, que llega del token.
- **Sin N+1:** cada listado es un número fijo de consultas, sin importar cuántas filas haya. El
  stock se suma en SQL con subconsultas agrupadas (el total, el de cada local y los mínimos, una
  consulta cada uno), y las órdenes se cargan con su ingrediente
  mediante un `join`, entradas y salidas juntas en un `UNION ALL` para paginarlas por fecha. Solo
  se usa lo que exporta `sqlmodel` (`select`, `func`, `col`, `union_all`…).
- **Caché:** cada escritura confirmada limpia la caché de lecturas del inventario (`cache.py`) justo
  después del `commit`; una escritura rechazada no la toca, porque no cambió nada.
- **Proveedores (PR 6):** cada entrada guarda el `supplier_id` que resuelve `suppliers.service` por el
  nombre (`links.py` rellena las anteriores). `spend_by_supplier` agrupa las entradas para `procurement`.
  Es lo único que estos dominios se piden entre sí (reglas 2 y 4 de la propuesta, sección 2.5).

Las funciones devuelven schemas de `schemas.py`, nunca objetos ORM.
"""

from collections.abc import Collection
from datetime import datetime

from sqlmodel import Float, Integer, Session, String, cast, col, func, literal, null, or_, select, union_all

from app.core.countries import ensure_country_visible
from app.core.errors import ApiError
from app.domains.inventory.cache import invalidate_inventory
from app.domains.inventory.models import Ingredient, IngredientEntry, IngredientExit
from app.domains.inventory.schemas import (
    Country,
    IngredientCreate,
    IngredientEntryCreate,
    IngredientEntryRead,
    IngredientExitCreate,
    IngredientExitCreated,
    IngredientExitRead,
    IngredientRead,
    LocationStock,
    OrderFilters,
    OrdersRead,
    OrderType,
    SupplierSpend,
    fold_text,
)
from app.domains.inventory.thresholds import configured_minimums, delete_minimum, minimum_for, save_minimum
from app.domains.locations.models import Location
from app.domains.locations.service import LocationsUnavailable, get_location, unavailable_response
from app.domains.suppliers.service import supplier_id_for

# Decimales con los que se compara y se muestra el stock: evita que la suma de floats
# (p. ej. 0.1 + 0.2) rechace una salida que deja el stock exactamente a 0.
STOCK_DECIMALS = 6


# --- Errores ---------------------------------------------------------------------------------


def ingredient_not_found(ingredient_id: int) -> ApiError:
    return ApiError(404, "ingredient_not_found", f"No existe ningún ingrediente con el ID {ingredient_id}.")


def duplicate_sku(sku: str) -> ApiError:
    return ApiError(409, "duplicate_sku", f"Ya existe un ingrediente con el SKU «{sku}».")


def format_quantity(value: float) -> str:
    """52.0 → "52"; 12.5 → "12.5". Sin notación científica ni ceros sobrantes."""
    return f"{value:.{STOCK_DECIMALS}f}".rstrip("0").rstrip(".")


def unknown_location(location_id: int) -> ApiError:
    message = f"El local {location_id} no está en el catálogo de locales."
    return ApiError(422, "unknown_location", message, details=[{"field": "location_id", "message": message}])


def location_country_mismatch(location: Location, ingredient: Ingredient) -> ApiError:
    message = (
        f"{location.name} es un local de {location.country} y «{ingredient.name}» es un ingrediente de "
        f"{ingredient.country}. Elige un ingrediente de {location.country} u otro local."
    )
    field_message = f"{location.name} solo registra ingredientes de {location.country}."
    return ApiError(
        422, "location_country_mismatch", message, details=[{"field": "location_id", "message": field_message}]
    )


def insufficient_stock(name: str, location: str, available: float, requested: float) -> ApiError:
    # Mensaje del briefing (regla 2), traducido al español como el resto de la API (decisión D6), con
    # el local de la salida: el stock disponible es el de ese local (PR 5, D1).
    return ApiError(
        400,
        "insufficient_stock",
        f"Stock insuficiente para el ingrediente '{name}' en {location}. "
        f"Disponible: {format_quantity(available)}, solicitado: {format_quantity(requested)}.",
    )


# --- Stock -----------------------------------------------------------------------------------


def _stock_query():
    """SELECT Ingredient, current_stock: una sola consulta para cualquier número de ingredientes."""
    entries = (
        select(IngredientEntry.ingredient_id, func.sum(IngredientEntry.quantity).label("total"))
        .group_by(IngredientEntry.ingredient_id)
        .subquery()
    )
    exits = (
        select(IngredientExit.ingredient_id, func.sum(IngredientExit.quantity).label("total"))
        .group_by(IngredientExit.ingredient_id)
        .subquery()
    )
    current_stock = func.coalesce(entries.c.total, 0.0) - func.coalesce(exits.c.total, 0.0)
    return (
        select(Ingredient, current_stock.label("current_stock"))
        .outerjoin(entries, entries.c.ingredient_id == Ingredient.id)
        .outerjoin(exits, exits.c.ingredient_id == Ingredient.id)
    )


def _location_stocks(
    session: Session, *, ingredient_id: int | None = None, location_id: int | None = None
) -> dict[tuple[int, int], float]:
    """Stock de cada ingrediente en cada local con órdenes, por (ingrediente, local). Una consulta:
    entradas en positivo y salidas en negativo, juntas en un `UNION ALL` y sumadas por par."""
    entries = select(
        col(IngredientEntry.ingredient_id).label("ingredient_id"),
        col(IngredientEntry.location_id).label("location_id"),
        col(IngredientEntry.quantity).label("quantity"),
    )
    exits = select(
        col(IngredientExit.ingredient_id).label("ingredient_id"),
        col(IngredientExit.location_id).label("location_id"),
        (-col(IngredientExit.quantity)).label("quantity"),
    )
    if ingredient_id is not None:
        entries = entries.where(col(IngredientEntry.ingredient_id) == ingredient_id)
        exits = exits.where(col(IngredientExit.ingredient_id) == ingredient_id)
    if location_id is not None:
        entries = entries.where(col(IngredientEntry.location_id) == location_id)
        exits = exits.where(col(IngredientExit.location_id) == location_id)
    moves = union_all(entries, exits).subquery()
    query = select(moves.c.ingredient_id, moves.c.location_id, func.sum(moves.c.quantity)).group_by(
        moves.c.ingredient_id, moves.c.location_id
    )
    return {
        (ingredient, location): round(float(stock), STOCK_DECIMALS)
        for ingredient, location, stock in session.exec(query).all()
    }


def _location_stock(ingredient: Ingredient, location_id: int, stock: float, configured: float | None) -> LocationStock:
    min_quantity, min_source = minimum_for(ingredient.unit, configured)
    return LocationStock(location_id=location_id, stock=stock, min_quantity=min_quantity, min_source=min_source)


def _to_ingredient_read(
    ingredient: Ingredient,
    current_stock: float,
    stocks: dict[tuple[int, int], float],
    minimums: dict[tuple[int, int], float],
    location_id: int | None,
) -> IngredientRead:
    """El ingrediente con su total y su stock por local. Con `location_id`, solo ese local, aunque
    no tenga órdenes (stock 0); sin él, los locales con órdenes, por `location_id`."""
    if location_id is not None:
        location_ids = [location_id]
    else:
        location_ids = sorted(location for ingredient_id, location in stocks if ingredient_id == ingredient.id)
    return IngredientRead(
        id=ingredient.id,
        name=ingredient.name,
        sku=ingredient.sku,
        unit=ingredient.unit,
        category=ingredient.category,
        country=ingredient.country,
        current_stock=round(float(current_stock), STOCK_DECIMALS),
        stock_by_location=[
            _location_stock(
                ingredient,
                location,
                stocks.get((ingredient.id, location), 0.0),
                minimums.get((ingredient.id, location)),
            )
            for location in location_ids
        ],
    )


def list_ingredients(
    session: Session, country: Country | None = None, location_id: int | None = None
) -> list[IngredientRead]:
    """Todos los ingredientes con su stock, por ID; `country` filtra por mercado (regla 3).

    Con `location_id`, solo los ingredientes del país de ese local, cada uno con su stock y su
    mínimo allí. Tres consultas (cuatro con local), haya los ingredientes y las órdenes que haya.
    """
    query = _stock_query().order_by(col(Ingredient.id))
    if country is not None:
        query = query.where(Ingredient.country == country.value)
    if location_id is not None:
        query = query.where(Ingredient.country == _catalog_location(session, location_id).country)
    rows = session.exec(query).all()
    stocks = _location_stocks(session, location_id=location_id)
    minimums = configured_minimums(session, location_id=location_id)
    return [_to_ingredient_read(ingredient, stock, stocks, minimums, location_id) for ingredient, stock in rows]


def get_ingredient(
    session: Session, ingredient_id: int, location_id: int | None = None, countries: Collection[str] | None = None
) -> IngredientRead:
    """Un ingrediente con su stock; con `location_id`, el de ese local (422 si es de otro país).

    Con `countries` (los que ve la cuenta, PR 10), 403 `country_not_allowed` si el ingrediente es de otro, antes
    de mirar el local: no hace falta otra consulta.
    """
    row = session.exec(_stock_query().where(Ingredient.id == ingredient_id)).first()
    if row is None:
        raise ingredient_not_found(ingredient_id)
    ingredient, stock = row
    if countries is not None:
        ensure_country_visible(ingredient.country, countries)
    if location_id is not None:
        _check_location(session, ingredient, location_id)
    stocks = _location_stocks(session, ingredient_id=ingredient_id, location_id=location_id)
    minimums = configured_minimums(session, ingredient_id=ingredient_id, location_id=location_id)
    return _to_ingredient_read(ingredient, stock, stocks, minimums, location_id)


def location_country(session: Session, location_id: int) -> str:
    """El país del local; 422 `unknown_location` si no está en el catálogo, 503 si no se puede leer."""
    return _catalog_location(session, location_id).country


def stock_at(session: Session, ingredient_id: int, location_id: int) -> float:
    """Stock de un ingrediente en un local: sus entradas menos sus salidas allí, en SQL."""
    return _location_stocks(session, ingredient_id=ingredient_id, location_id=location_id).get(
        (ingredient_id, location_id), 0.0
    )


# --- Ingredientes ----------------------------------------------------------------------------


def _sku_exists(session: Session, sku: str) -> bool:
    return session.exec(select(Ingredient.id).where(Ingredient.sku == sku)).first() is not None


def create_ingredient(session: Session, data: IngredientCreate) -> IngredientRead:
    """Crea un ingrediente. Siempre nace con stock 0: solo las entradas lo aumentan."""
    if _sku_exists(session, data.sku):
        raise duplicate_sku(data.sku)
    ingredient = Ingredient(**data.model_dump(mode="json"))
    session.add(ingredient)
    try:
        session.commit()
    except Exception:
        # Otra petición pudo crear el mismo SKU entre la comprobación y el commit: el índice único
        # de la base lo impide. Se responde 409 en ese caso; cualquier otro fallo sigue su curso (500).
        session.rollback()
        if _sku_exists(session, data.sku):
            raise duplicate_sku(data.sku) from None
        raise
    invalidate_inventory()
    session.refresh(ingredient)
    # Sin órdenes: total 0 y ningún local en `stock_by_location`.
    return _to_ingredient_read(ingredient, 0, {}, {}, None)


# --- Mínimos por local (PR 5, D3 y D5) ---------------------------------------------------------


def _ingredient_at(session: Session, ingredient_id: int, location_id: int) -> LocationStock:
    """El stock y el mínimo del ingrediente en el local, tal como los devuelve `GET /products/{id}`."""
    return get_ingredient(session, ingredient_id, location_id).stock_by_location[0]


def set_minimum(
    session: Session, ingredient_id: int, location_id: int, min_quantity: float, user_uuid: str
) -> LocationStock:
    """Fija el mínimo de un ingrediente en un local. 404 si el ingrediente no existe; 422 si el local
    no está en el catálogo o es de otro país. Limpia la caché del inventario."""
    ingredient = _existing_ingredient(session, ingredient_id)
    _check_location(session, ingredient, location_id)
    save_minimum(
        session, ingredient_id=ingredient_id, location_id=location_id, min_quantity=min_quantity, user_uuid=user_uuid
    )
    invalidate_inventory()
    return _ingredient_at(session, ingredient_id, location_id)


def reset_minimum(session: Session, ingredient_id: int, location_id: int) -> LocationStock:
    """Quita el mínimo configurado: vuelve a regir el de la unidad. Idempotente."""
    ingredient = _existing_ingredient(session, ingredient_id)
    _check_location(session, ingredient, location_id)
    delete_minimum(session, ingredient_id=ingredient_id, location_id=location_id)
    invalidate_inventory()
    return _ingredient_at(session, ingredient_id, location_id)


# --- Órdenes ---------------------------------------------------------------------------------


def _ingredient_fields(ingredient: Ingredient) -> dict[str, str]:
    """Proyección plana del ingrediente que acompaña a cada orden (sin objeto anidado)."""
    return {"ingredient_name": ingredient.name, "ingredient_sku": ingredient.sku, "ingredient_unit": ingredient.unit}


def _to_entry_read(entry: IngredientEntry, ingredient: Ingredient) -> IngredientEntryRead:
    return IngredientEntryRead(
        id=entry.id,
        ingredient_id=entry.ingredient_id,
        quantity=entry.quantity,
        supplier_name=entry.supplier_name,
        supplier_id=entry.supplier_id,
        unit_cost=entry.unit_cost,
        location_id=entry.location_id,
        created_at=entry.created_at,
        user_uuid=entry.user_uuid,
        **_ingredient_fields(ingredient),
    )


def _to_exit_read(exit_: IngredientExit, ingredient: Ingredient) -> IngredientExitRead:
    return IngredientExitRead(
        id=exit_.id,
        ingredient_id=exit_.ingredient_id,
        quantity=exit_.quantity,
        reason=exit_.reason,
        waste_reason=exit_.waste_reason,
        location_id=exit_.location_id,
        created_at=exit_.created_at,
        user_uuid=exit_.user_uuid,
        **_ingredient_fields(ingredient),
    )


def _existing_ingredient(session: Session, ingredient_id: int, *, lock: bool = False) -> Ingredient:
    query = select(Ingredient).where(Ingredient.id == ingredient_id)
    if lock:
        # SELECT ... FOR UPDATE: dos salidas simultáneas del mismo ingrediente se ejecutan una tras
        # otra, así que ninguna puede usar un stock que la otra ya consumió. SQLite lo ignora.
        query = query.with_for_update()
    ingredient = session.exec(query).first()
    if ingredient is None:
        raise ingredient_not_found(ingredient_id)
    return ingredient


def _catalog_location(session: Session, location_id: int) -> Location:
    """El local del catálogo; 422 `unknown_location` si no está, 503 si falta el catálogo."""
    try:
        location = get_location(session, location_id)
    except LocationsUnavailable as error:
        raise unavailable_response(error) from error
    if location is None:
        raise unknown_location(location_id)
    return location


def _check_location(session: Session, ingredient: Ingredient, location_id: int) -> Location:
    """El local existe en el catálogo y es del país del ingrediente; si no, 422 (503 si falta el catálogo).

    Un local solo trabaja con los ingredientes de su país, que son los que se compran y se pagan en su
    moneda: una orden de Miami no puede registrar un ingrediente de Colombia.
    """
    location = _catalog_location(session, location_id)
    if location.country != ingredient.country:
        raise location_country_mismatch(location, ingredient)
    return location


def create_entry(session: Session, data: IngredientEntryCreate, user_uuid: str) -> IngredientEntryRead:
    """Registra una entrega de proveedor: suma stock. `user_uuid` es el del usuario autenticado."""
    ingredient = _existing_ingredient(session, data.ingredient_id)
    _check_location(session, ingredient, data.location_id)
    # Une la entrada al directorio de proveedores (PR 6): el cliente envía el nombre (campo del briefing)
    # y la API guarda también su ID, para el historial de compras por proveedor.
    entry = IngredientEntry(
        **data.model_dump(), supplier_id=supplier_id_for(session, data.supplier_name), user_uuid=user_uuid
    )
    session.add(entry)
    session.commit()
    invalidate_inventory()
    session.refresh(entry)
    return _to_entry_read(entry, ingredient)


def create_exit(session: Session, data: IngredientExitCreate, user_uuid: str) -> IngredientExitCreated:
    """Registra un consumo o una merma: resta stock del local, pero nunca por debajo de 0.

    Comprueba el stock del local antes de escribir: si no alcanza, lanza 400 y la base no cambia. La
    respuesta lleva el stock del local antes y después y su mínimo, leídos con la fila del ingrediente
    bloqueada: dicen sin carreras si la salida hizo cruzar el mínimo (PR 5, D6).
    """
    ingredient = _existing_ingredient(session, data.ingredient_id, lock=True)
    try:
        location = _check_location(session, ingredient, data.location_id)
        available = stock_at(session, ingredient.id, location.id)
        configured = configured_minimums(session, ingredient_id=ingredient.id, location_id=location.id)
    except ApiError:
        session.rollback()  # Libera el bloqueo de la fila.
        raise
    if round(data.quantity, STOCK_DECIMALS) > available:
        session.rollback()  # Libera el bloqueo de la fila.
        raise insufficient_stock(ingredient.name, location.name, available, data.quantity)
    exit_ = IngredientExit(**data.model_dump(mode="json"), user_uuid=user_uuid)
    session.add(exit_)
    session.commit()
    invalidate_inventory()
    session.refresh(exit_)
    min_quantity, min_source = minimum_for(ingredient.unit, configured.get((ingredient.id, location.id)))
    return IngredientExitCreated(
        **_to_exit_read(exit_, ingredient).model_dump(),
        location_stock_before=available,
        location_stock_after=round(available - exit_.quantity, STOCK_DECIMALS),
        min_quantity=min_quantity,
        min_source=min_source,
    )


def _orders_union(filters: OrderFilters):
    """Entradas y salidas en una sola tabla derivada (`UNION ALL`), con los filtros aplicados.

    Cada fila lleva su `kind` y las columnas de los dos tipos; las que no tiene su tipo van a NULL.
    """
    parts = []
    if filters.type in (None, OrderType.INBOUND):
        parts.append(
            _filtered(
                select(
                    literal(OrderType.INBOUND.value).label("kind"),
                    *_order_columns(IngredientEntry),
                    col(IngredientEntry.supplier_name).label("supplier_name"),
                    col(IngredientEntry.supplier_id).label("supplier_id"),
                    col(IngredientEntry.unit_cost).label("unit_cost"),
                    cast(null(), String).label("reason"),
                    cast(null(), String).label("waste_reason"),
                ).join(Ingredient, IngredientEntry.ingredient_id == Ingredient.id),
                IngredientEntry,
                filters,
            )
        )
    if filters.type in (None, OrderType.OUTBOUND):
        parts.append(
            _filtered(
                select(
                    literal(OrderType.OUTBOUND.value).label("kind"),
                    *_order_columns(IngredientExit),
                    cast(null(), String).label("supplier_name"),
                    cast(null(), Integer).label("supplier_id"),
                    cast(null(), Float).label("unit_cost"),
                    col(IngredientExit.reason).label("reason"),
                    col(IngredientExit.waste_reason).label("waste_reason"),
                ).join(Ingredient, IngredientExit.ingredient_id == Ingredient.id),
                IngredientExit,
                filters,
            )
        )
    return union_all(*parts).subquery("orders")


def _order_columns(model: type[IngredientEntry] | type[IngredientExit]) -> list:
    """Columnas comunes de una orden y de su ingrediente, con los nombres de `OrderReadBase`."""
    return [
        col(model.id).label("id"),
        col(model.ingredient_id).label("ingredient_id"),
        col(Ingredient.name).label("ingredient_name"),
        col(Ingredient.sku).label("ingredient_sku"),
        col(Ingredient.unit).label("ingredient_unit"),
        col(model.quantity).label("quantity"),
        col(model.location_id).label("location_id"),
        col(model.created_at).label("created_at"),
        col(model.user_uuid).label("user_uuid"),
    ]


# Letras con tilde que la búsqueda iguala a su letra base, sin extensiones (`unaccent`) ni
# migraciones, para que funcione igual en Supabase y en el SQLite de las pruebas. Van también las
# mayúsculas: el `lower()` de SQLite solo cambia las letras ASCII ("Ñ" seguiría siendo "Ñ").
_LOWER_ACCENT_FOLDS = {
    "á": "a", "à": "a", "â": "a", "ä": "a",
    "é": "e", "è": "e", "ê": "e", "ë": "e",
    "í": "i", "ì": "i", "î": "i", "ï": "i",
    "ó": "o", "ò": "o", "ô": "o", "ö": "o",
    "ú": "u", "ù": "u", "û": "u", "ü": "u",
    "ñ": "n", "ç": "c",
}  # fmt: skip
ACCENT_FOLDS = {**_LOWER_ACCENT_FOLDS, **{accented.upper(): plain for accented, plain in _LOWER_ACCENT_FOLDS.items()}}


def _folded(column):
    """La columna en minúsculas y sin tildes, como `fold_text` deja el texto buscado."""
    expression = func.lower(column)
    for accented, plain in ACCENT_FOLDS.items():
        expression = func.replace(expression, accented, plain)
    return expression


def _filtered(query, model: type[IngredientEntry] | type[IngredientExit], filters: OrderFilters):
    if filters.country is not None:
        query = query.where(col(Ingredient.country) == filters.country.value)
    if filters.ingredient_id is not None:
        query = query.where(col(model.ingredient_id) == filters.ingredient_id)
    if filters.q:
        # Sin distinguir mayúsculas ni tildes: "platano" encuentra "Plátano maduro".
        # `autoescape`: un % o un _ en el texto se buscan tal cual, no como comodines.
        text = fold_text(filters.q)
        query = query.where(
            or_(
                _folded(col(Ingredient.name)).contains(text, autoescape=True),
                _folded(col(Ingredient.sku)).contains(text, autoescape=True),
            )
        )
    return query


def list_orders(
    session: Session, filters: OrderFilters | None = None, *, limit: int | None = None, offset: int = 0
) -> OrdersRead:
    """Entradas y salidas con los datos de su ingrediente, de la más reciente a la más antigua.

    Una sola consulta, haya las órdenes que haya: la página se calcula sobre entradas y salidas
    juntas (por fecha, y a igual fecha entradas antes que salidas y el `id` mayor antes) y después
    se reparte en las dos listas, que conservan cada una ese orden. Sin `limit`, todas desde `offset`.
    """
    orders = _orders_union(filters or OrderFilters())
    query = select(*orders.c).order_by(orders.c.created_at.desc(), orders.c.kind, orders.c.id.desc()).offset(offset)
    if limit is not None:
        query = query.limit(limit)
    inbound: list[IngredientEntryRead] = []
    outbound: list[IngredientExitRead] = []
    for row in session.exec(query).mappings():
        fields = dict(row)
        if fields.pop("kind") == OrderType.INBOUND.value:
            del fields["reason"], fields["waste_reason"]
            inbound.append(IngredientEntryRead(**fields))
        else:
            del fields["supplier_name"], fields["supplier_id"], fields["unit_cost"]
            outbound.append(IngredientExitRead(**fields))
    return OrdersRead(inbound=inbound, outbound=outbound)


def count_orders(session: Session, filters: OrderFilters | None = None) -> int:
    """Órdenes (entradas más salidas) que cumplen los filtros: una consulta."""
    orders = _orders_union(filters or OrderFilters())
    return session.exec(select(func.count()).select_from(orders)).one()


def spend_by_supplier(
    session: Session,
    since: datetime,
    until: datetime,
    supplier_id: int | None = None,
    countries: Collection[str] | None = None,
) -> list[SupplierSpend]:
    """Entradas de `since` (incluido) a `until` (excluido) agrupadas por proveedor y país del ingrediente.

    Lo pide `procurement` para las compras consolidadas (PR 6): una consulta agrupada. El gasto es la
    suma de `quantity × unit_cost`; las entradas sin coste cuentan, pero no suman. Con `supplier_id`,
    solo las unidas a ese proveedor; con `countries`, solo las de ingredientes de esos países (PR 10).
    """
    name = func.trim(col(IngredientEntry.supplier_name))
    statement = (
        select(
            col(IngredientEntry.supplier_id),
            name,
            col(Ingredient.country),
            func.count(),
            func.count(col(IngredientEntry.unit_cost)),
            func.coalesce(func.sum(col(IngredientEntry.quantity) * col(IngredientEntry.unit_cost)), 0.0),
            func.max(col(IngredientEntry.created_at)),
        )
        .join(Ingredient, col(IngredientEntry.ingredient_id) == col(Ingredient.id))
        .where(col(IngredientEntry.created_at) >= since, col(IngredientEntry.created_at) < until)
        .group_by(col(IngredientEntry.supplier_id), name, col(Ingredient.country))
    )
    if supplier_id is not None:
        statement = statement.where(col(IngredientEntry.supplier_id) == supplier_id)
    if countries is not None:
        statement = statement.where(col(Ingredient.country).in_(list(countries)))
    return [
        SupplierSpend(
            supplier_id=linked_id,
            supplier_name=entry_name,
            country=country,
            entries=entries,
            entries_with_cost=with_cost,
            spend=float(spend),
            last_entry_at=last,
        )
        for linked_id, entry_name, country, entries, with_cost, spend, last in session.exec(statement).all()
    ]
