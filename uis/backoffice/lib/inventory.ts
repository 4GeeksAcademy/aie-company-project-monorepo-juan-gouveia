import { ApiError, apiJson, apiJsonWithRequestId, apiJsonWithTotal, jsonBody } from "@/lib/api-client";
import { PRICE_ALERTS_READERS_ONLY_MESSAGE, priceAlertsQuery, type PriceAlertFilters } from "@/lib/inventory-price-alerts";
import { track } from "@/lib/telemetry";
import { TELEMETRY_ENVIRONMENT, type TelemetryEnvironment } from "@/lib/telemetry/config";
import {
  entryPriceVariance,
  inboundOrderProperties,
  outboundOrderEvent,
  type PriceVariance,
  outboundRejectedProperties,
  priceVarianceProperties,
  thresholdProperties,
  wasteUnitCost,
} from "@/lib/telemetry/inventory-events";
import { withRequestId } from "@/lib/telemetry/request-context";
import type {
  Country,
  Ingredient,
  IngredientEntry,
  IngredientEntryInput,
  IngredientExit,
  IngredientExitInput,
  LocationStock,
  OrdersPage,
  OrdersQuery,
  OrdersResponse,
  PriceAlert,
} from "@/types/inventory";
import type { Location } from "@/types/locations";

// Capa de integración con la API de inventario (decisión F1): el único sitio del backoffice que
// llama a /inventory. Ningún componente usa fetch: todo pasa por apiJson (lib/api-client.ts), que
// - añade `Authorization: Bearer <token>` con el token de la sesión (localStorage);
// - convierte cualquier 4xx/5xx en un ApiError con el mensaje de la API en español (o uno legible
//   si la API no lo da), y cierra la sesión ante un 401.
// Las rutas son las del intermediario (/api/inventory/…), que las reenvía a /api/v1/inventory/….
//
// Telemetría (métricas obligatorias del briefing): las órdenes emiten sus eventos aquí, al recibir el
// 201 de la API (la orden ya está guardada), con el `requestId` de esa llamada. Quien registra la orden
// pasa el contexto que la respuesta no trae (el ingrediente, el local y el id del proveedor). Los cálculos están
// en lib/telemetry/inventory-events.ts. La telemetría nunca hace fallar el registro.
const INVENTORY_PATH = "/inventory";

export interface EntryTelemetryContext {
  ingredient: Ingredient;
  // Local de la orden, del catálogo: da `country` y `currency` a los eventos.
  location: Location;
  // Id del proveedor en el directorio (la entrada solo guarda su nombre; brecha B8).
  supplierId: number | undefined;
  // Entradas del ingrediente que el formulario ya cargó para el aviso en vivo. Con ellas, la variación
  // se calcula al momento y es la misma del aviso; sin ellas, se piden a la API después de guardar.
  history?: readonly IngredientEntry[];
}

// Una entrada registrada y su variación de precio: la misma que lleva su evento, o null si no se pudo
// calcular al guardar (sin histórico suficiente o sin las entradas del ingrediente a mano).
export interface CreatedEntry {
  entry: IngredientEntry;
  priceVariance: PriceVariance | null;
}

export interface ExitTelemetryContext {
  ingredient: Ingredient;
  location: Location;
}

function quietly(fn: () => void | Promise<void>): void {
  try {
    void Promise.resolve(fn()).catch(() => {});
  } catch {
    // La telemetría no interfiere con el registro de la orden.
  }
}

// Parámetros de las lecturas de productos: país y local, los que vengan.
function productsQuery(country?: Country, locationId?: number | null): string {
  const params = new URLSearchParams();
  if (country) params.set("country", country);
  if (locationId) params.set("location_id", String(locationId));
  const search = params.toString();
  return search ? `?${search}` : "";
}

// GET /inventory/products: ingredientes con current_stock (total) y su stock por local; `country`
// filtra por mercado y `locationId` deja los del país de ese local, con su stock y su mínimo allí.
export function listIngredients(country?: Country, locationId?: number | null): Promise<Ingredient[]> {
  return apiJson(`${INVENTORY_PATH}/products${productsQuery(country, locationId)}`, {
    fallback: "no se pudieron cargar los ingredientes",
  });
}

// GET /inventory/products/{id}: un ingrediente con su stock actual (404 si no existe); con
// `locationId`, su stock y su mínimo en ese local.
export function getIngredient(id: number, locationId?: number | null): Promise<Ingredient> {
  return apiJson(`${INVENTORY_PATH}/products/${id}${productsQuery(undefined, locationId)}`, {
    fallback: "no se pudo cargar el stock del ingrediente",
  });
}

// PUT /inventory/products/{id}/minimums/{location_id}: fija el mínimo del ingrediente en el local
// (PR 5, D5). Solo el admin o el gerente de ese local; la API responde 403 a los demás.
export function setMinimum(ingredientId: number, locationId: number, minQuantity: number): Promise<LocationStock> {
  return apiJson(`${INVENTORY_PATH}/products/${ingredientId}/minimums/${locationId}`, {
    fallback: "no se pudo guardar el mínimo",
    ...jsonBody("PUT", { min_quantity: minQuantity }),
  });
}

// DELETE de la misma ruta: quita el mínimo fijado y vuelve a regir el de la unidad.
export function resetMinimum(ingredientId: number, locationId: number): Promise<LocationStock> {
  return apiJson(`${INVENTORY_PATH}/products/${ingredientId}/minimums/${locationId}`, {
    fallback: "no se pudo quitar el mínimo",
    method: "DELETE",
  });
}

// POST /inventory/orders/inbound: registra una entrega de proveedor. 201 con la entrada creada y su
// variación de precio frente a la media de 90 días del proveedor (para el mensaje de éxito).
// Telemetría: `inbound_order_created` y, si el coste se desvía del histórico,
// `ingredient_price_variance_detected`, con el histórico del formulario o, si no lo trae, con las
// entradas del ingrediente pedidas después (sin esperar).
export async function createEntry(input: IngredientEntryInput, telemetry?: EntryTelemetryContext): Promise<CreatedEntry> {
  const { data: entry, requestId } = await apiJsonWithRequestId<IngredientEntry>(`${INVENTORY_PATH}/orders/inbound`, {
    fallback: "no se pudo registrar la entrada",
    ...jsonBody("POST", input),
  });
  const priceVariance = telemetry?.history ? entryPriceVariance(entry, telemetry.history) : null;
  if (telemetry) {
    const { ingredient, location, supplierId, history } = telemetry;
    quietly(() =>
      withRequestId(requestId, () => track("inbound_order_created", inboundOrderProperties(entry, ingredient, location, supplierId)))
    );
    quietly(async () => {
      const inbound = history ?? (await listIngredientEntries(ingredient.id));
      const variance = priceVarianceProperties(entry, ingredient, location, supplierId, inbound);
      if (variance) withRequestId(requestId, () => track("ingredient_price_variance_detected", variance));
    });
  }
  return { entry, priceVariance };
}

// POST /inventory/orders/outbound: registra un consumo o una merma. 400 `insufficient_stock` si
// dejaría el stock en negativo (la API no escribe nada).
// Telemetría: `outbound_order_created` (consumo) o `stock_waste_registered` (merma) y, si la salida
// hace cruzar el mínimo, `stock_threshold_triggered`. El stock resultante se pide a la API y, en una
// merma, también las entradas del ingrediente para su `unit_cost`, a la vez. Si la API la rechaza por
// falta de stock, `outbound_order_rejected` con el stock disponible en ese momento.
export async function createExit(input: IngredientExitInput, telemetry?: ExitTelemetryContext): Promise<IngredientExit> {
  let result: { data: IngredientExit; requestId: string };
  try {
    result = await apiJsonWithRequestId<IngredientExit>(`${INVENTORY_PATH}/orders/outbound`, {
      fallback: "no se pudo registrar la salida",
      ...jsonBody("POST", input),
    });
  } catch (err) {
    if (telemetry && err instanceof ApiError && err.code === "insufficient_stock") {
      const { ingredient, location } = telemetry;
      quietly(async () => {
        const available = (await getIngredient(ingredient.id)).current_stock;
        withRequestId(err.requestId, () =>
          track("outbound_order_rejected", outboundRejectedProperties(input, ingredient, location, available))
        );
      });
    }
    throw err;
  }
  const { data: exit, requestId } = result;
  if (telemetry) {
    const { ingredient, location } = telemetry;
    quietly(async () => {
      // Sin el stock resultante se emite la salida igualmente, sin `stock_after` ni umbral; sin el
      // historial, la merma va sin `unit_cost`.
      const [stock, entries] = await Promise.allSettled([
        getIngredient(ingredient.id),
        exit.reason === "waste" ? listIngredientEntries(ingredient.id) : Promise.resolve(null),
      ]);
      const stockAfter = stock.status === "fulfilled" ? stock.value.current_stock : undefined;
      const wasteCost = entries.status === "fulfilled" && entries.value ? wasteUnitCost(exit, entries.value) : undefined;
      withRequestId(requestId, () => {
        const { eventType, properties } = outboundOrderEvent(exit, ingredient, location, stockAfter, wasteCost);
        track(eventType, properties);
        const threshold = stockAfter === undefined ? null : thresholdProperties(exit, ingredient, location, stockAfter);
        if (threshold) track("stock_threshold_triggered", threshold);
      });
    });
  }
  return exit;
}

// Intento de cambiar el stock directamente, desde la acción "Ajustar stock" (brecha B4 del plan de
// telemetría, decisión C3). El stock solo cambia con órdenes, así que la API lo rechaza siempre (405):
// la petición es real para que el rechazo lo decida el sistema y quede medido. Lanza el ApiError.
export function attemptDirectStockEdit(ingredientId: number, currentStock: number): Promise<never> {
  return apiJson<never>(`${INVENTORY_PATH}/products/${ingredientId}`, {
    fallback: "no se pudo ajustar el stock",
    ...jsonBody("PATCH", { current_stock: currentStock }),
  });
}

// Órdenes por página que pide el historial ("Mostrar más" pide las siguientes).
export const ORDERS_PAGE_SIZE = 50;

// GET /inventory/orders: entradas y salidas con los datos de su ingrediente y su user_uuid, con los
// filtros y la página pedidos (los que faltan no se envían; sin `limit`, todas). El total que cumple
// los filtros llega en X-Total-Count; si faltara, se toma lo recibido como el final de la lista.
export async function listOrders(query: OrdersQuery = {}): Promise<OrdersPage> {
  const params = new URLSearchParams();
  if (query.type) params.set("type", query.type);
  const text = query.q?.trim();
  if (text) params.set("q", text);
  if (query.ingredientId !== undefined) params.set("ingredient_id", String(query.ingredientId));
  if (query.limit !== undefined) params.set("limit", String(query.limit));
  if (query.offset) params.set("offset", String(query.offset));
  const search = params.toString();
  const { data, total } = await apiJsonWithTotal<OrdersResponse>(`${INVENTORY_PATH}/orders${search ? `?${search}` : ""}`, {
    fallback: "no se pudieron cargar las órdenes",
  });
  return { orders: data, total: total ?? (query.offset ?? 0) + data.inbound.length + data.outbound.length };
}

// Todas las entradas de un ingrediente (GET /inventory/orders?ingredient_id=X&type=inbound): el
// histórico de costes que usa la telemetría, sin descargar el historial entero.
export async function listIngredientEntries(ingredientId: number): Promise<IngredientEntry[]> {
  return (await listOrders({ ingredientId, type: "inbound" })).orders.inbound;
}

// GET /inventory/price-alerts: las alertas de precio del periodo, de la más reciente a la más antigua
// (PR 4, D3–D6). Un 403 (rol sin permiso, D5) llega con su propio mensaje y no cierra la sesión.
export async function listPriceAlerts(
  filters: PriceAlertFilters,
  environment: TelemetryEnvironment = TELEMETRY_ENVIRONMENT
): Promise<PriceAlert[]> {
  try {
    return await apiJson<PriceAlert[]>(`${INVENTORY_PATH}/price-alerts?${priceAlertsQuery(filters, environment)}`, {
      fallback: "no se pudieron cargar las alertas de precio",
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 403 && error.code !== "inactive_user") {
      throw new ApiError(PRICE_ALERTS_READERS_ONLY_MESSAGE, 403, error.code, [], error.requestId);
    }
    throw error;
  }
}
