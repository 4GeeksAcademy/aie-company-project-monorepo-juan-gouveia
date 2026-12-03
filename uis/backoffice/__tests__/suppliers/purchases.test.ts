// Historial de tarifas y compras consolidadas del directorio de proveedores (PR 6): rutas del
// intermediario (lib/proveedores/api.ts) y textos de la tabla de compras (lib/proveedores/purchases.ts).
// `fetch` está simulado: no hay red.
import { getPurchases, getRateHistory } from "@/lib/proveedores/api";
import { recorderText } from "@/lib/proveedores/labels";
import { entriesText, linesFor } from "@/lib/proveedores/purchases";
import type { PurchaseLine } from "@/types/supplier";

jest.mock("@/lib/auth/session", () => ({
  getSessionClaims: () => null,
  endServerSession: jest.fn(),
  forgetSession: jest.fn(),
}));

const fetchMock = jest.fn();

beforeEach(() => {
  fetchMock.mockReset();
  global.fetch = fetchMock as unknown as typeof fetch;
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } }),
  );
});

afterEach(() => {
  jest.useRealTimers();
});

function lastUrl(): string {
  return (fetchMock.mock.calls.at(-1) as [string, RequestInit])[0];
}

function line(changes: Partial<PurchaseLine>): PurchaseLine {
  return {
    supplier_id: 1,
    supplier_name: "Carnes del Valle S.A.S.",
    currency: "COP",
    entries: 3,
    entries_without_cost: 0,
    spend: 460000,
    last_entry_at: "2026-12-03T10:00:00Z",
    ...changes,
  };
}

describe("rutas del intermediario", () => {
  it("pide el historial de tarifas del proveedor", async () => {
    await getRateHistory(7);
    expect(lastUrl()).toBe("/api/suppliers/7/rate-history");
  });

  it("pide las compras de los últimos días en UTC, incluido hoy", async () => {
    jest.useFakeTimers().setSystemTime(new Date("2026-12-03T23:30:00Z"));
    await getPurchases(30);
    expect(lastUrl()).toBe("/api/purchases?start=2026-11-04&end=2026-12-03");
  });

  it("acota las compras a un proveedor", async () => {
    jest.useFakeTimers().setSystemTime(new Date("2026-12-03T08:00:00Z"));
    await getPurchases(90, 4);
    expect(lastUrl()).toBe("/api/purchases?start=2026-09-05&end=2026-12-03&supplier_id=4");
  });
});

describe("textos de la tabla de compras", () => {
  it("cuenta las entradas y avisa de las que no tienen coste", () => {
    expect(entriesText(line({ entries: 1 }))).toBe("1 entrada");
    expect(entriesText(line({ entries: 3, entries_without_cost: 1 }))).toBe("3 entradas (1 sin coste)");
  });

  it("separa las líneas por moneda sin cambiar su orden", () => {
    const lines = [line({ supplier_id: 1 }), line({ supplier_id: 9, currency: "USD" }), line({ supplier_id: null })];
    expect(linesFor(lines, "COP").map((item) => item.supplier_id)).toEqual([1, null]);
    expect(linesFor(lines, "USD").map((item) => item.supplier_id)).toEqual([9]);
  });
});

describe("recorderText", () => {
  const change = { rate_per_unit: 28500, currency: "COP" as const, recorded_at: "2026-12-03T15:00:00Z" };

  it("nombra a quien registró la tarifa", () => {
    expect(recorderText({ ...change, recorded_by: "u-1", recorded_by_name: "Equipo de Compras" })).toBe(
      "Por Equipo de Compras",
    );
  });

  it("lo dice si el perfil no tiene nombre", () => {
    expect(recorderText({ ...change, recorded_by: "u-1", recorded_by_name: null })).toBe(
      "Por un usuario sin nombre en su perfil",
    );
  });

  it("marca la tarifa inicial, que no tiene autor", () => {
    expect(recorderText({ ...change, recorded_by: null, recorded_by_name: null })).toBe("Tarifa inicial, sin autor");
  });
});
