import type {
  Category,
  Ingredient,
  IngredientEntry,
  IngredientExit,
  IngredientExitCreated,
  IngredientExitInput,
} from "@/types/inventory";
import type { Location } from "@/types/locations";

// Propiedades de las métricas obligatorias del inventario (plan de telemetría, sección 3). Son
// funciones puras: lib/inventory.ts las llama tras la respuesta de la API y emite con track().
//
// Los eventos usan el vocabulario del briefing, no el del modelo (plan, §12.1): `product_id` es el
// `Ingredient.id`, `product_category` es la categoría traducida, y `location_id`, `country` y `currency`
// salen del local de la orden, del catálogo `locations` (brecha B7 cerrada). La API ya exige que el
// ingrediente sea del país del local.

// Briefing: proteína, vegetal, salsa, bebida, empaque y limpieza.
export const PRODUCT_CATEGORY: Record<Category, string> = {
  meat: "proteína",
  produce: "vegetal",
  sauce: "salsa",
  beverage: "bebida",
  packaging: "empaque",
  cleaning: "limpieza",
};

// Variación de precio (plan, §3.2): media de los últimos 90 días del mismo producto y proveedor, con
// al menos 3 entradas, y un umbral del 10 % en cualquiera de los dos sentidos.
export const PRICE_VARIANCE = { thresholdPct: 10, windowDays: 90, minSamples: 3 } as const;

const DAY_MS = 24 * 60 * 60 * 1000;

function round(value: number, decimals: number): number {
  const factor = 10 ** decimals;
  return Math.round(value * factor) / factor;
}

// Campos comunes de un hecho del inventario: dónde (el local), qué producto y en qué moneda (la del local).
export function productFields(ingredient: Ingredient, location: Location) {
  return {
    location_id: location.id,
    country: location.country,
    product_id: ingredient.id,
    product_category: PRODUCT_CATEGORY[ingredient.category],
    unit: ingredient.unit,
    currency: location.currency,
  };
}

// `inbound_order_created`.
export function inboundOrderProperties(
  entry: IngredientEntry,
  ingredient: Ingredient,
  location: Location,
  supplierId: number | undefined
) {
  return {
    order_id: entry.id,
    ...productFields(ingredient, location),
    quantity: entry.quantity,
    supplier_id: supplierId,
    unit_cost: entry.unit_cost ?? undefined,
  };
}

// Coste de una entrada (guardada o por guardar) frente a la media de 90 días del mismo producto y proveedor.
export interface PriceVarianceInput {
  ingredientId: number;
  supplierName: string;
  unitCost: number;
  // Momento de la entrada: la ventana son los 90 días anteriores.
  at: number;
  // La propia entrada, si ya está guardada: no cuenta en su media.
  entryId?: number;
}

export interface PriceVariance {
  averageUnitCost: number;
  // Con signo: positivo si el coste está por encima de la media.
  variancePct: number;
  sampleSize: number;
  // |variancePct| > umbral: es una alerta de precio.
  exceedsThreshold: boolean;
}

// La regla de la variación de precio (plan, §3.2), única para el aviso del formulario, el mensaje de
// éxito y el evento: null si no hay histórico suficiente. `history` son entradas de GET /inventory/orders
// (basta con las del ingrediente): se usan las del mismo producto y proveedor de los 90 días anteriores,
// con coste. El proveedor se compara sin espacios de más, como lo guarda la API.
export function computePriceVariance(history: readonly IngredientEntry[], input: PriceVarianceInput): PriceVariance | null {
  const supplier = input.supplierName.trim();
  if (!supplier || !(input.unitCost > 0)) return null;
  const windowStart = input.at - PRICE_VARIANCE.windowDays * DAY_MS;
  const costs = history
    .filter(
      (other) =>
        other.id !== input.entryId &&
        other.ingredient_id === input.ingredientId &&
        other.supplier_name === supplier &&
        other.unit_cost !== null &&
        Date.parse(other.created_at) >= windowStart &&
        Date.parse(other.created_at) <= input.at
    )
    .map((other) => other.unit_cost as number);
  if (costs.length < PRICE_VARIANCE.minSamples) return null;

  const average = costs.reduce((sum, cost) => sum + cost, 0) / costs.length;
  const variancePct = ((input.unitCost - average) / average) * 100;
  return {
    averageUnitCost: round(average, 2),
    variancePct: round(variancePct, 2),
    sampleSize: costs.length,
    exceedsThreshold: Math.abs(variancePct) > PRICE_VARIANCE.thresholdPct,
  };
}

// La variación de una entrada ya guardada (la misma que lleva su evento).
export function entryPriceVariance(entry: IngredientEntry, history: readonly IngredientEntry[]): PriceVariance | null {
  if (entry.unit_cost === null) return null;
  return computePriceVariance(history, {
    ingredientId: entry.ingredient_id,
    supplierName: entry.supplier_name,
    unitCost: entry.unit_cost,
    at: Date.parse(entry.created_at),
    entryId: entry.id,
  });
}

// `ingredient_price_variance_detected`, o null si no hay histórico suficiente o la variación no
// supera el umbral.
export function priceVarianceProperties(
  entry: IngredientEntry,
  ingredient: Ingredient,
  location: Location,
  supplierId: number | undefined,
  history: readonly IngredientEntry[]
) {
  const variance = entryPriceVariance(entry, history);
  if (!variance?.exceedsThreshold) return null;
  return {
    ...inboundOrderProperties(entry, ingredient, location, supplierId),
    historical_avg_unit_cost: variance.averageUnitCost,
    variance_pct: variance.variancePct,
    threshold_pct: PRICE_VARIANCE.thresholdPct,
    history_window_days: PRICE_VARIANCE.windowDays,
    history_sample_size: variance.sampleSize,
  };
}

// `unit_cost` de una merma (plan, §17): media de los costes de las entradas del mismo producto
// registradas hasta la merma, ponderada por su cantidad, o undefined si ninguna tiene coste. `history`
// son las entradas de GET /inventory/orders. Un producto es de un solo país, así que todas sus
// entradas están en la moneda de la merma.
export function wasteUnitCost(exit: IngredientExit, history: readonly IngredientEntry[]): number | undefined {
  const exitAt = Date.parse(exit.created_at);
  let quantity = 0;
  let cost = 0;
  for (const entry of history) {
    if (entry.ingredient_id !== exit.ingredient_id || entry.unit_cost === null) continue;
    if (Date.parse(entry.created_at) > exitAt) continue;
    quantity += entry.quantity;
    cost += entry.unit_cost * entry.quantity;
  }
  return quantity > 0 ? round(cost / quantity, 2) : undefined;
}

// Una salida emite un único evento según su motivo (plan, §3.2): `outbound_order_created` si es
// consumo y `stock_waste_registered` si es merma, con el motivo en `reason` y su coste unitario.
export function outboundOrderEvent(
  exit: IngredientExit,
  ingredient: Ingredient,
  location: Location,
  stockAfter: number | undefined,
  wasteCost?: number
) {
  const base = {
    order_id: exit.id,
    ...productFields(ingredient, location),
    quantity: exit.quantity,
    stock_after: stockAfter,
  };
  if (exit.reason === "waste") {
    return {
      eventType: "stock_waste_registered",
      properties: { ...base, reason: exit.waste_reason ?? undefined, unit_cost: wasteCost },
    };
  }
  return { eventType: "outbound_order_created", properties: base };
}

// `stock_threshold_triggered` 2.0.0, o null si la salida no hace cruzar el mínimo de su local: antes ≥
// mínimo y después < mínimo (plan, §3.2 y §18). El stock de antes y de después y el mínimo vienen en el
// 201 de la salida, calculados por la API en la misma transacción (PR 5, D6): sin carreras con otras
// salidas y con el mínimo configurado para el local o, si no hay, el de su unidad.
export function thresholdProperties(exit: IngredientExitCreated, ingredient: Ingredient, location: Location) {
  const { location_stock_before: before, location_stock_after: after, min_quantity: minimum } = exit;
  if (!(before >= minimum && after < minimum)) return null;
  return {
    ...productFields(ingredient, location),
    quantity: after,
    threshold_quantity: minimum,
    threshold_source: exit.min_source,
    trigger_order_id: exit.id,
  };
}

// `outbound_order_rejected` (§5.1): la API rechazó una salida por superar el stock (400
// `insufficient_stock`); `available_quantity` es el stock del local de la salida en ese momento.
export function outboundRejectedProperties(
  input: IngredientExitInput,
  ingredient: Ingredient,
  location: Location,
  available: number
) {
  return {
    ...productFields(ingredient, location),
    quantity: input.quantity,
    available_quantity: available,
    outbound_type: input.reason,
  };
}
