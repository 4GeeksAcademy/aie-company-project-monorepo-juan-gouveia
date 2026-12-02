import type { PriceVariance } from "@/lib/telemetry/inventory-events";
import { formatMoney, formatRatio } from "@/lib/weekly-report";

// Alertas de precio a la vista (PR 4): textos del aviso del formulario de entradas. La regla que
// decide si hay alerta es `computePriceVariance` (lib/telemetry/inventory-events.ts), la misma que
// emite `ingredient_price_variance_detected`.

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
