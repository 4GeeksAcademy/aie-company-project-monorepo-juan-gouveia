import type { Currency, PurchaseLine } from "@/types/supplier";

// Períodos que se pueden elegir para las compras (PR 6). La API admite hasta 366 días.
export const PERIOD_OPTIONS = {
  "30": "Últimos 30 días",
  "90": "Últimos 90 días",
  "365": "Últimos 12 meses",
} as const;

export type PeriodOption = keyof typeof PERIOD_OPTIONS;

export const DEFAULT_PERIOD: PeriodOption = "30";

// Las dos monedas, siempre en este orden: no se suman entre sí (sin conversión).
export const CURRENCIES: Currency[] = ["COP", "USD"];

// "3 entradas (1 sin coste)"; el aviso solo si hay entradas sin coste por unidad.
export function entriesText(line: PurchaseLine): string {
  const entries = `${line.entries} ${line.entries === 1 ? "entrada" : "entradas"}`;
  return line.entries_without_cost > 0 ? `${entries} (${line.entries_without_cost} sin coste)` : entries;
}

// Las líneas de una moneda, en el orden de la API (de mayor a menor gasto).
export function linesFor(lines: PurchaseLine[], currency: Currency): PurchaseLine[] {
  return lines.filter((line) => line.currency === currency);
}
