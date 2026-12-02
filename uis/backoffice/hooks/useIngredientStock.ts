import { useEffect, useState } from "react";
import { getIngredient } from "@/lib/inventory";
import { toUserMessage } from "@/lib/error-message";
import type { Ingredient, LocationStock } from "@/types/inventory";

// Cada estado recuerda de qué ingrediente y local es: así nunca se muestra el stock de otro.
type StockState =
  | { id: string; status: "loading" }
  | { id: string; status: "error"; message: string }
  | { id: string; status: "success"; ingredient: Ingredient; location: LocationStock };

export type IngredientStock = { status: "idle" } | StockState;

// Stock del ingrediente elegido **en el local elegido** (PR 5: una salida solo usa el stock de su
// local), con su mínimo. Se pide a la API (GET /inventory/products/{id}?location_id=) cada vez que
// cambian el ingrediente o el local y cuando se llama a `refresh` (tras registrar una orden o recibir
// un 400 de stock insuficiente). Sin los dos, no se pide nada. Si cambian antes de que llegue la
// respuesta, la anterior se descarta.
export function useIngredientStock(ingredientId: string, locationId: string) {
  const [state, setState] = useState<StockState | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const key = ingredientId && locationId ? `${ingredientId}@${locationId}` : "";

  useEffect(() => {
    if (!key) return;
    let cancelled = false;

    async function load() {
      setState({ id: key, status: "loading" });
      try {
        const ingredient = await getIngredient(Number(ingredientId), Number(locationId));
        if (cancelled) return;
        const location = ingredient.stock_by_location.find((item) => item.location_id === Number(locationId));
        if (!location) throw new Error("La API no devolvió el stock del local.");
        setState({ id: key, status: "success", ingredient, location });
      } catch (err) {
        if (cancelled) return;
        setState({
          id: key,
          status: "error",
          message: toUserMessage(err, "No se pudo cargar el stock del ingrediente."),
        });
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [key, ingredientId, locationId, refreshKey]);

  // Sin ingrediente o sin local no hay nada que mostrar; con un estado de otro par, se está cargando.
  let stock: IngredientStock;
  if (!key) stock = { status: "idle" };
  else if (!state || state.id !== key) stock = { id: key, status: "loading" };
  else stock = state;

  return { stock, refresh: () => setRefreshKey((key) => key + 1) };
}
