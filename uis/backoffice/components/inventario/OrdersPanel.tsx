"use client";

import { useState } from "react";
import EmptyMessage from "@/components/EmptyMessage";
import LoadingMessage from "@/components/LoadingMessage";
import OrderFilters from "@/components/inventario/OrderFilters";
import OrderHistory from "@/components/inventario/OrderHistory";
import RetryableError from "@/components/RetryableError";
import ShowMoreButton from "@/components/ShowMoreButton";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { useOrders } from "@/hooks/useOrders";
import { useSession } from "@/hooks/useSession";
import { useListFilterTelemetry } from "@/hooks/useListFilterTelemetry";
import { useLocations } from "@/hooks/useLocations";
import { NO_ORDER_FILTERS, type OrderFilters as Filters } from "@/lib/inventory-orders";

// Espera tras la última pulsación del buscador antes de pedir la lista a la API.
const SEARCH_DELAY_MS = 300;

// Historial de órdenes, solo de lectura, con filtros por tipo e ingrediente. La API filtra y pagina:
// se piden 50 órdenes y 50 más con cada "Mostrar más".
export default function OrdersPanel() {
  const [filters, setFilters] = useState<Filters>(NO_ORDER_FILTERS);
  // El campo responde al momento; la petición sale cuando se deja de escribir.
  const ingredient = useDebouncedValue(filters.ingredient, SEARCH_DELAY_MS);
  const { orders, total, counts, apiTotal, nextCount, loadMore, moreState, fetchState, reload } = useOrders({
    kind: filters.kind,
    ingredient,
  });
  // Solo para los nombres de los locales: si el catálogo no carga, el historial muestra el número.
  const { locations } = useLocations();
  const { user } = useSession();

  const hasFilters = Boolean(filters.kind || filters.ingredient);
  // Sin ninguna orden registrada no hay nada que filtrar: solo se muestra el aviso.
  const noOrdersAtAll = fetchState.status === "success" && total === 0 && !filters.kind && !ingredient.trim();

  // Telemetría: qué filtros se usan (el del ingrediente es texto: solo su longitud), con el total de la API.
  useListFilterTelemetry("order_history", { kind: filters.kind, ingredient }, apiTotal, ["ingredient"]);

  function updateFilter<K extends keyof Filters>(key: K, value: Filters[K]) {
    setFilters((prev) => ({ ...prev, [key]: value }));
  }

  return (
    <div className="flex flex-col gap-4">
      {!noOrdersAtAll && (
        <OrderFilters
          filters={filters}
          onChange={updateFilter}
          onClear={() => setFilters(NO_ORDER_FILTERS)}
          hasFilters={hasFilters}
        />
      )}

      {fetchState.status === "loading" && <LoadingMessage>Cargando el historial...</LoadingMessage>}

      {fetchState.status === "error" && <RetryableError onRetry={reload}>{fetchState.message}</RetryableError>}

      {fetchState.status === "success" &&
        (noOrdersAtAll ? (
          <EmptyMessage>Todavía no hay órdenes registradas.</EmptyMessage>
        ) : (
          <>
            <p className="text-sm text-black" aria-live="polite">
              {total === 1 ? "1 orden" : `${total} órdenes`}
              {counts && `: ${counts.entries} entradas y ${counts.exits} salidas`}
              {hasFilters && " con los filtros aplicados"}.
            </p>
            {total === 0 ? (
              <EmptyMessage>Ninguna orden coincide con los filtros.</EmptyMessage>
            ) : (
              <>
                <OrderHistory orders={orders} currentUserId={user?.id ?? null} locations={locations} />
                <ShowMoreButton
                  visible={orders.length}
                  total={total}
                  nextCount={nextCount}
                  onShowMore={loadMore}
                  loading={moreState.status === "loading"}
                />
                {moreState.status === "error" && (
                  <RetryableError onRetry={loadMore}>{moreState.message}</RetryableError>
                )}
              </>
            )}
          </>
        ))}
    </div>
  );
}
