/**
 * @jest-environment jsdom
 */
// Historial paginado (hooks/useOrders.ts): la primera página con el desglose de entradas y salidas,
// "Mostrar más" con la página siguiente de la API, su error con reintento y las respuestas que llegan
// tarde. La API y la telemetría están simuladas.
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { useOrders } from "@/hooks/useOrders";
import { ApiError } from "@/lib/api-client";
import { listOrders } from "@/lib/inventory";
import type { OrderFilters } from "@/lib/inventory-orders";
import { track } from "@/lib/telemetry";
import type { IngredientEntry, IngredientExit, OrdersPage, OrdersQuery } from "@/types/inventory";

jest.mock("@/lib/inventory", () => ({ ORDERS_PAGE_SIZE: 50, listOrders: jest.fn() }));
jest.mock("@/lib/telemetry", () => ({ track: jest.fn() }));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const listMock = listOrders as jest.MockedFunction<typeof listOrders>;
const trackMock = track as jest.MockedFunction<typeof track>;

const PROJECTION = { ingredient_id: 1, ingredient_name: "Falda de ternera", ingredient_sku: "BRS-BEEF-001", ingredient_unit: "kg" as const };

function entry(id: number): IngredientEntry {
  const created_at = new Date(Date.UTC(2026, 10, 1) + id * 60_000).toISOString();
  return { id, ...PROJECTION, quantity: 10, location_id: 1, created_at, user_uuid: "u", supplier_name: "Carnes", unit_cost: 1 };
}

function exit(id: number): IngredientExit {
  const created_at = new Date(Date.UTC(2026, 10, 1) + id * 60_000 + 30_000).toISOString();
  return { id, ...PROJECTION, quantity: 1, location_id: 1, created_at, user_uuid: "u", reason: "consumption", waste_reason: null };
}

// Página de entradas con ids de `from` a `to`, la más reciente primero.
function entriesPage(from: number, to: number, total: number): OrdersPage {
  const inbound = Array.from({ length: from - to + 1 }, (_, index) => entry(from - index));
  return { orders: { inbound, outbound: [] }, total };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

// Responde según la petición: el total de entradas (limit=1) o una página.
function respond(pages: (query: OrdersQuery) => OrdersPage | Promise<OrdersPage>, inboundTotal: number | Error = 0) {
  listMock.mockImplementation(async (query: OrdersQuery = {}) => {
    if (query.limit === 1) {
      if (inboundTotal instanceof Error) throw inboundTotal;
      return { orders: { inbound: [], outbound: [] }, total: inboundTotal };
    }
    return pages(query);
  });
}

type HookResult = ReturnType<typeof useOrders>;
let root: Root;

beforeEach(() => {
  listMock.mockReset();
  trackMock.mockReset();
  root = createRoot(document.createElement("div"));
});

afterEach(() => {
  act(() => root.unmount());
});

async function mount(filters: OrderFilters = { kind: "", ingredient: "" }) {
  const result: { current: HookResult | null } = { current: null };
  function Probe(props: { filters: OrderFilters }) {
    result.current = useOrders(props.filters);
    return null;
  }
  const render = (next: OrderFilters) => act(async () => root.render(createElement(Probe, { filters: next })));
  await render(filters);
  return { result: result as { current: HookResult }, rerender: render };
}

const keys = (result: { current: HookResult }) => result.current.orders.map((row) => row.key);

describe("useOrders", () => {
  test("pide la primera página y el total de entradas para el desglose", async () => {
    respond(() => ({ orders: { inbound: [entry(2)], outbound: [exit(2)] }, total: 120 }), 70);
    const { result } = await mount({ kind: "", ingredient: "plátano" });

    expect(listMock).toHaveBeenCalledWith({ q: "plátano", limit: 50 });
    expect(listMock).toHaveBeenCalledWith({ q: "plátano", type: "inbound", limit: 1 });
    expect(keys(result)).toEqual(["exit-2", "entry-2"]);
    expect(result.current).toMatchObject({ total: 120, apiTotal: 120, counts: { entries: 70, exits: 50 }, nextCount: 50 });
  });

  test("con filtro de tipo no pide el desglose", async () => {
    respond(() => entriesPage(3, 1, 3));
    const { result } = await mount({ kind: "entry", ingredient: "" });

    expect(listMock).toHaveBeenCalledTimes(1);
    expect(listMock).toHaveBeenCalledWith({ type: "inbound", limit: 50 });
    expect(result.current.counts).toEqual({ entries: 3, exits: 0 });
  });

  test("si falla el total de entradas, el historial se muestra sin desglose", async () => {
    respond(() => entriesPage(3, 1, 3), new ApiError("Falló.", 502, "api_unavailable"));
    const { result } = await mount();

    expect(result.current.fetchState.status).toBe("success");
    expect(result.current.orders).toHaveLength(3);
    expect(result.current.counts).toBeNull();
  });

  test("Mostrar más pide desde las filas cargadas, añade sin repetidas y emite list_page_extended", async () => {
    respond((query) => (query.offset ? entriesPage(71, 22, 121) : entriesPage(120, 71, 120)), 120);
    const { result } = await mount();

    await act(async () => result.current.loadMore());

    expect(listMock).toHaveBeenLastCalledWith({ limit: 50, offset: 50 });
    // La entrada 71 llegó repetida (se registró una orden entre las dos páginas): se descarta.
    expect(result.current.orders).toHaveLength(99);
    expect(keys(result).slice(48, 51)).toEqual(["entry-72", "entry-71", "entry-70"]);
    expect(result.current.total).toBe(121);
    expect(trackMock).toHaveBeenCalledWith("list_page_extended", {
      list_id: "order_history",
      visible_rows: 100,
      total_rows: 120,
      filters_active: false,
    });
  });

  test("un error de la página siguiente se muestra aparte y se puede reintentar", async () => {
    let fail = true;
    respond((query) => {
      if (!query.offset) return entriesPage(120, 71, 120);
      if (fail) throw new ApiError("La API no responde.", 502, "api_unavailable");
      return entriesPage(70, 21, 120);
    }, 120);
    const { result } = await mount();

    await act(async () => result.current.loadMore());
    expect(result.current.moreState).toMatchObject({ status: "error", message: "La API no responde." });
    expect(result.current.orders).toHaveLength(50);

    fail = false;
    await act(async () => result.current.loadMore());
    expect(result.current.moreState.status).toBe("idle");
    expect(result.current.orders).toHaveLength(100);
  });

  test("descarta la página que llega después de cambiar un filtro", async () => {
    const late = deferred<OrdersPage>();
    respond((query) => {
      if (query.type === "outbound") return { orders: { inbound: [], outbound: [exit(9)] }, total: 1 };
      return query.offset ? late.promise : entriesPage(120, 71, 120);
    }, 120);
    const { result, rerender } = await mount();
    act(() => void result.current.loadMore());
    expect(result.current.moreState.status).toBe("loading");

    await rerender({ kind: "exit", ingredient: "" });
    await act(async () => late.resolve(entriesPage(70, 21, 120)));

    expect(keys(result)).toEqual(["exit-9"]);
    expect(result.current.moreState.status).toBe("idle");
  });

  test("no ofrece más páginas cuando todo está cargado", async () => {
    respond(() => entriesPage(3, 1, 3), 3);
    const { result } = await mount();

    expect(result.current.nextCount).toBe(0);
    await act(async () => result.current.loadMore());
    expect(listMock).toHaveBeenCalledTimes(2);
    expect(trackMock).not.toHaveBeenCalled();
  });
});
