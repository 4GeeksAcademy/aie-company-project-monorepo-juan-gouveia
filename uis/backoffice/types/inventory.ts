// Inventario (Hito 5): tipos con los nombres de entidades y campos del briefing, tal como los
// devuelve la API (/api/v1/inventory). `current_stock` es calculado por la API: nunca se envía.

export type Unit = "kg" | "litro" | "unidad";
export type Category = "meat" | "produce" | "sauce" | "beverage" | "packaging" | "cleaning";
export type Country = "CO" | "US";
export type ExitReason = "consumption" | "waste";
// Motivo de una merma (brecha B6 del plan de telemetría), con los valores del briefing.
export type WasteReason = "expired" | "kitchen_error" | "theft_suspected";

// De dónde sale el mínimo de un local (PR 5, D3): el de la unidad o uno fijado para ese local.
export type MinSource = "unit" | "configured";

// Stock de un ingrediente en un local y su mínimo (`LocationStock` de la API). Puede ser negativo en
// órdenes anteriores al stock por local (decisión D2).
export interface LocationStock {
  location_id: number;
  stock: number;
  min_quantity: number;
  min_source: MinSource;
}

// `Ingredient` con su stock calculado (entradas − salidas). `current_stock` es el total de todos los
// locales (regla 1 del briefing); `stock_by_location`, el de cada local con órdenes o, si se pidió
// con `location_id`, solo el de ese local (PR 5, D1).
export interface Ingredient {
  id: number;
  name: string;
  sku: string;
  unit: Unit;
  category: Category;
  country: Country;
  current_stock: number;
  stock_by_location: LocationStock[];
}

// Cada orden lleva una proyección plana de su ingrediente (id, nombre, SKU y unidad), sin objeto
// anidado (docs/serialization-audit.md, decisión D4).
interface OrderBase {
  id: number;
  ingredient_id: number;
  ingredient_name: string;
  ingredient_sku: string;
  ingredient_unit: Unit;
  quantity: number;
  location_id: number;
  // ISO 8601 en UTC.
  created_at: string;
  // UUID (TinyDB) del usuario que registró la orden; lo pone la API a partir del token.
  user_uuid: string;
}

// Orden de entrada: entrega de un proveedor.
export interface IngredientEntry extends OrderBase {
  supplier_name: string;
  // Proveedor del directorio, resuelto por la API desde el nombre (PR 6); null si no está en él.
  supplier_id?: number | null;
  // Coste por unidad en la moneda del país del ingrediente (COP o USD); null en entradas anteriores
  // a la brecha B5.
  unit_cost: number | null;
}

// Orden de salida: consumo o merma.
export interface IngredientExit extends OrderBase {
  reason: ExitReason;
  // Solo en las mermas; null en los consumos y en mermas anteriores a la brecha B6.
  waste_reason: WasteReason | null;
}

// 201 de POST /inventory/orders/outbound: la salida y el stock de su local antes y después, con su
// mínimo (PR 5, D6). El historial (GET /orders) no trae estos campos.
export interface IngredientExitCreated extends IngredientExit {
  location_stock_before: number;
  location_stock_after: number;
  min_quantity: number;
  min_source: MinSource;
}

// Respuesta de GET /inventory/orders: cada lista de la más reciente a la más antigua. Con `limit`,
// cada lista lleva su parte de la página, que la API calcula sobre las dos juntas.
export interface OrdersResponse {
  inbound: IngredientEntry[];
  outbound: IngredientExit[];
}

// Parámetros de GET /inventory/orders; los que faltan no se envían (sin `limit`, todas las órdenes).
export interface OrdersQuery {
  type?: "inbound" | "outbound";
  // Nombre o SKU del ingrediente, sin distinguir mayúsculas ni tildes.
  q?: string;
  ingredientId?: number;
  limit?: number;
  offset?: number;
}

// Una página del historial y el total que cumple los filtros (X-Total-Count).
export interface OrdersPage {
  orders: OrdersResponse;
  total: number;
}

// Cuerpo de POST /inventory/orders/inbound. La API no admite `user_uuid` ni `created_at`.
export interface IngredientEntryInput {
  ingredient_id: number;
  quantity: number;
  supplier_name: string;
  unit_cost: number;
  location_id: number;
}

// Cuerpo de POST /inventory/orders/outbound. `waste_reason` es obligatorio en las mermas y no se
// envía en los consumos.
export interface IngredientExitInput {
  ingredient_id: number;
  quantity: number;
  reason: ExitReason;
  waste_reason?: WasteReason;
  location_id: number;
}

// --- Alertas de precio (GET /inventory/price-alerts) ---------------------------------------------

// Periodo de la consulta, en días (7, 30 o 90).
export type PriceAlertWindow = 7 | 30 | 90;

// "up": solo subidas (lo que cuenta el reporte semanal); "down": solo bajadas; "all": las dos.
export type PriceAlertDirection = "up" | "down" | "all";

// Una alerta: un evento `ingredient_price_variance_detected` con los nombres de su producto y su
// proveedor. `product_name`/`product_sku` son null si el ingrediente ya no existe; `supplier_name`,
// si la entrada ya no existe.
export interface PriceAlert {
  order_id: number;
  timestamp: string;
  location_id: number;
  country: Country;
  currency: "COP" | "USD";
  product_id: number;
  product_name: string | null;
  product_sku: string | null;
  unit: string;
  supplier_id: number | null;
  supplier_name: string | null;
  unit_cost: number;
  historical_avg_unit_cost: number;
  variance_pct: number;
  history_sample_size: number;
}
