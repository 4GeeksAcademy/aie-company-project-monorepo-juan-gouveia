"""Endpoints del inventario, bajo `/inventory` (montado en `/api/v1`, decisión D2).

Solo traducen HTTP: validan los schemas (422 antes de tocar la base) y delegan en `service.py`.
Todas las rutas exigen token (se registran con `get_current_user` en `app/main.py`). Las de
órdenes lo reciben además como parámetro para guardar su `id` como `user_uuid` (decisión D3).

No hay ninguna ruta para modificar o borrar ingredientes ni órdenes: el stock solo cambia
registrando órdenes de entrada o de salida.

Los endpoints son síncronos, como la sesión de SQLModel; FastAPI los ejecuta en su pool de hilos.

`GET /products` y `GET /orders` se sirven desde la caché del inventario (`cache.py`): guardan el JSON
serializado desde los mismos schemas de respuesta que devuelve el servicio y lo envían tal cual, con
la cabecera `X-Cache` (`HIT` o `MISS`). El `response_model` se mantiene para documentar el contrato
en OpenAPI.

`GET /orders` acepta filtros (`type`, `q`, `ingredient_id`) y paginación opcional (`limit`, `offset`):
sin `limit` devuelve todas las órdenes, como pide el briefing. El total filtrado va siempre en la
cabecera `X-Total-Count`.

**Permisos por país (PR 10).** Las lecturas se limitan a los países que ve la cuenta
(`get_visible_countries`): un ingrediente, un local o un país pedidos de otro país responden 403
`country_not_allowed`, y las listas sin país se limitan al de la cuenta. El país va en la clave de las dos
cachés, así que una cuenta nunca recibe de la caché datos del otro país. Las órdenes y los mínimos ya se
limitan al local de la cuenta (PR 5), que es de su país.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from pydantic import TypeAdapter
from sqlmodel import Session

from app.core.countries import CountryCode, ensure_country_visible, scope_country
from app.core.database import get_db
from app.domains.auth.dependencies import get_current_user, get_visible_countries, require_manager_or_admin
from app.domains.inventory import price_alerts, service
from app.domains.inventory.cache import orders_cache, orders_key, products_cache, products_key
from app.domains.inventory.models import NAME_MAX_LENGTH
from app.domains.inventory.permissions import ensure_can_set_minimum, ensure_can_use_location
from app.domains.inventory.schemas import (
    MAX_LOCATION_ID,
    MIN_LOCATION_ID,
    Country,
    IngredientCreate,
    IngredientEntryCreate,
    IngredientEntryRead,
    IngredientExitCreate,
    IngredientExitCreated,
    IngredientRead,
    LocationStock,
    MinimumUpdate,
    OrderFilters,
    OrdersRead,
    OrderType,
    PriceAlertDirection,
    PriceAlertRead,
    PriceAlertWindow,
    TelemetryEnvironment,
)
from app.domains.users.models import User

router = APIRouter(prefix="/inventory", tags=["inventory"])

INVALID = {422: {"description": "Entrada inválida (`invalid_request`, con `details` por campo)"}}
NOT_FOUND = {404: {"description": "No existe ningún ingrediente con ese ID (`ingredient_not_found`)"}}
LOCATION = {
    422: {
        "description": "Entrada inválida (`invalid_request`), o el local no es del país del ingrediente "
        "(`location_country_mismatch`) o no está en el catálogo (`unknown_location`), con `details` en `location_id`"
    },
    503: {"description": "No se pudo leer el catálogo de locales (`locations_unavailable`); no se escribe nada"},
}
THRESHOLDS = {
    503: {"description": "No se pudieron leer los mínimos de stock (`stock_thresholds_unavailable`) o el catálogo de locales (`locations_unavailable`)"}
}
STOCK_LOCATION = {
    422: {
        "description": "Entrada inválida (`invalid_request`), o el local no está en el catálogo (`unknown_location`) "
        "o no es del país del ingrediente (`location_country_mismatch`), con `details` en `location_id`"
    },
    **THRESHOLDS,
}
LocationQuery = Annotated[
    int | None,
    Query(
        ge=MIN_LOCATION_ID,
        le=MAX_LOCATION_ID,
        description="Local (1–14): `stock_by_location` trae solo ese local, con su mínimo",
    ),
]
ACCOUNT_LOCATION = {
    403: {
        "description": "La cuenta no tiene local asignado (`location_not_assigned`) o la orden es de otro local "
        "(`location_not_allowed`); un admin puede usar cualquiera"
    }
}
MINIMUM_FORBIDDEN = {
    403: {
        "description": "Un usuario no cambia mínimos (`forbidden`); un gerente, solo los de su local "
        "(`location_not_assigned` o `location_not_allowed`)"
    }
}
MinimumLocation = Annotated[int, Path(ge=MIN_LOCATION_ID, le=MAX_LOCATION_ID, description="Local (1–14)")]
COUNTRY = {
    403: {
        "description": "El país, el local o el ingrediente es de un país que la cuenta no ve (`country_not_allowed`), "
        "o la cuenta no tiene local y por tanto país (`country_not_assigned`)"
    }
}
CACHED = {"X-Cache": {"description": "`HIT` si la respuesta salió de la caché; `MISS` si se consultó la base"}}
TOTAL_COUNT = {
    "X-Total-Count": {
        "description": "Órdenes (entradas más salidas) que cumplen los filtros, sin contar `limit` ni `offset`",
        "schema": {"type": "integer"},
    }
}
# Tope de `limit`: el historial del backoffice pide páginas de 50.
MAX_PAGE_SIZE = 200

INGREDIENT_LIST = TypeAdapter(list[IngredientRead])


def cached_json(body: bytes, hit: bool) -> Response:
    return Response(content=body, media_type="application/json", headers={"X-Cache": "HIT" if hit else "MISS"})


def scoped_country(requested: Country | None, visible: list[CountryCode]) -> Country | None:
    """El país al que se limita la lectura (ver `scope_country`), como el enum del inventario."""
    country = scope_country(requested.value if requested is not None else None, visible)
    return Country(country) if country is not None else None


def ensure_location_visible(session: Session, location_id: int | None, visible: list[CountryCode]) -> None:
    """403 `country_not_allowed` si el local es de un país que la cuenta no ve (422 `unknown_location` si no
    está en el catálogo)."""
    if location_id is not None:
        ensure_country_visible(service.location_country(session, location_id), visible)


@router.get(
    "/products",
    response_model=list[IngredientRead],
    responses={**COUNTRY, **STOCK_LOCATION, 200: {"description": "Ingredientes con su stock", "headers": CACHED}},
)
def list_products(
    country: Annotated[Country | None, Query(description='Filtra por mercado: "CO" o "US"')] = None,
    location_id: LocationQuery = None,
    visible: list[CountryCode] = Depends(get_visible_countries),
    session: Session = Depends(get_db),
) -> Response:
    """Lista los ingredientes con su `current_stock` calculado (entradas − salidas de todos los locales)
    y su stock en cada local con órdenes (`stock_by_location`), con el mínimo de cada uno.

    Con `location_id`, solo los ingredientes del país de ese local, con su stock allí.

    Sin `country`, solo los de los países que ve la cuenta (PR 10).

    Caché de 60 s por filtro de país y local; cualquier escritura del inventario la limpia.
    """
    country = scoped_country(country, visible)
    ensure_location_visible(session, location_id, visible)
    body, hit = products_cache.get_or_load(
        products_key(country, location_id),
        lambda: INGREDIENT_LIST.dump_json(service.list_ingredients(session, country, location_id)),
    )
    return cached_json(body, hit)


@router.post(
    "/products",
    response_model=IngredientRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        403: {"description": "El ingrediente es de un país que la cuenta no ve (`country_not_allowed`)"},
        409: {"description": "Ya existe un ingrediente con ese SKU (`duplicate_sku`)"},
        **INVALID,
    },
)
def create_product(
    data: IngredientCreate,
    visible: list[CountryCode] = Depends(get_visible_countries),
    session: Session = Depends(get_db),
) -> IngredientRead:
    """Crea un ingrediente. Nace con `current_stock` 0; solo las entradas lo aumentan. Solo de un país que la
    cuenta ve (PR 10)."""
    ensure_country_visible(data.country.value, visible)
    return service.create_ingredient(session, data)


@router.get(
    "/products/{ingredient_id}", response_model=IngredientRead, responses={**COUNTRY, **NOT_FOUND, **STOCK_LOCATION}
)
def get_product(
    ingredient_id: int,
    location_id: LocationQuery = None,
    visible: list[CountryCode] = Depends(get_visible_countries),
    session: Session = Depends(get_db),
) -> IngredientRead:
    """Un ingrediente con su stock actual (total y por local). Con `location_id`, el de ese local.

    Un ingrediente de un país que la cuenta no ve responde 403 `country_not_allowed` (PR 10, D2).
    """
    return service.get_ingredient(session, ingredient_id, location_id, countries=visible)


@router.post(
    "/orders/inbound",
    response_model=IngredientEntryRead,
    status_code=status.HTTP_201_CREATED,
    responses={**ACCOUNT_LOCATION, **NOT_FOUND, **LOCATION},
)
def create_inbound_order(
    data: IngredientEntryCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> IngredientEntryRead:
    """Registra una entrega de proveedor (`IngredientEntry`), que suma stock.

    Un gerente o un usuario solo en el local de su cuenta; un admin, en cualquiera (PR 5, D4).
    """
    ensure_can_use_location(current_user, data.location_id)
    return service.create_entry(session, data, current_user.id)


@router.post(
    "/orders/outbound",
    response_model=IngredientExitCreated,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {
            "description": "La salida dejaría en negativo el stock del ingrediente en su local "
            "(`insufficient_stock`); no se escribe nada"
        },
        **ACCOUNT_LOCATION,
        **NOT_FOUND,
        **LOCATION,
        503: {
            "description": "No se pudo leer el catálogo de locales (`locations_unavailable`) o los mínimos de "
            "stock (`stock_thresholds_unavailable`); no se escribe nada"
        },
    },
)
def create_outbound_order(
    data: IngredientExitCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> IngredientExitCreated:
    """Registra un consumo o una merma (`IngredientExit`), que resta stock de su local.

    La respuesta añade el stock del ingrediente en el local antes y después de la salida y su mínimo:
    el backoffice sabe así si la salida hizo cruzar el mínimo, sin otra llamada.

    Un gerente o un usuario solo en el local de su cuenta; un admin, en cualquiera (PR 5, D4).
    """
    ensure_can_use_location(current_user, data.location_id)
    return service.create_exit(session, data, current_user.id)


@router.put(
    "/products/{ingredient_id}/minimums/{location_id}",
    response_model=LocationStock,
    responses={**MINIMUM_FORBIDDEN, **NOT_FOUND, **STOCK_LOCATION},
)
def set_minimum(
    ingredient_id: int,
    location_id: MinimumLocation,
    data: MinimumUpdate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> LocationStock:
    """Fija el mínimo de stock del ingrediente en el local (PR 5, D5). Devuelve el stock y el mínimo de
    ese local. Un admin, en cualquier local; un gerente, en el suyo."""
    ensure_can_set_minimum(current_user, location_id)
    return service.set_minimum(session, ingredient_id, location_id, data.min_quantity, current_user.id)


@router.delete(
    "/products/{ingredient_id}/minimums/{location_id}",
    response_model=LocationStock,
    responses={**MINIMUM_FORBIDDEN, **NOT_FOUND, **STOCK_LOCATION},
)
def reset_minimum(
    ingredient_id: int,
    location_id: MinimumLocation,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> LocationStock:
    """Quita el mínimo configurado: vuelve a regir el de la unidad (40 kg, 25 litros, 100 unidades).
    Si no había ninguno, no cambia nada. Devuelve el stock y el mínimo de ese local."""
    ensure_can_set_minimum(current_user, location_id)
    return service.reset_minimum(session, ingredient_id, location_id)


@router.get(
    "/price-alerts",
    response_model=list[PriceAlertRead],
    responses={
        403: {
            "description": "Solo administradores y gerentes (`forbidden`); el país pedido no lo ve la cuenta "
            "(`country_not_allowed`)"
        },
        **INVALID,
    },
)
def list_price_alerts(
    environment: Annotated[
        TelemetryEnvironment, Query(description="Entorno de los eventos: el del backoffice que pregunta")
    ],
    days: Annotated[PriceAlertWindow, Query(description="Días hacia atrás: 7, 30 o 90")] = PriceAlertWindow.MONTH,
    country: Annotated[Country | None, Query(description='Solo un mercado: "CO" o "US"')] = None,
    direction: Annotated[
        PriceAlertDirection, Query(description='"up" (subidas, como el reporte semanal), "down" o "all"')
    ] = PriceAlertDirection.UP,
    _reader: User = Depends(require_manager_or_admin),
    visible: list[CountryCode] = Depends(get_visible_countries),
    session: Session = Depends(get_db),
) -> list[PriceAlertRead]:
    """Alertas de precio (`ingredient_price_variance_detected`) de los últimos días, de la más reciente a
    la más antigua, con el nombre del producto y del proveedor.

    Son los mismos eventos que cuenta el KPI de alertas del reporte semanal. Sin caché. Sin `country`, solo
    las de los países que ve la cuenta (PR 10).
    """
    country = scoped_country(country, visible)
    return price_alerts.list_price_alerts(
        session, environment=environment, days=days, country=country, direction=direction
    )


@router.get(
    "/orders",
    response_model=OrdersRead,
    responses={
        200: {"description": "Entradas y salidas", "headers": {**CACHED, **TOTAL_COUNT}},
        403: {"description": "La cuenta no tiene local y por tanto país (`country_not_assigned`)"},
        **INVALID,
    },
)
def list_orders(
    type: Annotated[OrderType | None, Query(description='Solo "inbound" (entradas) o "outbound" (salidas)')] = None,
    q: Annotated[
        str | None,
        Query(max_length=NAME_MAX_LENGTH, description="Texto en el nombre o el SKU del ingrediente, sin distinguir mayúsculas ni tildes"),
    ] = None,
    ingredient_id: Annotated[int | None, Query(ge=1, description="Solo las órdenes de este ingrediente")] = None,
    limit: Annotated[int | None, Query(ge=1, le=MAX_PAGE_SIZE, description="Máximo de órdenes; sin él, todas")] = None,
    offset: Annotated[int, Query(ge=0, description="Órdenes que se saltan antes de la página")] = 0,
    visible: list[CountryCode] = Depends(get_visible_countries),
    session: Session = Depends(get_db),
) -> Response:
    """Lista las entradas y salidas con los datos de su ingrediente y su `user_uuid`, de la más reciente
    a la más antigua. Los filtros se pueden combinar.

    Sin `limit` devuelve todas; con `limit` y `offset`, solo esa página, calculada sobre entradas y
    salidas juntas: cada lista lleva su parte. La cabecera `X-Total-Count` lleva siempre el total de
    órdenes que cumplen los filtros.

    Solo las órdenes de ingredientes de los países que ve la cuenta (PR 10).

    Caché de 5 minutos por combinación de parámetros y país; cualquier escritura del inventario la limpia.
    """
    filters = OrderFilters(
        type=type,
        q=(q or "").strip() or None,
        ingredient_id=ingredient_id,
        country=scoped_country(None, visible),
    )

    def load() -> tuple[bytes, int]:
        orders = service.list_orders(session, filters, limit=limit, offset=offset)
        return orders.model_dump_json().encode(), service.count_orders(session, filters)

    (body, total), hit = orders_cache.get_or_load(orders_key(filters, limit, offset), load)
    response = cached_json(body, hit)
    response.headers["X-Total-Count"] = str(total)
    return response
