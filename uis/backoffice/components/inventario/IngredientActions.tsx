import Link from "next/link";
import type { Ingredient } from "@/types/inventory";

const ACTION_LINK =
  "rounded-md border border-red-200 px-3 py-1.5 text-center text-xs font-semibold text-red-700 hover:bg-red-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-700";

interface IngredientActionsProps {
  ingredient: Ingredient;
  // Sin local asignado, la cuenta no registra órdenes (PR 5, D4): no se ofrecen los enlaces.
  canRecordOrders: boolean;
  // "Ajustar stock": abre el modal que intenta el cambio directo (lo rechaza la API).
  onAdjustStock: (ingredient: Ingredient) => void;
}

// Acciones de cada fila de la lista de ingredientes: registrar una entrada o una salida de ese
// ingrediente (el formulario llega con él elegido) y el intento de ajuste directo.
export default function IngredientActions({ ingredient, canRecordOrders, onAdjustStock }: IngredientActionsProps) {
  const query = `?ingredient_id=${ingredient.id}`;
  return (
    <div className="mt-1 flex flex-wrap gap-2 lg:mt-0 lg:flex-col">
      {canRecordOrders && (
        <>
          <Link
            href={`/inventario/ordenes/entrada${query}`}
            aria-label={`Registrar entrada de ${ingredient.name}`}
            className={ACTION_LINK}
          >
            Registrar entrada
          </Link>
          <Link
            href={`/inventario/ordenes/salida${query}`}
            aria-label={`Registrar salida de ${ingredient.name}`}
            className={ACTION_LINK}
          >
            Registrar salida
          </Link>
        </>
      )}
      <button
        type="button"
        onClick={() => onAdjustStock(ingredient)}
        aria-label={`Ajustar stock de ${ingredient.name}`}
        className={ACTION_LINK}
      >
        Ajustar stock
      </button>
    </div>
  );
}
