import type { Unit } from "@/types/inventory";

// Niveles de stock del inventario (decisión F4; PR 5, D3). Desde el PR 5 el mínimo de cada local lo
// da la API (`min_quantity` de `stock_by_location`): el de la unidad, salvo que el local fije otro.
// `levelAgainst` compara con ese mínimo. Los umbrales por unidad de aquí son los mismos que usa la API
// por defecto (`UNIT_MINIMUMS` en services/brasaland-api/app/domains/inventory/thresholds.py); aquí solo
// los usa la leyenda. La telemetría lee el mínimo del local del 201 de la salida (PR 5, D6):
//
// - "out"     — Sin stock: current_stock = 0. No se puede registrar ninguna salida.
// - "low"     — Stock bajo: mayor que 0 pero por debajo del umbral de su unidad.
// - "healthy" — Stock saludable: igual o por encima del umbral.
//
// El umbral depende de la unidad, porque las cantidades no son comparables entre sí: 20 kg de carne
// no equivalen a 20 cajas para llevar.
//   kg     < 40  → bajo (carnes y verduras: unos pocos días de consumo de un local)
//   litro  < 25  → bajo (salsas y bebidas)
//   unidad < 100 → bajo (envases: se gastan por cientos)
// Son valores iniciales para que Operaciones los ajuste: cambiarlos aquí cambia toda la herramienta.
export const LOW_STOCK_THRESHOLDS: Record<Unit, number> = {
  kg: 40,
  litro: 25,
  unidad: 100,
};

export type StockLevel = "out" | "low" | "healthy";

// Nivel frente a un mínimo dado: el del local en las vistas por local (PR 5).
export function levelAgainst(stock: number, minimum: number): StockLevel {
  if (stock <= 0) return "out";
  return stock < minimum ? "low" : "healthy";
}

export function stockLevel(stock: number, unit: Unit): StockLevel {
  return levelAgainst(stock, LOW_STOCK_THRESHOLDS[unit]);
}

// Texto de cada nivel: el color nunca es la única señal.
export const STOCK_LEVEL_LABELS: Record<StockLevel, string> = {
  out: "Sin stock",
  low: "Stock bajo",
  healthy: "Stock saludable",
};
