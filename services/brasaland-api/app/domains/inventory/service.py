"""Reglas de negocio del inventario sobre una sesión SQLModel (Supabase en producción).

- **El stock nunca se almacena:** `current_stock = SUMA(entradas) − SUMA(salidas)` por ingrediente,
  calculado por la base de datos en cada lectura. Ninguna función modifica un stock directamente:
  la única forma de cambiarlo es registrar una orden. El alcance es global por ingrediente
  (decisión D7): `location_id` se guarda, pero no parte el stock.
- **Sin stock negativo:** una salida que supere el stock disponible se rechaza con 400
  `insufficient_stock` antes de escribir nada.
- **Local y país:** cada orden comprueba su `location_id` en el catálogo `locations`: un local solo
  registra ingredientes de su país (422 `location_country_mismatch` en el campo `location_id`).
- **Trazabilidad:** cada orden guarda el `user_uuid` del usuario autenticado, que llega del token.
- **Sin N+1:** cada listado es un número fijo de consultas, sin importar cuántas filas haya. El
  stock se suma en SQL con subconsultas agrupadas, y las órdenes se cargan con su ingrediente
  mediante un `join`, entradas y salidas juntas en un `UNION ALL` para paginarlas por fecha. Solo
  se usa lo que exporta `sqlmodel` (`select`, `func`, `col`, `union_all`…).
- **Caché:** cada escritura confirmada limpia la caché de lecturas del inventario (`cache.py`) justo
  después del `commit`; una escritura rechazada no la toca, porque no cambió nada.

Las funciones devuelven schemas de `schemas.py`, nunca objetos ORM.
"""

from sqlmodel import Float, Session, String, cast, col, func, literal, null, or_, select, union_all

from app.core.errors import ApiError
from app.domains.inventory.cache import invalidate_inventory
from app.domains.inventory.models import Ingredient, IngredientEntry, IngredientExit
from app.domains.inventory.schemas import (
    Country,
    IngredientCreate,
    IngredientEntryCreate,
    IngredientEntryRead,
    IngredientExitCreate,
    IngredientExitRead,
    IngredientRead,
    OrderFilters,
    OrdersRead,
    OrderType,
    fold_text,
)
from app.domains.locations.models import Location
from app.domains.locations.service import LocationsUnavailable, get_location, unavailable_response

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


def insufficient_stock(name: str, available: float, requested: float) -> ApiError:
    # Mensaje del briefing (regla 2), traducido al español como el resto de la API (decisión D6).
    return ApiError(
        400,
        "insufficient_stock",
        f"Stock insuficiente para el ingrediente '{name}'. "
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


def _to_ingredient_read(ingredient: Ingredient, current_stock: float) -> IngredientRead:
    return IngredientRead(
        id=ingredient.id,
        name=ingredient.name,
        sku=ingredient.sku,
        unit=ingredient.unit,
        category=ingredient.category,
        country=ingredient.country,
        current_stock=round(float(current_stock), STOCK_DECIMALS),
    )


def list_ingredients(session: Session, country: Country | None = None) -> list[IngredientRead]:
    """Todos los ingredientes con su stock, por ID; `country` filtra por mercado (regla 3)."""
    query = _stock_query().order_by(col(Ingredient.id))
    if country is not None:
        query = query.where(Ingredient.country == country.value)
    return [_to_ingredient_read(ingredient, stock) for ingredient, stock in session.exec(query).all()]


def get_ingredient(session: Session, ingredient_id: int) -> IngredientRead:
    row = session.exec(_stock_query().where(Ingredient.id == ingredient_id)).first()
    if row is None:
        raise ingredient_not_found(ingredient_id)
    return _to_ingredient_read(*row)


def current_stock_of(session: Session, ingredient_id: int) -> float:
    """Stock actual de un ingrediente: suma de entradas menos suma de salidas, en SQL."""
    entered = session.exec(
        select(func.coalesce(func.sum(IngredientEntry.quantity), 0.0)).where(
            IngredientEntry.ingredient_id == ingredient_id
        )
    ).one()
    exited = session.exec(
        select(func.coalesce(func.sum(IngredientExit.quantity), 0.0)).where(IngredientExit.ingredient_id == ingredient_id)
    ).one()
    return round(float(entered) - float(exited), STOCK_DECIMALS)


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
    return _to_ingredient_read(ingredient, 0)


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


def _check_location(session: Session, ingredient: Ingredient, location_id: int) -> None:
    """El local existe en el catálogo y es del país del ingrediente; si no, 422 (503 si falta el catálogo).

    Un local solo trabaja con los ingredientes de su país, que son los que se compran y se pagan en su
    moneda: una orden de Miami no puede registrar un ingrediente de Colombia.
    """
    try:
        location = get_location(session, location_id)
    except LocationsUnavailable as error:
        raise unavailable_response(error) from error
    if location is None:
        raise unknown_location(location_id)
    if location.country != ingredient.country:
        raise location_country_mismatch(location, ingredient)


def create_entry(session: Session, data: IngredientEntryCreate, user_uuid: str) -> IngredientEntryRead:
    """Registra una entrega de proveedor: suma stock. `user_uuid` es el del usuario autenticado."""
    ingredient = _existing_ingredient(session, data.ingredient_id)
    _check_location(session, ingredient, data.location_id)
    entry = IngredientEntry(**data.model_dump(), user_uuid=user_uuid)
    session.add(entry)
    session.commit()
    invalidate_inventory()
    session.refresh(entry)
    return _to_entry_read(entry, ingredient)


def create_exit(session: Session, data: IngredientExitCreate, user_uuid: str) -> IngredientExitRead:
    """Registra un consumo o una merma: resta stock, pero nunca por debajo de 0.

    Comprueba el stock antes de escribir: si no alcanza, lanza 400 y la base no cambia.
    """
    ingredient = _existing_ingredient(session, data.ingredient_id, lock=True)
    try:
        _check_location(session, ingredient, data.location_id)
    except ApiError:
        session.rollback()  # Libera el bloqueo de la fila.
        raise
    available = current_stock_of(session, ingredient.id)
    if round(data.quantity, STOCK_DECIMALS) > available:
        session.rollback()  # Libera el bloqueo de la fila.
        raise insufficient_stock(ingredient.name, available, data.quantity)
    exit_ = IngredientExit(**data.model_dump(mode="json"), user_uuid=user_uuid)
    session.add(exit_)
    session.commit()
    invalidate_inventory()
    session.refresh(exit_)
    return _to_exit_read(exit_, ingredient)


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
            del fields["supplier_name"], fields["unit_cost"]
            outbound.append(IngredientExitRead(**fields))
    return OrdersRead(inbound=inbound, outbound=outbound)


def count_orders(session: Session, filters: OrderFilters | None = None) -> int:
    """Órdenes (entradas más salidas) que cumplen los filtros: una consulta."""
    orders = _orders_union(filters or OrderFilters())
    return session.exec(select(func.count()).select_from(orders)).one()
