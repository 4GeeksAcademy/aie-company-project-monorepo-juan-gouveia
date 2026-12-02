import type { TelemetryEnvironment } from "@/lib/telemetry/config";
import type { PriceVariance } from "@/lib/telemetry/inventory-events";
import { formatMoney, formatRatio } from "@/lib/weekly-report";
import type { Country, PriceAlert, PriceAlertDirection, PriceAlertWindow } from "@/types/inventory";

// Alertas de precio a la vista (PR 4): textos del aviso del formulario de entradas y la consulta de
// la página /inventario/alertas-precio. La regla que decide si hay alerta es `computePriceVariance`
// (lib/telemetry/inventory-events.ts), la misma que emite `ingredient_price_variance_detected`; la
// página lee esos eventos (`listPriceAlerts` en lib/inventory.ts, GET /inventory/price-alerts) y los
// agrupa por producto.

export interface PriceVarianceContext {
  supplierName: string;
  currency: "COP" | "USD";
  unit: string;
}

// "Este coste está un 18,4 % por encima de la media de los últimos 90 días de Carnes del Valle
// ($ 38.000 por kg, 5 entradas)." `saved` cambia el sujeto para el mensaje de éxito.
export function priceVarianceText(variance: PriceVariance, context: PriceVarianceContext, saved = false): string {
  const direction = variance.variancePct > 0 ? "por encima" : "por debajo";
  const subject = saved ? "El coste registrado está" : "Este coste está";
  const average = formatMoney(variance.averageUnitCost, context.currency);
  const samples = variance.sampleSize === 1 ? "1 entrada" : `${variance.sampleSize} entradas`;
  return (
    `${subject} un ${formatRatio(Math.abs(variance.variancePct) / 100)} ${direction} de la media de los últimos 90 días ` +
    `de ${context.supplierName.trim()} (${average} por ${context.unit}, ${samples}).`
  );
}

// Qué hacer con el aviso: antes de guardar, revisar el coste; después, ya no se puede corregir la
// entrada (las órdenes no se editan), pero Lucía lo verá en las alertas de precio.
export function priceVarianceAdvice(variance: PriceVariance, saved = false): string {
  if (saved) {
    return variance.variancePct > 0
      ? "Queda como alerta de precio para Compras."
      : "Queda como alerta de bajada para Compras.";
  }
  return "Revisa que el coste esté bien escrito antes de registrar: una entrada no se puede corregir después.";
}

// --- Página de alertas de precio (/inventario/alertas-precio) -----------------------------------

export const PRICE_ALERTS_READERS_ONLY_MESSAGE = "Solo los administradores y los gerentes pueden ver las alertas de precio.";

export interface PriceAlertFilters {
  days: PriceAlertWindow;
  // "" = los dos países.
  country: Country | "";
  direction: PriceAlertDirection;
}

// Al entrar: 30 días y solo subidas, para que los números cuadren con el KPI del reporte semanal (D3, D4).
export const DEFAULT_PRICE_ALERT_FILTERS: PriceAlertFilters = { days: 30, country: "", direction: "up" };

export const WINDOW_OPTIONS: Record<`${PriceAlertWindow}`, string> = {
  "7": "Últimos 7 días",
  "30": "Últimos 30 días",
  "90": "Últimos 90 días",
};

export const DIRECTION_OPTIONS: Record<PriceAlertDirection, string> = {
  up: "Subidas",
  down: "Bajadas",
  all: "Subidas y bajadas",
};

// Parámetros de GET /inventory/price-alerts. `environment` es el del backoffice, el mismo con que etiqueta sus
// eventos (D6): así las pruebas de desarrollo no se mezclan con los datos reales.
export function priceAlertsQuery(filters: PriceAlertFilters, environment: TelemetryEnvironment): string {
  const params = new URLSearchParams({ environment, days: String(filters.days), direction: filters.direction });
  if (filters.country) params.set("country", filters.country);
  return params.toString();
}

// Las alertas de un producto, para la fila de la página.
export interface ProductPriceAlerts {
  productId: number;
  // Nombre y SKU del ingrediente; si ya no existe, "Ingrediente N" y null.
  name: string;
  sku: string | null;
  country: Country;
  currency: "COP" | "USD";
  unit: string;
  // De la más reciente a la más antigua: la primera es la última alerta.
  alerts: PriceAlert[];
  // La mayor subida y la mayor bajada del periodo, o null si no hubo.
  largestIncrease: PriceAlert | null;
  largestDecrease: PriceAlert | null;
  // Proveedores con alguna alerta, sin repetir (sin distinguir mayúsculas ni espacios sobrantes).
  suppliers: string[];
}

// Proveedor de una alerta tal como se registró en la entrada; si la entrada ya no existe, el id del
// directorio o "Proveedor desconocido".
export function alertSupplierName(alert: PriceAlert): string {
  const name = alert.supplier_name?.trim();
  if (name) return name;
  return alert.supplier_id === null ? "Proveedor desconocido" : `Proveedor ${alert.supplier_id}`;
}

function newest(a: PriceAlert, b: PriceAlert): number {
  return Date.parse(b.timestamp) - Date.parse(a.timestamp);
}

function extreme(alerts: PriceAlert[], sign: 1 | -1): PriceAlert | null {
  return alerts
    .filter((alert) => Math.sign(alert.variance_pct) === sign)
    .reduce<PriceAlert | null>((best, alert) => (best === null || alert.variance_pct * sign > best.variance_pct * sign ? alert : best), null);
}

function uniqueSuppliers(alerts: PriceAlert[]): string[] {
  const byKey = new Map<string, string>();
  for (const alert of alerts) {
    const name = alertSupplierName(alert);
    const key = name.toLocaleLowerCase("es");
    if (!byKey.has(key)) byKey.set(key, name);
  }
  return [...byKey.values()];
}

// Agrupa las alertas por producto (D3). Primero los productos con más alertas; a igualdad, el de la
// alerta más reciente. Lucía pregunta por producto y proveedor, no por local y semana.
export function groupAlertsByProduct(alerts: PriceAlert[]): ProductPriceAlerts[] {
  const byProduct = new Map<number, PriceAlert[]>();
  for (const alert of alerts) {
    byProduct.set(alert.product_id, [...(byProduct.get(alert.product_id) ?? []), alert]);
  }

  const groups = [...byProduct.entries()].map(([productId, productAlerts]): ProductPriceAlerts => {
    const sorted = [...productAlerts].sort(newest);
    const latest = sorted[0];
    return {
      productId,
      name: latest.product_name ?? `Ingrediente ${productId}`,
      sku: latest.product_sku,
      country: latest.country,
      currency: latest.currency,
      unit: latest.unit,
      alerts: sorted,
      largestIncrease: extreme(sorted, 1),
      largestDecrease: extreme(sorted, -1),
      suppliers: uniqueSuppliers(sorted),
    };
  });

  return groups.sort((a, b) => b.alerts.length - a.alerts.length || newest(a.alerts[0], b.alerts[0]));
}

// Variación con su signo: 18.43 → "+18,4 %"; -12 → "−12 %".
export function formatVariance(variancePct: number): string {
  const sign = variancePct > 0 ? "+" : variancePct < 0 ? "−" : "";
  return `${sign}${formatRatio(Math.abs(variancePct) / 100)}`;
}

// "3 alertas" / "1 alerta".
export function alertCountText(count: number): string {
  return count === 1 ? "1 alerta" : `${count} alertas`;
}
