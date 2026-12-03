import { useCallback, useState } from "react";
import { useAsyncData } from "@/hooks/useAsyncData";
import { getPurchases } from "@/lib/proveedores/api";
import { DEFAULT_PERIOD, type PeriodOption } from "@/lib/proveedores/purchases";

// Compras consolidadas por proveedor (GET /suppliers/purchases, PR 6) del período elegido. Con
// `supplierId`, solo las de ese proveedor. Cambiar el período vuelve a pedirlas sin recargar la página.
export function useSupplierPurchases(supplierId?: number) {
  const [period, setPeriod] = useState<PeriodOption>(DEFAULT_PERIOD);
  const load = useCallback(() => getPurchases(Number(period), supplierId), [period, supplierId]);
  const { state, reload } = useAsyncData(load, "No se pudieron cargar las compras.");
  return { period, setPeriod, state, reload };
}
