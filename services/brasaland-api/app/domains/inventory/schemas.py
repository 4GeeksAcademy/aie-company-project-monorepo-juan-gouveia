"""Schemas Pydantic de petición y respuesta del inventario.

Son clases independientes de los modelos ORM de `models.py`, aunque compartan campos: los endpoints
reciben y devuelven siempre estos schemas, nunca un objeto SQLModel.

Los nombres de campos y los valores válidos son exactamente los del briefing. Las entradas no
admiten campos que genera el sistema (`id`, `created_at`, `user_uuid`) ni `current_stock`: si
llegan, la API responde 422. Así un ingrediente nace siempre con stock 0, y el `user_uuid` de una
orden es siempre el del usuario autenticado (decisión D3).
"""

import unicodedata
from datetime import UTC, datetime
from enum import IntEnum, StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationInfo, field_validator

from app.domains.inventory.models import NAME_MAX_LENGTH, SKU_MAX_LENGTH, SUPPLIER_NAME_MAX_LENGTH

# Los locales de Brasaland van del 1 al 14 (regla de negocio 5); no es FK en este hito.
MIN_LOCATION_ID = 1
MAX_LOCATION_ID = 14


class Unit(StrEnum):
    KG = "kg"
    LITRO = "litro"
    UNIDAD = "unidad"


class Category(StrEnum):
    MEAT = "meat"
    PRODUCE = "produce"
    SAUCE = "sauce"
    BEVERAGE = "beverage"
    PACKAGING = "packaging"
    CLEANING = "cleaning"


class Country(StrEnum):
    CO = "CO"
    US = "US"


class ExitReason(StrEnum):
    CONSUMPTION = "consumption"
    WASTE = "waste"


class WasteReason(StrEnum):
    """Motivo de una merma, con los valores del briefing de telemetría (brecha B6)."""

    EXPIRED = "expired"
    KITCHEN_ERROR = "kitchen_error"
    THEFT_SUSPECTED = "theft_suspected"


class OrderType(StrEnum):
    """Tipo de orden en el filtro de GET /inventory/orders: entradas o salidas."""

    INBOUND = "inbound"
    OUTBOUND = "outbound"


class MinSource(StrEnum):
    """De dónde sale el mínimo de stock de un local (PR 5, D3): el de la unidad o uno configurado."""

    UNIT = "unit"
    CONFIGURED = "configured"


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX_LENGTH)]
Sku = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SKU_MAX_LENGTH)]
SupplierName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SUPPLIER_NAME_MAX_LENGTH)
]
# Cantidad estricta: un número mayor que 0. Rechaza textos ("10"), booleanos, NaN e infinito.
Quantity = Annotated[float, Field(gt=0, strict=True, allow_inf_nan=False)]
# Coste unitario estricto, mayor que 0, en la moneda del país del ingrediente (COP o USD).
UnitCost = Annotated[float, Field(gt=0, strict=True, allow_inf_nan=False)]
IngredientId = Annotated[int, Field(ge=1, strict=True)]
LocationId = Annotated[int, Field(ge=MIN_LOCATION_ID, le=MAX_LOCATION_ID, strict=True)]


def as_utc(value: datetime) -> datetime:
    """Devuelve la fecha en UTC (ISO 8601 con +00:00). PostgreSQL la devuelve con zona; si llega sin
    ella (SQLite, en las pruebas), es UTC, porque así se guardó."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


# --- Ingredientes ----------------------------------------------------------------------------


class IngredientCreate(BaseModel):
    """Entrada de POST /inventory/products. No admite `current_stock`: el stock nace en 0."""

    model_config = ConfigDict(extra="forbid")

    name: Name = Field(description='Nombre del ingrediente, p. ej. "Falda de ternera"')
    sku: Sku = Field(description='Código interno único, p. ej. "BRS-BEEF-001"')
    unit: Unit = Field(description='Unidad de medida: "kg", "litro" o "unidad"')
    category: Category = Field(description='"meat", "produce", "sauce", "beverage", "packaging" o "cleaning"')
    country: Country = Field(description='"CO" (Colombia) o "US" (Estados Unidos)')


class IngredientRead(BaseModel):
    """Ingrediente tal como lo devuelve la API, con su stock calculado."""

    id: int
    name: str
    sku: str
    unit: Unit
    category: Category
    country: Country
    current_stock: float = Field(
        description="Calculado, no almacenado: suma de las entradas menos suma de las salidas, de todos los locales"
    )
    stock_by_location: list["LocationStock"] = Field(
        description="Stock en cada local con órdenes de este ingrediente, por `location_id`; con el "
        "parámetro `location_id`, solo ese local (con stock 0 si no tiene órdenes)"
    )


class MinimumUpdate(BaseModel):
    """Entrada de PUT /inventory/products/{id}/minimums/{location_id}: el mínimo de ese local (PR 5, D5)."""

    model_config = ConfigDict(extra="forbid")

    min_quantity: Quantity = Field(description="Mínimo de stock en ese local, en la unidad del ingrediente (> 0)")


class LocationStock(BaseModel):
    """Stock de un ingrediente en un local y su mínimo (PR 5, D1 y D3).

    El stock puede ser negativo en órdenes anteriores al stock por local, cuando la regla del 400
    comparaba con el total (decisión D2): se muestra tal cual.
    """

    location_id: int = Field(description="Local (1–14)")
    stock: float = Field(description="Entradas menos salidas de este ingrediente en este local")
    min_quantity: float = Field(description="Mínimo de stock del ingrediente en este local, en su unidad")
    min_source: MinSource = Field(description='"unit" (el de su unidad) o "configured" (fijado para este local)')


# --- Órdenes ---------------------------------------------------------------------------------


class IngredientEntryCreate(BaseModel):
    """Entrada de POST /inventory/orders/inbound. `user_uuid` sale del token, no del cuerpo."""

    model_config = ConfigDict(extra="forbid")

    ingredient_id: IngredientId
    quantity: Quantity = Field(description="Cantidad recibida, en la unidad del ingrediente")
    supplier_name: SupplierName = Field(description="Proveedor de esta entrega")
    unit_cost: UnitCost = Field(
        description="Coste por unidad del ingrediente, en la moneda de su país (COP o USD)"
    )
    location_id: LocationId = Field(description="Local receptor (1–14)")


class IngredientExitCreate(BaseModel):
    """Entrada de POST /inventory/orders/outbound. `user_uuid` sale del token, no del cuerpo."""

    model_config = ConfigDict(extra="forbid")

    ingredient_id: IngredientId
    quantity: Quantity = Field(description="Cantidad consumida o mermada, en la unidad del ingrediente")
    reason: ExitReason = Field(description='"consumption" (consumo) o "waste" (merma)')
    waste_reason: WasteReason | None = Field(
        default=None,
        # Se valida también cuando falta, para exigirlo en las mermas.
        validate_default=True,
        description='Solo en las mermas, y obligatorio en ellas: "expired", "kitchen_error" o "theft_suspected"',
    )
    location_id: LocationId = Field(description="Local donde ocurrió la salida (1–14)")

    @field_validator("waste_reason")
    @classmethod
    def waste_reason_only_for_waste(cls, value: WasteReason | None, info: ValidationInfo) -> WasteReason | None:
        # `reason` se valida antes (va antes en el modelo); si no es válido, ya tiene su propio error.
        reason = info.data.get("reason")
        if reason == ExitReason.WASTE and value is None:
            raise ValueError("Indica el motivo de la merma.")
        if reason == ExitReason.CONSUMPTION and value is not None:
            raise ValueError("Un consumo no lleva motivo de merma.")
        return value


class OrderReadBase(BaseModel):
    """Campos comunes de una orden en la respuesta: proyección plana del ingrediente.

    El ingrediente no va anidado: la orden lleva su `ingredient_id` y solo los tres datos que muestra
    el backoffice (nombre, SKU y unidad). Ver docs/serialization-audit.md (4.7 y sección 5).
    """

    id: int = Field(description="Identificador de la orden")
    ingredient_id: int = Field(description="ID del ingrediente (referencia a GET /inventory/products/{id})")
    ingredient_name: str = Field(description="Nombre del ingrediente")
    ingredient_sku: str = Field(description="SKU del ingrediente")
    ingredient_unit: Unit = Field(description="Unidad en la que se expresa `quantity`")
    quantity: float = Field(description="Cantidad de la orden, en la unidad del ingrediente")
    location_id: int = Field(description="Local de la orden (1–14)")
    created_at: datetime = Field(description="Momento del registro, en UTC")
    user_uuid: str = Field(description="UUID (TinyDB) del usuario autenticado que registró la orden")

    @field_validator("created_at")
    @classmethod
    def created_at_in_utc(cls, value: datetime) -> datetime:
        return as_utc(value)


class IngredientEntryRead(OrderReadBase):
    """Salida de POST /inventory/orders/inbound y de cada entrada en GET /inventory/orders."""

    supplier_name: str = Field(description="Proveedor de la entrega")
    supplier_id: int | None = Field(
        default=None, description="Proveedor del directorio (resuelto por el nombre); null si no está en él"
    )
    unit_cost: float | None = Field(description="Coste por unidad, en la moneda del país; null en entradas anteriores")


class IngredientExitRead(OrderReadBase):
    """Salida de POST /inventory/orders/outbound y de cada salida en GET /inventory/orders."""

    reason: ExitReason = Field(description='"consumption" (consumo) o "waste" (merma)')
    waste_reason: WasteReason | None = Field(description="Motivo de la merma; null en los consumos y en mermas anteriores")


class IngredientExitCreated(IngredientExitRead):
    """Salida de POST /inventory/orders/outbound: la salida y el stock de su local (PR 5, D6).

    El stock de antes y de después y el mínimo se calculan en la misma transacción que la regla del
    400, así que dicen sin carreras si esta salida hizo cruzar el mínimo del local.
    """

    location_stock_before: float = Field(description="Stock del ingrediente en el local antes de la salida")
    location_stock_after: float = Field(description="Stock del ingrediente en el local después de la salida")
    min_quantity: float = Field(description="Mínimo de stock del ingrediente en el local, en su unidad")
    min_source: MinSource = Field(description='"unit" (el de su unidad) o "configured" (fijado para este local)')


class OrdersRead(BaseModel):
    """Respuesta de GET /inventory/orders: entradas y salidas, de la más reciente a la más antigua.

    Con `limit`, cada lista lleva solo su parte de la página, que se calcula sobre las dos juntas.
    """

    inbound: list[IngredientEntryRead]
    outbound: list[IngredientExitRead]


def fold_text(text: str) -> str:
    """Texto de búsqueda sin tildes ni mayúsculas: "Plátano" → "platano", "Ñame" → "name".

    El historial del backoffice buscaba así en el navegador; la API conserva ese comportamiento.
    """
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


class TelemetryEnvironment(StrEnum):
    """Entorno de los eventos de telemetría (`tags.environment`), como en el envelope."""

    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class PriceAlertWindow(IntEnum):
    """Días hacia atrás que cubre GET /inventory/price-alerts."""

    WEEK = 7
    MONTH = 30
    QUARTER = 90


class PriceAlertDirection(StrEnum):
    """Sentido de la variación: `up` son las subidas, las únicas que cuenta el reporte semanal."""

    UP = "up"
    DOWN = "down"
    ALL = "all"


class PriceAlertRead(BaseModel):
    """Una alerta de precio: un evento `ingredient_price_variance_detected` con los nombres de su
    producto y su proveedor. Los datos del evento son los que tenía la entrada al registrarse."""

    order_id: int = Field(description="ID de la entrada (orden de entrada) que disparó la alerta")
    timestamp: datetime = Field(description="Momento de la entrada, en UTC")
    location_id: int = Field(description="Local que recibió la entrega (1–14)")
    country: Country
    currency: str = Field(description='Moneda de los importes: "COP" o "USD"')
    product_id: int = Field(description="ID del ingrediente")
    product_name: str | None = Field(description="Nombre del ingrediente; null si ya no existe")
    product_sku: str | None = Field(description="SKU del ingrediente; null si ya no existe")
    unit: str = Field(description="Unidad del coste unitario")
    supplier_id: int | None = Field(description="ID del proveedor en el directorio; null si no estaba en él")
    supplier_name: str | None = Field(description="Proveedor tal como se registró en la entrada; null si la entrada ya no existe")
    unit_cost: float = Field(description="Coste unitario de la entrada")
    historical_avg_unit_cost: float = Field(description="Media de los 90 días anteriores, mismo producto y proveedor")
    variance_pct: float = Field(description="Variación frente a esa media, en %: positiva si subió")
    history_sample_size: int = Field(description="Entradas con las que se calculó la media")

    @field_validator("timestamp")
    @classmethod
    def timestamp_in_utc(cls, value: datetime) -> datetime:
        return as_utc(value)


class OrderFilters(BaseModel):
    """Filtros de GET /inventory/orders; sin ninguno, todas las órdenes."""

    model_config = ConfigDict(frozen=True)

    type: OrderType | None = None
    # Texto buscado en el nombre o el SKU del ingrediente, sin distinguir mayúsculas ni tildes.
    q: str | None = None
    ingredient_id: int | None = None
    # País del ingrediente (PR 10): lo fija el router con los países que ve la cuenta; None, todos.
    country: Country | None = None

    def cache_key(self) -> str:
        """Una clave distinta por combinación; `q` sin mayúsculas ni tildes, porque la búsqueda no las distingue.
        Lleva el país: una cuenta de un país nunca recibe de la caché las órdenes del otro."""
        q = fold_text(self.q) if self.q else ""
        return f"country={self.country or ''}&type={self.type or ''}&ingredient_id={self.ingredient_id or ''}&q={q}"


class SupplierSpend(BaseModel):
    """Entradas de un período agrupadas por proveedor y país del ingrediente (PR 6).

    Es lo que `inventory.service.spend_by_supplier` entrega a `procurement` para las compras
    consolidadas; no sale tal cual de la API.
    """

    supplier_id: int | None = Field(description="Proveedor del directorio; null si la entrada no está unida a él")
    supplier_name: str = Field(description="Nombre registrado en las entradas, sin espacios extremos")
    country: Country = Field(description="País del ingrediente: fija la moneda del gasto")
    entries: int = Field(description="Entradas del período")
    entries_with_cost: int = Field(description="De ellas, las que tienen coste por unidad")
    spend: float = Field(description="Suma de cantidad × coste por unidad, en la moneda del país")
    last_entry_at: datetime = Field(description="Última entrada del período (UTC)")

    @field_validator("last_entry_at")
    @classmethod
    def last_entry_in_utc(cls, value: datetime) -> datetime:
        return as_utc(value)
