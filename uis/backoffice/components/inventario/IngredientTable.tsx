import IngredientActions from "@/components/inventario/IngredientActions";
import MinimumEditor from "@/components/inventario/MinimumEditor";
import StockLevelBadge from "@/components/inventario/StockLevelBadge";
import { FIELD_LABELS, formatQuantity } from "@/lib/inventory-labels";
import { INHERITED_NEGATIVE_NOTICE, locationStockOf } from "@/lib/inventory-location";
import { levelAgainst } from "@/lib/inventory-stock-level";
import type { Ingredient } from "@/types/inventory";

// Una sola lista: tarjetas apiladas en móvil y tablet, y columnas alineadas desde lg (con siete
// columnas, md se queda estrecho).
const COLUMNS =
  "lg:grid lg:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_6rem_5rem_minmax(0,1.4fr)_minmax(0,1.6fr)_9rem] lg:items-start lg:gap-4";

// Etiqueta de campo visible solo en las tarjetas (en lg la da la cabecera de columnas).
function CardLabel({ children }: { children: React.ReactNode }) {
  return <span className="font-semibold text-red-700 lg:hidden">{children}: </span>;
}

interface IngredientTableProps {
  // Ingredientes pedidos con `location_id`: cada uno trae el stock y el mínimo de ese local.
  ingredients: Ingredient[];
  locationId: number;
  // El admin, o el gerente de este local, cambian los mínimos (PR 5, D5).
  canEditMinimums: boolean;
  canRecordOrders: boolean;
  onMinimumChanged: () => void;
  onAdjustStock: (ingredient: Ingredient) => void;
}

// Stock de un local (PR 5, D8): cada ingrediente con su stock en el local, su nivel frente al mínimo
// del local y ese mínimo, que el admin o el gerente del local pueden cambiar.
export default function IngredientTable({
  ingredients,
  locationId,
  canEditMinimums,
  canRecordOrders,
  onMinimumChanged,
  onAdjustStock,
}: IngredientTableProps) {
  return (
    <div className="rounded-lg border border-red-200 bg-white shadow-md">
      <div
        aria-hidden="true"
        className={`hidden border-b border-red-200 px-4 py-2 text-xs font-semibold uppercase text-red-700 ${COLUMNS}`}
      >
        <span>{FIELD_LABELS.name}</span>
        <span>{FIELD_LABELS.sku}</span>
        <span>{FIELD_LABELS.category}</span>
        <span>{FIELD_LABELS.unit}</span>
        <span>Stock en el local</span>
        <span>Mínimo</span>
        <span>Órdenes</span>
      </div>

      <ul className="divide-y divide-red-100">
        {ingredients.map((ingredient) => {
          const location = locationStockOf(ingredient, locationId);
          return (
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
                <CardLabel>{FIELD_LABELS.unit}</CardLabel>
                {ingredient.unit}
              </p>

              {location ? (
                <div className="flex flex-col gap-1 text-sm text-black">
                  <div className="flex flex-wrap items-center gap-2 lg:flex-col lg:items-start lg:gap-1">
                    <span>
                      <CardLabel>Stock en el local</CardLabel>
                      <span className="font-semibold">{formatQuantity(location.stock, ingredient.unit)}</span>
                    </span>
                    <StockLevelBadge level={levelAgainst(location.stock, location.min_quantity)} />
                  </div>
                  {location.stock < 0 && <p className="text-xs text-amber-900">{INHERITED_NEGATIVE_NOTICE}</p>}
                </div>
              ) : (
                <p className="text-sm text-gray-600">Sin datos de este local.</p>
              )}

              <div className="text-sm">
                <span className="font-semibold text-red-700 lg:hidden">Mínimo:</span>
                {location && (
                  <MinimumEditor
                    ingredient={ingredient}
                    location={location}
                    editable={canEditMinimums}
                    onChanged={onMinimumChanged}
                  />
                )}
              </div>

              <IngredientActions ingredient={ingredient} canRecordOrders={canRecordOrders} onAdjustStock={onAdjustStock} />
            </li>
          );
        })}
      </ul>
    </div>
  );
}
