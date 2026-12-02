import { appendRows, mergeOrders, NO_ORDER_FILTERS, splitCounts, toOrdersQuery } from "@/lib/inventory-orders";
import type { IngredientEntry, IngredientExit } from "@/types/inventory";

// Proyección plana del ingrediente que acompaña a cada orden (docs/serialization-audit.md, D4).
const INGREDIENT = { ingredient_id: 1, ingredient_name: "Falda de ternera", ingredient_sku: "BRS-BEEF-001", ingredient_unit: "kg" as const };
const USER = "d445afb4-d2f2-4caa-bbf5-9e0023fcfbb2";

function entry(id: number, created_at: string): IngredientEntry {
  return { id, ...INGREDIENT, quantity: 10, location_id: 1, created_at, user_uuid: USER, supplier_name: "Carnes del Valle S.A.S.", unit_cost: 38500 };
}

function exit(id: number, created_at: string): IngredientExit {
  return { id, ...INGREDIENT, quantity: 2, location_id: 1, created_at, user_uuid: USER, reason: "waste", waste_reason: "expired" };
}

describe("mergeOrders", () => {
  it("junta entradas y salidas de la más reciente a la más antigua", () => {
    const rows = mergeOrders({
      inbound: [entry(2, "2026-11-16T10:00:00Z"), entry(1, "2026-11-14T09:00:00Z")],
      outbound: [exit(1, "2026-11-15T12:00:00Z")],
    });
    expect(rows.map((row) => row.key)).toEqual(["entry-2", "exit-1", "entry-1"]);
    expect(rows.map((row) => row.kind)).toEqual(["entry", "exit", "entry"]);
  });

  it("da claves distintas a una entrada y una salida con el mismo id", () => {
    const rows = mergeOrders({ inbound: [entry(1, "2026-11-14T09:00:00Z")], outbound: [exit(1, "2026-11-14T09:00:00Z")] });
    expect(new Set(rows.map((row) => row.key)).size).toBe(2);
  });

  it("devuelve una lista vacía si no hay órdenes", () => {
    expect(mergeOrders({ inbound: [], outbound: [] })).toEqual([]);
  });
});

describe("toOrdersQuery", () => {
  it("sin filtros no envía nada (la API devuelve todas)", () => {
    expect(toOrdersQuery(NO_ORDER_FILTERS)).toEqual({});
  });

  it("traduce el tipo y envía el texto sin espacios de más", () => {
    expect(toOrdersQuery({ kind: "entry", ingredient: "  Plátano " })).toEqual({ type: "inbound", q: "Plátano" });
    expect(toOrdersQuery({ kind: "exit", ingredient: "   " })).toEqual({ type: "outbound" });
  });
});

describe("splitCounts", () => {
  it("sin filtro de tipo, las salidas son el total menos las entradas", () => {
    expect(splitCounts("", 120, 70)).toEqual({ entries: 70, exits: 50 });
  });

  it("con filtro de tipo, todo el total es de ese tipo", () => {
    expect(splitCounts("entry", 12, null)).toEqual({ entries: 12, exits: 0 });
    expect(splitCounts("exit", 12, null)).toEqual({ entries: 0, exits: 12 });
  });

  it("sin el total de entradas no hay desglose", () => {
    expect(splitCounts("", 120, null)).toBeNull();
  });

  it("nunca da salidas negativas si el total de entradas llegó más alto (una entrada nueva entre las dos peticiones)", () => {
    expect(splitCounts("", 10, 11)).toEqual({ entries: 10, exits: 0 });
  });
});

describe("appendRows", () => {
  it("añade la página siguiente al final", () => {
    const first = mergeOrders({ inbound: [entry(3, "2026-11-16T10:00:00Z")], outbound: [exit(2, "2026-11-15T10:00:00Z")] });
    const next = mergeOrders({ inbound: [entry(2, "2026-11-14T10:00:00Z")], outbound: [] });
    expect(appendRows(first, next).map((row) => row.key)).toEqual(["entry-3", "exit-2", "entry-2"]);
  });

  it("descarta las repetidas por tipo e id, pero no confunde una entrada con una salida del mismo id", () => {
    const first = mergeOrders({ inbound: [entry(2, "2026-11-16T10:00:00Z")], outbound: [] });
    const next = mergeOrders({ inbound: [entry(2, "2026-11-16T10:00:00Z")], outbound: [exit(2, "2026-11-15T10:00:00Z")] });
    expect(appendRows(first, next).map((row) => row.key)).toEqual(["entry-2", "exit-2"]);
  });
});
