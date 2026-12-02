import StockLevelBadge from "@/components/inventario/StockLevelBadge";
import { LOW_STOCK_THRESHOLDS } from "@/lib/inventory-stock-level";
import type { Unit } from "@/types/inventory";

// Los mínimos por defecto se leen de LOW_STOCK_THRESHOLDS (los mismos que usa la API por unidad).
// Desde el PR 5, cada local puede fijar otro mínimo para un ingrediente.
const thresholds = (Object.entries(LOW_STOCK_THRESHOLDS) as [Unit, number][])
  .map(([unit, threshold]) => `${threshold} ${unit}`)
  .join(", ");

export default function StockLevelLegend() {
  return (
    <section aria-labelledby="stock-legend-title" className="rounded-lg border border-red-200 bg-white p-4 text-sm">
      <h2 id="stock-legend-title" className="mb-2 font-semibold text-red-700">
        Niveles de stock
      </h2>
      <ul className="flex flex-col gap-2">
        <li className="flex flex-wrap items-center gap-2">
          <StockLevelBadge level="out" />
          <span className="text-black">el stock del local es 0 (o negativo, por órdenes anteriores al stock por local): no se puede registrar ninguna salida.</span>
        </li>
        <li className="flex flex-wrap items-center gap-2">
          <StockLevelBadge level="low" />
          <span className="text-black">por debajo del mínimo del local: el de su unidad ({thresholds}) salvo que el local fije otro.</span>
        </li>
        <li className="flex flex-wrap items-center gap-2">
          <StockLevelBadge level="healthy" />
          <span className="text-black">igual o por encima de ese mínimo.</span>
        </li>
      </ul>
    </section>
  );
}
