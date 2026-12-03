import { useCallback } from "react";
import { useAsyncData } from "@/hooks/useAsyncData";
import { getRateHistory } from "@/lib/proveedores/api";

// Historial de tarifas de un proveedor (GET /suppliers/{id}/rate-history, PR 6).
export function useRateHistory(supplierId: number) {
  const load = useCallback(() => getRateHistory(supplierId), [supplierId]);
  return useAsyncData(load, "No se pudo cargar el historial de tarifas.");
}
