import { priceVarianceAdvice, priceVarianceText, type PriceVarianceContext } from "@/lib/inventory-price-alerts";
import type { PriceVariance } from "@/lib/telemetry/inventory-events";

interface PriceVarianceNoticeProps {
  // null: sin histórico suficiente, sin coste válido o sin proveedor; no hay nada que avisar.
  variance: PriceVariance | null;
  context: PriceVarianceContext | null;
  // El histórico del ingrediente no se pudo cargar: se dice, para no dar el coste por bueno.
  historyFailed: boolean;
}

// Aviso en vivo bajo el coste unitario del formulario de entradas (D2): solo si el coste se desvía más
// del 10 % de la media de 90 días del proveedor. No bloquea el envío. La región se anuncia a los
// lectores de pantalla al aparecer o cambiar, sin mover el foco del campo que se está escribiendo.
export default function PriceVarianceNotice({ variance, context, historyFailed }: PriceVarianceNoticeProps) {
  const alert = variance?.exceedsThreshold && context ? variance : null;
  return (
    <div aria-live="polite">
      {alert && context && (
        <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <p className="font-semibold">{alert.variancePct > 0 ? "Coste por encima de lo habitual" : "Coste por debajo de lo habitual"}</p>
          <p>{priceVarianceText(alert, context)}</p>
          <p>{priceVarianceAdvice(alert)}</p>
        </div>
      )}
      {!alert && historyFailed && (
        <p className="text-xs text-gray-600">No se pudo comparar el coste con el histórico de precios de este proveedor.</p>
      )}
    </div>
  );
}
