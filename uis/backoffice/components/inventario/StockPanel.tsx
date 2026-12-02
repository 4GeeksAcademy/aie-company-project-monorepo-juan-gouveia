import Button from "@/components/Button";
import StockLevelBadge from "@/components/inventario/StockLevelBadge";
import type { IngredientStock } from "@/hooks/useIngredientStock";
import { formatQuantity } from "@/lib/inventory-labels";
import { INHERITED_NEGATIVE_NOTICE, minimumText } from "@/lib/inventory-location";
import { levelAgainst } from "@/lib/inventory-stock-level";

interface StockPanelProps {
  stock: IngredientStock;
  onRetry: () => void;
  // Nombre del local elegido; sin él, el número.
  locationName: string | null;
}

// Stock del ingrediente elegido en el local elegido, en los formularios de entrada y salida (PR 5):
// "Stock en Medellín Centro: 35 kg", su nivel frente al mínimo del local y ese mínimo.
export default function StockPanel({ stock, onRetry, locationName }: StockPanelProps) {
  if (stock.status === "idle") {
    return <p className="text-sm text-gray-600">Elige el local y el ingrediente para ver el stock de ese local.</p>;
  }
  if (stock.status === "loading") {
    return <p className="text-sm text-gray-600">Cargando el stock del local...</p>;
  }
  if (stock.status === "error") {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-3 text-sm">
        <span className="text-red-700">{stock.message}</span>
        <Button variant="secondary" onClick={onRetry}>
          Reintentar
        </Button>
      </div>
    );
  }
  const { unit } = stock.ingredient;
  const { stock: quantity } = stock.location;
  return (
    <div className="flex flex-col gap-1">
      <p className="flex flex-wrap items-center gap-2 text-base text-black">
        <span>
          <span className="font-semibold text-red-700">Stock en {locationName ?? `el local ${stock.location.location_id}`}:</span>{" "}
          <span className="font-semibold">{formatQuantity(quantity, unit)}</span>
        </span>
        <StockLevelBadge level={levelAgainst(quantity, stock.location.min_quantity)} />
      </p>
      <p className="text-xs text-gray-600">Mínimo: {minimumText(stock.location, unit)}.</p>
      {quantity < 0 && <p className="text-xs text-amber-900">{INHERITED_NEGATIVE_NOTICE}</p>}
    </div>
  );
}
