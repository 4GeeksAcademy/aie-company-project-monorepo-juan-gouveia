import { useCallback, useEffect, useRef, useState } from "react";
import { useAsyncData } from "@/hooks/useAsyncData";
import { toUserMessage } from "@/lib/error-message";
import { listOrders, ORDERS_PAGE_SIZE } from "@/lib/inventory";
import { track } from "@/lib/telemetry";
import { pageExtendedProperties } from "@/lib/telemetry/navigation";
import { appendRows, mergeOrders, splitCounts, toOrdersQuery, type OrderFilters, type OrderRow } from "@/lib/inventory-orders";

interface OrdersList {
  rows: OrderRow[];
  // Órdenes que cumplen los filtros (X-Total-Count).
  total: number;
  // Entradas que cumplen los filtros, sin filtro de tipo; null si no se pudo saber.
  inboundTotal: number | null;
}

// Estado de "Mostrar más", ligado a la carga (los filtros) con la que se pidió.
type MoreState =
  | { key: unknown; status: "idle" }
  | { key: unknown; status: "loading" }
  | { key: unknown; status: "error"; message: string };

// Historial de órdenes por páginas de 50 que pide a la API (GET /inventory/orders?type=&q=&limit=&offset=),
// entradas y salidas juntas, de la más reciente a la más antigua. Los filtros los aplica la API; el
// texto debe llegar ya con su retraso (useDebouncedValue), para no pedir una página por pulsación.
//
// Con cada cambio de filtro pide la primera página y, sin filtro de tipo, el total de entradas
// (`type=inbound&limit=1`, una fila) para el desglose "X entradas y Y salidas"; si esa petición
// falla, el historial se muestra igual, sin desglose. `reload` vuelve a pedirlo ("Reintentar").
export function useOrders({ kind, ingredient }: OrderFilters) {
  const load = useCallback(async (): Promise<OrdersList> => {
    const query = toOrdersQuery({ kind, ingredient });
    const [page, inboundTotal] = await Promise.all([
      listOrders({ ...query, limit: ORDERS_PAGE_SIZE }),
      kind
        ? Promise.resolve(null)
        : listOrders({ ...query, type: "inbound", limit: 1 }).then(
            (inbound) => inbound.total,
            () => null
          ),
    ]);
    return { rows: mergeOrders(page.orders), total: page.total, inboundTotal };
  }, [kind, ingredient]);
  const { state, reload, setData } = useAsyncData(load, "No se pudo cargar el historial de órdenes.");
  const [more, setMore] = useState<MoreState>({ key: load, status: "idle" });
  // Carga vigente, para que una página que llega tarde sepa si sigue siendo de esta lista.
  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  }, [load]);

  const list = state.status === "success" ? state.data : null;
  const rows = list?.rows ?? [];
  const total = list?.total ?? 0;
  const moreState: MoreState = more.key === load ? more : { key: load, status: "idle" };
  const filtersActive = Boolean(kind || ingredient.trim());

  // Pide la página siguiente y la añade. Telemetría: `list_page_extended` con el total de la API.
  async function loadMore() {
    if (!list || moreState.status === "loading" || rows.length >= total) return;
    const requested = load;
    const event = pageExtendedProperties("order_history", filtersActive, rows.length + ORDERS_PAGE_SIZE, total);
    if (event) track("list_page_extended", event);
    setMore({ key: requested, status: "loading" });
    try {
      const next = await listOrders({ ...toOrdersQuery({ kind, ingredient }), limit: ORDERS_PAGE_SIZE, offset: rows.length });
      if (loadRef.current !== requested) return;
      setData((prev) => ({ ...prev, rows: appendRows(prev.rows, mergeOrders(next.orders)), total: next.total }));
      setMore({ key: requested, status: "idle" });
    } catch (err) {
      if (loadRef.current !== requested) return;
      setMore({ key: requested, status: "error", message: toUserMessage(err, "No se pudieron cargar más órdenes.") });
    }
  }

  return {
    orders: rows,
    total,
    // null: sin desglose (falló el total de entradas).
    counts: list ? splitCounts(kind, total, list.inboundTotal) : null,
    // Órdenes de la API para estos filtros, para `list_filter_applied`.
    apiTotal: list?.total ?? null,
    nextCount: Math.max(0, Math.min(ORDERS_PAGE_SIZE, total - rows.length)),
    loadMore,
    moreState,
    fetchState: state,
    reload,
  };
}
