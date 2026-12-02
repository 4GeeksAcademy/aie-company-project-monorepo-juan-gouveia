import { useCallback } from "react";
import { useAsyncData } from "@/hooks/useAsyncData";
import { listIngredientEntries } from "@/lib/inventory";
import type { IngredientEntry } from "@/types/inventory";

// Entradas de un ingrediente y el momento en que se pidieron (la ventana de 90 días se mide desde ahí).
export interface IngredientEntries {
  entries: IngredientEntry[];
  loadedAt: number;
}

// Entradas del ingrediente elegido (GET /inventory/orders?type=inbound&ingredient_id=X), para el aviso
// de precio del formulario de entradas. Sin ingrediente no pide nada (`data` es null). `refresh` las
// vuelve a pedir sin vaciar el aviso, por ejemplo tras registrar una entrada.
export function useIngredientEntries(ingredientId: string) {
  const load = useCallback(async (): Promise<IngredientEntries | null> => {
    if (!ingredientId) return null;
    const entries = await listIngredientEntries(Number(ingredientId));
    return { entries, loadedAt: Date.now() };
  }, [ingredientId]);
  const { state, refresh } = useAsyncData(load, "No se pudo comprobar el histórico de precios.");

  return { history: state.status === "success" ? state.data : null, historyState: state, refreshHistory: refresh };
}
