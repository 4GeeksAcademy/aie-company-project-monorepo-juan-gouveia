import { useState } from "react";
import { track } from "@/lib/telemetry";
import type { ListId } from "@/lib/telemetry/navigation";

// Filas que se añaden en cada "Mostrar más".
export const SHOW_MORE_STEP = 50;

// Pinta una lista larga por partes: las primeras `step` filas y `step` más en cada `showMore()`.
// Con miles de filas (21 000 órdenes), pintarlas todas de golpe bloquea el navegador varios segundos;
// los datos ya están cargados, lo que se difiere es el render. El gestor de incidencias ya no lo usa:
// pide cada página a la API (`useIncidents`) y solo comparte `trackPageExtended`.
//
// `resetKey` decide cuándo volver al principio: cuando cambia (otros filtros = otra lista), se vuelve
// a `step` filas. No depende de los datos a propósito: un cambio de estado en una fila sustituye la
// lista entera y no debe plegarla ni hacer perder la posición.
// Telemetría (`list_page_extended`, plan §5.3): con `telemetry`, cada "Mostrar más" emite hasta dónde
// llega la lista, cuántas filas tiene y si hay filtros aplicados.
export interface ShowMoreTelemetry {
  listId: ListId;
  filtersActive: boolean;
}

// `list_page_extended`: hasta dónde llegará la lista tras el clic y cuántas filas tiene en total. Lo
// usan este hook (filas ya cargadas) y el gestor de incidencias (páginas pedidas a la API).
export function trackPageExtended(telemetry: ShowMoreTelemetry, visibleRows: number, totalRows: number) {
  if (totalRows <= 0) return;
  track("list_page_extended", {
    list_id: telemetry.listId,
    visible_rows: Math.min(visibleRows, totalRows),
    total_rows: totalRows,
    filters_active: telemetry.filtersActive,
  });
}

export function useShowMore(total: number, resetKey: string, step = SHOW_MORE_STEP, telemetry?: ShowMoreTelemetry) {
  const [state, setState] = useState({ key: resetKey, count: step });

  // Ajuste del estado durante el render cuando cambia la clave (patrón recomendado por React en vez
  // de un efecto, que pintaría primero la lista larga y luego la recortaría).
  if (state.key !== resetKey) {
    setState({ key: resetKey, count: step });
  }
  const count = state.key === resetKey ? state.count : step;
  const visible = Math.min(count, total);

  return {
    visible,
    hasMore: visible < total,
    // Cuántas filas añadirá el siguiente clic (menos de `step` al final de la lista).
    nextCount: Math.min(step, total - visible),
    showMore: () => {
      if (telemetry) trackPageExtended(telemetry, visible + step, total);
      setState((prev) => ({ key: prev.key, count: prev.count + step }));
    },
  };
}
