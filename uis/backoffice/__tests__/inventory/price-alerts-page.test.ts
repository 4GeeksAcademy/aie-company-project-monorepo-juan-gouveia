// Página de alertas de precio para Compras (lib/inventory-price-alerts.ts y `listPriceAlerts` en
// lib/inventory.ts): la consulta a GET /inventory/price-alerts, su 403, la agrupación por producto y
// el formato de la variación.
// `fetch` está simulado: no hay red.
import { ApiError } from "@/lib/api-client";
import { listPriceAlerts } from "@/lib/inventory";
import {
  alertCountText,
  alertSupplierName,
  DEFAULT_PRICE_ALERT_FILTERS,
  formatVariance,
  groupAlertsByProduct,
  PRICE_ALERTS_READERS_ONLY_MESSAGE,
  priceAlertsQuery,
} from "@/lib/inventory-price-alerts";
import { KPIS } from "@/lib/weekly-report";
import type { PriceAlert } from "@/types/inventory";

const forgetSession = jest.fn();
jest.mock("@/lib/auth/session", () => ({
  getSessionClaims: () => null,
  endServerSession: jest.fn(),
  forgetSession: () => forgetSession(),
}));

const fetchMock = jest.fn();

beforeEach(() => {
  fetchMock.mockReset();
  forgetSession.mockReset();
  global.fetch = fetchMock as unknown as typeof fetch;
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

// Intl usa espacios de no separación entre la cifra y el símbolo: se normalizan para comparar.
const plain = (text: string) => text.replace(/ | /g, " ");

let nextOrder = 100;

function alert(overrides: Partial<PriceAlert> = {}): PriceAlert {
  nextOrder += 1;
  return {
    order_id: nextOrder,
    timestamp: "2026-11-25T15:00:00Z",
    location_id: 1,
    country: "CO",
    currency: "COP",
    product_id: 1,
    product_name: "Falda de ternera",
    product_sku: "BRS-BEEF-001",
    unit: "kg",
    supplier_id: 3,
    supplier_name: "Carnes del Valle",
    unit_cost: 44000,
    historical_avg_unit_cost: 38000,
    variance_pct: 15.79,
    history_sample_size: 4,
    ...overrides,
  };
}

describe("priceAlertsQuery", () => {
  it("al entrar: 30 días, solo subidas, los dos países y el entorno del backoffice", () => {
    expect(priceAlertsQuery(DEFAULT_PRICE_ALERT_FILTERS, "development")).toBe(
      "environment=development&days=30&direction=up"
    );
  });

  it("con país, otro periodo y otro sentido", () => {
    expect(priceAlertsQuery({ days: 90, country: "US", direction: "all" }, "production")).toBe(
      "environment=production&days=90&direction=all&country=US"
    );
  });
});

describe("listPriceAlerts", () => {
  it("pide las alertas al intermediario sin el token (va en la cookie)", async () => {
    const alerts = [alert()];
    fetchMock.mockResolvedValue(jsonResponse(alerts));

    await expect(listPriceAlerts({ days: 7, country: "CO", direction: "down" }, "staging")).resolves.toEqual(alerts);

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/inventory/price-alerts?environment=staging&days=7&direction=down&country=CO");
    expect(new Headers(init.headers).get("Authorization")).toBeNull();
  });

  it("sin entorno explícito usa el de la telemetría del backoffice (development en las pruebas)", async () => {
    fetchMock.mockResolvedValue(jsonResponse([]));

    await listPriceAlerts(DEFAULT_PRICE_ALERT_FILTERS);

    expect(fetchMock.mock.calls[0][0]).toContain("environment=development");
  });

  it("un 403 dice que son para administradores y gerentes, y no cierra la sesión", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ error: { code: "forbidden", message: "No tienes permiso." } }, 403));

    await expect(listPriceAlerts(DEFAULT_PRICE_ALERT_FILTERS)).rejects.toMatchObject({
      message: PRICE_ALERTS_READERS_ONLY_MESSAGE,
      status: 403,
    });
    expect(forgetSession).not.toHaveBeenCalled();
  });

  it("los demás errores llegan con el mensaje de la API", async () => {
    const message = "Los datos enviados no son válidos.";
    fetchMock.mockResolvedValue(jsonResponse({ error: { code: "validation_error", message } }, 422));

    const error = await listPriceAlerts(DEFAULT_PRICE_ALERT_FILTERS).catch((e) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422 });
    expect(error.message).not.toBe(PRICE_ALERTS_READERS_ONLY_MESSAGE);
  });
});

describe("groupAlertsByProduct", () => {
  it("sin alertas, ninguna fila", () => {
    expect(groupAlertsByProduct([])).toEqual([]);
  });

  it("una fila por producto, con sus alertas de la más reciente a la más antigua", () => {
    const older = alert({ timestamp: "2026-11-20T10:00:00Z", variance_pct: 12 });
    const newer = alert({ timestamp: "2026-11-27T10:00:00Z", variance_pct: 20 });
    const limes = alert({ product_id: 9, product_name: "Lima", product_sku: "BRS-LIME-001", country: "US", currency: "USD" });

    const [beef, lime] = groupAlertsByProduct([older, limes, newer]);

    expect(beef).toMatchObject({ productId: 1, name: "Falda de ternera", sku: "BRS-BEEF-001", country: "CO", currency: "COP", unit: "kg" });
    expect(beef.alerts).toEqual([newer, older]);
    expect(lime.alerts).toEqual([limes]);
  });

  it("primero los productos con más alertas; a igualdad, el de la alerta más reciente", () => {
    const alerts = [
      alert({ product_id: 1, timestamp: "2026-11-21T10:00:00Z" }),
      alert({ product_id: 2, timestamp: "2026-11-28T10:00:00Z" }),
      alert({ product_id: 3, timestamp: "2026-11-22T10:00:00Z" }),
      alert({ product_id: 3, timestamp: "2026-11-23T10:00:00Z" }),
    ];

    expect(groupAlertsByProduct(alerts).map((group) => group.productId)).toEqual([3, 2, 1]);
  });

  it("la mayor subida y la mayor bajada del periodo, o null si no hubo", () => {
    const small = alert({ variance_pct: 11 });
    const big = alert({ variance_pct: 32.5 });
    const drop = alert({ variance_pct: -14 });
    const bigDrop = alert({ variance_pct: -40 });

    expect(groupAlertsByProduct([small, drop, big, bigDrop])[0]).toMatchObject({ largestIncrease: big, largestDecrease: bigDrop });
    expect(groupAlertsByProduct([small])[0]).toMatchObject({ largestIncrease: small, largestDecrease: null });
    expect(groupAlertsByProduct([drop])[0]).toMatchObject({ largestIncrease: null, largestDecrease: drop });
  });

  it("los proveedores afectados, sin repetir aunque cambien mayúsculas o espacios", () => {
    const alerts = [
      alert({ timestamp: "2026-11-27T10:00:00Z", supplier_name: "Carnes del Valle" }),
      alert({ timestamp: "2026-11-26T10:00:00Z", supplier_name: " carnes del valle " }),
      alert({ timestamp: "2026-11-25T10:00:00Z", supplier_name: "Frigorífico Sur" }),
    ];

    expect(groupAlertsByProduct(alerts)[0].suppliers).toEqual(["Carnes del Valle", "Frigorífico Sur"]);
  });

  it("un ingrediente que ya no existe sale con su número y sin SKU", () => {
    const [group] = groupAlertsByProduct([alert({ product_id: 42, product_name: null, product_sku: null })]);

    expect(group).toMatchObject({ name: "Ingrediente 42", sku: null });
  });
});

describe("alertSupplierName", () => {
  it("el proveedor tal como se registró en la entrada", () => {
    expect(alertSupplierName(alert({ supplier_name: "  Sunshine Produce " }))).toBe("Sunshine Produce");
  });

  it("si la entrada ya no existe, el id del directorio o «Proveedor desconocido»", () => {
    expect(alertSupplierName(alert({ supplier_name: null, supplier_id: 7 }))).toBe("Proveedor 7");
    expect(alertSupplierName(alert({ supplier_name: null, supplier_id: null }))).toBe("Proveedor desconocido");
  });
});

describe("formatVariance y alertCountText", () => {
  it("la variación lleva su signo: + en las subidas y − en las bajadas", () => {
    expect(plain(formatVariance(18.43))).toBe("+18,4 %");
    expect(plain(formatVariance(-12))).toBe("−12 %");
    expect(plain(formatVariance(0))).toBe("0 %");
  });

  it("una alerta o varias", () => {
    expect(alertCountText(1)).toBe("1 alerta");
    expect(alertCountText(3)).toBe("3 alertas");
  });
});

describe("enlace desde el reporte semanal", () => {
  it("solo el KPI de alertas de precio enlaza a la página de Compras", () => {
    const withDetail = KPIS.filter((kpi) => kpi.detail).map((kpi) => [kpi.key, kpi.detail?.href]);
    expect(withDetail).toEqual([["price_alert_events_count", "/inventario/alertas-precio"]]);
  });
});
