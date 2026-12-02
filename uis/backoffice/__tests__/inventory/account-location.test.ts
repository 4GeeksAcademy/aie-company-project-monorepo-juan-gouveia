// Stock por local en el backoffice (lib/inventory-location.ts y `levelAgainst`, PR 5): qué local
// corresponde a cada cuenta, quién cambia los mínimos y los textos del mínimo y de los negativos.
import {
  accountScope,
  canEditMinimums,
  locationStockOf,
  minimumText,
  parseMinimum,
} from "@/lib/inventory-location";
import { levelAgainst, stockLevel } from "@/lib/inventory-stock-level";
import type { Ingredient, LocationStock } from "@/types/inventory";

const plain = (text: string) => text.replace(/ | /g, " ");

describe("accountScope", () => {
  it("el admin trabaja con cualquier local, tenga uno asignado o no", () => {
    expect(accountScope({ role: "admin", location_id: null })).toEqual({ kind: "any" });
    expect(accountScope({ role: "admin", location_id: 3 })).toEqual({ kind: "any" });
  });

  it("un gerente o un usuario con local, solo con el suyo", () => {
    expect(accountScope({ role: "manager", location_id: 3 })).toEqual({ kind: "fixed", locationId: 3 });
    expect(accountScope({ role: "user", location_id: 10 })).toEqual({ kind: "fixed", locationId: 10 });
  });

  it("sin local asignado (o sin sesión), ninguno", () => {
    expect(accountScope({ role: "manager", location_id: null })).toEqual({ kind: "none" });
    expect(accountScope(null)).toEqual({ kind: "none" });
  });
});

describe("canEditMinimums", () => {
  it("el admin en cualquier local y el gerente solo en el suyo", () => {
    expect(canEditMinimums({ role: "admin", location_id: null }, 5)).toBe(true);
    expect(canEditMinimums({ role: "manager", location_id: 5 }, 5)).toBe(true);
    expect(canEditMinimums({ role: "manager", location_id: 5 }, 6)).toBe(false);
  });

  it("un usuario nunca, ni en su local", () => {
    expect(canEditMinimums({ role: "user", location_id: 5 }, 5)).toBe(false);
    expect(canEditMinimums(null, 5)).toBe(false);
  });
});

describe("stock y mínimo de un local", () => {
  const CENTRO: LocationStock = { location_id: 1, stock: 35, min_quantity: 40, min_source: "unit" };
  const BEEF: Ingredient = {
    id: 1, name: "Falda de ternera", sku: "BRS-BEEF-001", unit: "kg", category: "meat", country: "CO",
    current_stock: 30, stock_by_location: [CENTRO, { ...CENTRO, location_id: 2, stock: -5 }],
  };

  it("locationStockOf encuentra el local o no devuelve nada", () => {
    expect(locationStockOf(BEEF, 2)?.stock).toBe(-5);
    expect(locationStockOf(BEEF, 9)).toBeUndefined();
  });

  it("minimumText dice el mínimo y de dónde sale", () => {
    expect(plain(minimumText(CENTRO, "kg"))).toBe("40 kg (el de su unidad)");
    expect(plain(minimumText({ ...CENTRO, min_quantity: 12.5, min_source: "configured" }, "litro"))).toBe(
      "12.5 litro (fijado para este local)"
    );
  });

  it("levelAgainst compara con el mínimo del local, no con el de la unidad", () => {
    expect(levelAgainst(35, 30)).toBe("healthy");
    expect(levelAgainst(35, 40)).toBe("low");
    expect(levelAgainst(40, 40)).toBe("healthy");
    // Sin stock, o en negativo por órdenes anteriores al stock por local.
    expect([levelAgainst(0, 40), levelAgainst(-5, 40)]).toEqual(["out", "out"]);
    // stockLevel sigue usando el de la unidad.
    expect(stockLevel(35, "kg")).toBe("low");
  });
});

describe("parseMinimum", () => {
  it.each([
    ["60", 60],
    [" 12.5 ", 12.5],
    ["12,5", 12.5],
  ])("acepta %p", (text, expected) => {
    expect(parseMinimum(text)).toBe(expected);
  });

  it.each(["", "0", "-3", "abc", "1e400"])("rechaza %p", (text) => {
    expect(parseMinimum(text)).toBeNull();
  });
});
