import { apiJson, apiJsonWithRequestId, jsonBody } from "@/lib/api-client";
import { track } from "@/lib/telemetry";
import {
  supplierCreatedProperties,
  supplierRateUpdatedProperties,
  supplierStatusChangedProperties,
} from "@/lib/telemetry/business-events";
import { withRequestId } from "@/lib/telemetry/request-context";
import type {
  PurchasesSummary,
  RateChange,
  Supplier,
  SupplierFilters,
  SupplierInput,
  SupplierStatus,
} from "@/types/supplier";

// Rutas del intermediario, que las reenvía a /api/v1/suppliers.
//
// Telemetría (plan, §5.6): las escrituras emiten su evento al recibir la respuesta de la API, con el
// `requestId` de esa llamada. Para la tarifa y el estado, quien llama pasa el proveedor tal como
// estaba (`previous`): la respuesta solo trae el valor nuevo.
const SUPPLIERS_PATH = "/suppliers";
// Compras consolidadas (PR 6): dominio `procurement` de la API, que lee el inventario y el directorio.
const PURCHASES_PATH = "/purchases";

function emit(requestId: string, eventType: string, properties: Record<string, unknown> | null) {
  try {
    if (properties) withRequestId(requestId, () => track(eventType, properties));
  } catch {
    // La telemetría no interfiere con el directorio.
  }
}

export function listSuppliers(filters: SupplierFilters): Promise<Supplier[]> {
  const params = new URLSearchParams();
  if (filters.country) params.set("country", filters.country);
  if (filters.category) params.set("category", filters.category);
  const query = params.toString();
  return apiJson(`${SUPPLIERS_PATH}${query ? `?${query}` : ""}`, {
    fallback: "no se pudieron cargar los proveedores",
  });
}

// Telemetría: `supplier_created`.
export async function createSupplier(input: SupplierInput): Promise<Supplier> {
  const { data, requestId } = await apiJsonWithRequestId<Supplier>(SUPPLIERS_PATH, {
    fallback: "no se pudo registrar el proveedor",
    ...jsonBody("POST", input),
  });
  emit(requestId, "supplier_created", supplierCreatedProperties(data));
  return data;
}

// Telemetría: `supplier_rate_updated`, con la tarifa anterior de `previous`.
export async function updateRate(id: number, ratePerUnit: number, previous?: Supplier): Promise<Supplier> {
  const { data, requestId } = await apiJsonWithRequestId<Supplier>(`${SUPPLIERS_PATH}/${id}/rate`, {
    fallback: "no se pudo actualizar la tarifa",
    ...jsonBody("PATCH", { rate_per_unit: ratePerUnit }),
  });
  if (previous) emit(requestId, "supplier_rate_updated", supplierRateUpdatedProperties(previous, data));
  return data;
}

// Telemetría: `supplier_status_changed`, con el estado anterior de `previous`.
export async function updateStatus(id: number, status: SupplierStatus, previous?: Supplier): Promise<Supplier> {
  const { data, requestId } = await apiJsonWithRequestId<Supplier>(`${SUPPLIERS_PATH}/${id}/status`, {
    fallback: "no se pudo cambiar el estado",
    ...jsonBody("PATCH", { status }),
  });
  if (previous) emit(requestId, "supplier_status_changed", supplierStatusChangedProperties(previous, data));
  return data;
}

// Historial de tarifas de un proveedor, de la más reciente a la más antigua (PR 6).
export function getRateHistory(id: number): Promise<RateChange[]> {
  return apiJson(`${SUPPLIERS_PATH}/${id}/rate-history`, { fallback: "no se pudo cargar el historial de tarifas" });
}

// Compras consolidadas por proveedor de los últimos `days` días (PR 6). Con `supplierId`, solo las suyas.
export function getPurchases(days: number, supplierId?: number): Promise<PurchasesSummary> {
  const end = new Date();
  const start = new Date(end.getTime() - (days - 1) * 24 * 60 * 60 * 1000);
  const params = new URLSearchParams({ start: utcDay(start), end: utcDay(end) });
  if (supplierId !== undefined) params.set("supplier_id", String(supplierId));
  return apiJson(`${PURCHASES_PATH}?${params}`, { fallback: "no se pudieron cargar las compras" });
}

// "2026-12-03": el día en UTC, que es como la API cuenta el período.
function utcDay(date: Date): string {
  return date.toISOString().slice(0, 10);
}
