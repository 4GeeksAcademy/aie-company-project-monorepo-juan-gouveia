"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import EmptyMessage from "@/components/EmptyMessage";
import LabeledSelect from "@/components/LabeledSelect";
import LoadingMessage from "@/components/LoadingMessage";
import FormAlert from "@/components/auth/FormAlert";
import IngredientTable from "@/components/inventario/IngredientTable";
import IngredientTotalsTable from "@/components/inventario/IngredientTotalsTable";
import StockLevelLegend from "@/components/inventario/StockLevelLegend";
import RetryableError from "@/components/RetryableError";
import { useIngredients } from "@/hooks/useIngredients";
import { useLocations } from "@/hooks/useLocations";
import { useSession } from "@/hooks/useSession";
import { accountScope, canEditMinimums, locationStockOf, NO_LOCATION_MESSAGE } from "@/lib/inventory-location";
import { levelAgainst } from "@/lib/inventory-stock-level";
import { locationName, locationOptions } from "@/lib/locations";
import type { Ingredient } from "@/types/inventory";

// Solo se descarga al pulsar "Ajustar stock", como los demás modales del backoffice.
const StockAdjustModal = dynamic(() => import("@/components/inventario/StockAdjustModal"));

// Lista de ingredientes por local (PR 5, D8):
// - un gerente o un usuario ven fijo el stock de su local, con el mínimo y el nivel de ese local;
// - el admin elige un local o "Todos los locales" (el total del briefing y su reparto por local);
// - sin local asignado se avisa de que no puede registrar órdenes, y se ve el total.
export default function IngredientsPanel() {
  const { user } = useSession();
  const scope = accountScope(user);
  // Local elegido por el admin; "" = todos los locales.
  const [chosen, setChosen] = useState("");
  const locationId = scope.kind === "fixed" ? scope.locationId : scope.kind === "any" && chosen ? Number(chosen) : null;
  const { ingredients, fetchState, reload, refresh } = useIngredients(locationId);
  // Nombres de los locales; si el catálogo no carga, se muestra el número.
  const { locations } = useLocations();
  const [adjusting, setAdjusting] = useState<Ingredient | null>(null);
  const canRecordOrders = scope.kind !== "none";

  return (
    <div className="flex flex-col gap-4">
      {scope.kind === "any" && (
        <LabeledSelect
          label="Local"
          value={chosen}
          options={locationOptions(locations)}
          placeholder="Todos los locales"
          onChange={setChosen}
        />
      )}
      {scope.kind === "fixed" && (
        <p className="text-sm text-black">
          Stock de <span className="font-semibold">{locationName(locations, scope.locationId)}</span>, el local de tu
          cuenta.
        </p>
      )}
      {scope.kind === "none" && <FormAlert tone="error">{NO_LOCATION_MESSAGE}</FormAlert>}

      {locationId !== null && <StockLevelLegend />}

      {fetchState.status === "loading" && <LoadingMessage>Cargando ingredientes...</LoadingMessage>}

      {fetchState.status === "error" && <RetryableError onRetry={reload}>{fetchState.message}</RetryableError>}

      {fetchState.status === "success" &&
        (ingredients.length === 0 ? (
          <EmptyMessage>Todavía no hay ingredientes registrados.</EmptyMessage>
        ) : locationId !== null ? (
          <LocationView
            ingredients={ingredients}
            locationId={locationId}
            canEdit={canEditMinimums(user, locationId)}
            canRecordOrders={canRecordOrders}
            onMinimumChanged={refresh}
            onAdjustStock={setAdjusting}
          />
        ) : (
          <>
            <p className="text-sm text-black" aria-live="polite">
              {ingredients.length} ingredientes. Stock total de la cadena; abre «Por local» para ver el de cada local.
            </p>
            <IngredientTotalsTable
              ingredients={ingredients}
              locations={locations}
              canRecordOrders={canRecordOrders}
              onAdjustStock={setAdjusting}
            />
          </>
        ))}

      {adjusting && <StockAdjustModal ingredient={adjusting} onClose={() => setAdjusting(null)} />}
    </div>
  );
}

interface LocationViewProps {
  ingredients: Ingredient[];
  locationId: number;
  canEdit: boolean;
  canRecordOrders: boolean;
  onMinimumChanged: () => void;
  onAdjustStock: (ingredient: Ingredient) => void;
}

// El resumen y la tabla de un local: los niveles se cuentan con el mínimo de ese local.
function LocationView({ ingredients, locationId, canEdit, canRecordOrders, onMinimumChanged, onAdjustStock }: LocationViewProps) {
  const levels = ingredients.map((ingredient) => {
    const location = locationStockOf(ingredient, locationId);
    return location ? levelAgainst(location.stock, location.min_quantity) : null;
  });
  const lowCount = levels.filter((level) => level === "low").length;
  const outCount = levels.filter((level) => level === "out").length;

  return (
    <>
      <p className="text-sm text-black" aria-live="polite">
        {ingredients.length} ingredientes: {lowCount} con stock bajo y {outCount} sin stock en este local.
      </p>
      <IngredientTable
        ingredients={ingredients}
        locationId={locationId}
        canEditMinimums={canEdit}
        canRecordOrders={canRecordOrders}
        onMinimumChanged={onMinimumChanged}
        onAdjustStock={onAdjustStock}
      />
    </>
  );
}
