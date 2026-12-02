import { useCallback } from "react";
import { useAsyncData } from "@/hooks/useAsyncData";
import { listPriceAlerts } from "@/lib/inventory";
import { groupAlertsByProduct, type PriceAlertFilters } from "@/lib/inventory-price-alerts";

// Alertas de precio del periodo, agrupadas por producto. Cada cambio de filtro vuelve a pedirlas a la
// API (sin caché: tienen que verse al momento). `reload` repite la petición ("Reintentar").
export function usePriceAlerts({ days, country, direction }: PriceAlertFilters) {
  const load = useCallback(
    async () => groupAlertsByProduct(await listPriceAlerts({ days, country, direction })),
    [days, country, direction]
  );
  const { state, reload } = useAsyncData(load, "No se pudieron cargar las alertas de precio.");
  return { fetchState: state, reload };
}
