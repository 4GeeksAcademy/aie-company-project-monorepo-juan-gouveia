import { useCallback } from "react";
import { useAsyncData } from "@/hooks/useAsyncData";
import { listIngredients } from "@/lib/inventory";

// Carga los ingredientes con su stock actual desde la API. Con `locationId`, solo los del país de ese
// local, con su stock y su mínimo allí (PR 5); sin él, todos, con el total y su reparto por local.
// `reload` vuelve a pedirlos (botón "Reintentar" tras un error); `refresh`, sin vaciar la lista (tras
// cambiar un mínimo).
export function useIngredients(locationId?: number | null) {
  const load = useCallback(() => listIngredients(undefined, locationId), [locationId]);
  const { state, reload, refresh } = useAsyncData(load, "No se pudieron cargar los ingredientes.");

  return {
    ingredients: state.status === "success" ? state.data : [],
    fetchState: state,
    reload,
    refresh,
  };
}
