import IngredientActions from "@/components/inventario/IngredientActions";
import { COUNTRY_DESCRIPTIONS, FIELD_LABELS, formatQuantity } from "@/lib/inventory-labels";
import { locationName } from "@/lib/locations";
import type { Ingredient } from "@/types/inventory";
import type { Location } from "@/types/locations";

const COLUMNS =
  "lg:grid lg:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_6rem_minmax(0,1.2fr)_5rem_minmax(0,2fr)_9rem] lg:items-start lg:gap-4";

function CardLabel({ children }: { children: React.ReactNode }) {
  return <span className="font-semibold text-red-700 lg:hidden">{children}: </span>;
}

interface IngredientTotalsTableProps {
  ingredients: Ingredient[];
  // Catálogo de locales, para el nombre de cada uno; sin él, el número.
  locations: Location[];
  canRecordOrders: boolean;
  onAdjustStock: (ingredient: Ingredient) => void;
}

// "Todos los locales" (PR 5, D8): el total de la cadena (`current_stock`, la fórmula del briefing) y,
// al abrirlo, el stock de cada local con órdenes. Sin nivel de color: no hay un mínimo global.
export default function IngredientTotalsTable({ ingredients, locations, canRecordOrders, onAdjustStock }: IngredientTotalsTableProps) {
  return (
    <div className="rounded-lg border border-red-200 bg-white shadow-md">
      <div
        aria-hidden="true"
        className={`hidden border-b border-red-200 px-4 py-2 text-xs font-semibold uppercase text-red-700 ${COLUMNS}`}
      >
        <span>{FIELD_LABELS.name}</span>
        <span>{FIELD_LABELS.sku}</span>
        <span>{FIELD_LABELS.category}</span>
        <span>{FIELD_LABELS.country}</span>
        <span>{FIELD_LABELS.unit}</span>
        <span>Stock total y por local</span>
        <span>Órdenes</span>
      </div>

      <ul className="divide-y divide-red-100">
        {ingredients.map((ingredient) => (
          <li key={ingredient.id} className={`flex flex-col gap-2 px-4 py-4 ${COLUMNS}`}>
            <p className="font-semibold text-black">{ingredient.name}</p>

            <p className="break-all text-sm text-black">
              <CardLabel>{FIELD_LABELS.sku}</CardLabel>
              {ingredient.sku}
            </p>

            <p className="text-sm text-black">
              <CardLabel>{FIELD_LABELS.category}</CardLabel>
              {ingredient.category}
            </p>

            <p className="text-sm text-black">
              <CardLabel>{FIELD_LABELS.country}</CardLabel>
              {ingredient.country} ({COUNTRY_DESCRIPTIONS[ingredient.country]})
            </p>

            <p className="text-sm text-black">
              <CardLabel>{FIELD_LABELS.unit}</CardLabel>
              {ingredient.unit}
            </p>

            <div className="text-sm text-black">
              <p>
                <CardLabel>Stock total</CardLabel>
                <span className="font-semibold">{formatQuantity(ingredient.current_stock, ingredient.unit)}</span>
                <span className="text-gray-600"> en total</span>
              </p>
              {ingredient.stock_by_location.length === 0 ? (
                <p className="text-xs text-gray-600">Ningún local tiene órdenes de este ingrediente.</p>
              ) : (
                <details className="mt-1">
                  <summary className="cursor-pointer text-xs font-semibold text-red-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-700">
                    Por local ({ingredient.stock_by_location.length})
                  </summary>
                  <ul className="mt-1 flex flex-col gap-0.5 text-xs">
                    {ingredient.stock_by_location.map((item) => (
                      <li key={item.location_id} className="flex justify-between gap-3">
                        <span>{locationName(locations, item.location_id)}</span>
                        <span className={`tabular-nums ${item.stock < 0 ? "font-semibold text-amber-900" : ""}`}>
                          {formatQuantity(item.stock, ingredient.unit)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>

            <IngredientActions ingredient={ingredient} canRecordOrders={canRecordOrders} onAdjustStock={onAdjustStock} />
          </li>
        ))}
      </ul>
    </div>
  );
}
