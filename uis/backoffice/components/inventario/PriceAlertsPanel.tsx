"use client";

import { useState } from "react";
import EmptyMessage from "@/components/EmptyMessage";
import ErrorMessage from "@/components/ErrorMessage";
import LoadingMessage from "@/components/LoadingMessage";
import RetryableError from "@/components/RetryableError";
import PriceAlertFilters from "@/components/inventario/PriceAlertFilters";
import ProductPriceAlertList from "@/components/inventario/ProductPriceAlertList";
import { useLocations } from "@/hooks/useLocations";
import { usePriceAlerts } from "@/hooks/usePriceAlerts";
import {
  alertCountText,
  DEFAULT_PRICE_ALERT_FILTERS,
  DIRECTION_OPTIONS,
  PRICE_ALERTS_READERS_ONLY_MESSAGE,
  type PriceAlertFilters as Filters,
} from "@/lib/inventory-price-alerts";

// Qué se lista con cada sentido, para el resumen y el mensaje vacío.
const DIRECTION_NOUN: Record<Filters["direction"], string> = {
  up: "subidas",
  down: "bajadas",
  all: "subidas o bajadas",
};

// Alertas de precio para Compras (D3): los filtros, un resumen y una fila por ingrediente.
export default function PriceAlertsPanel() {
  const [filters, setFilters] = useState<Filters>(DEFAULT_PRICE_ALERT_FILTERS);
  const { fetchState, reload } = usePriceAlerts(filters);
  // Solo para los nombres de los locales: si el catálogo no carga, se muestra el número.
  const { locations } = useLocations();

  const changed =
    filters.days !== DEFAULT_PRICE_ALERT_FILTERS.days ||
    filters.country !== DEFAULT_PRICE_ALERT_FILTERS.country ||
    filters.direction !== DEFAULT_PRICE_ALERT_FILTERS.direction;
  const period = `los últimos ${filters.days} días`;

  if (fetchState.status === "error" && fetchState.message === PRICE_ALERTS_READERS_ONLY_MESSAGE) {
    return <ErrorMessage>{PRICE_ALERTS_READERS_ONLY_MESSAGE}</ErrorMessage>;
  }

  return (
    <div className="flex flex-col gap-4">
      <PriceAlertFilters
        filters={filters}
        onChange={setFilters}
        onReset={() => setFilters(DEFAULT_PRICE_ALERT_FILTERS)}
        changed={changed}
      />

      {fetchState.status === "loading" && <LoadingMessage>Cargando las alertas de precio...</LoadingMessage>}

      {fetchState.status === "error" && <RetryableError onRetry={reload}>{fetchState.message}</RetryableError>}

      {fetchState.status === "success" &&
        (fetchState.data.length === 0 ? (
          <EmptyMessage>
            Ninguna alerta de precio ({DIRECTION_NOUN[filters.direction]}) en {period}.
          </EmptyMessage>
        ) : (
          <>
            <p className="text-sm text-black" aria-live="polite">
              {alertCountText(fetchState.data.reduce((sum, product) => sum + product.alerts.length, 0))} en{" "}
              {fetchState.data.length === 1 ? "1 ingrediente" : `${fetchState.data.length} ingredientes`} en {period}
              {" "}({DIRECTION_OPTIONS[filters.direction].toLowerCase()}). Abre un ingrediente para ver sus alertas una a
              una.
            </p>
            <ProductPriceAlertList products={fetchState.data} locations={locations} />
          </>
        ))}
    </div>
  );
}
