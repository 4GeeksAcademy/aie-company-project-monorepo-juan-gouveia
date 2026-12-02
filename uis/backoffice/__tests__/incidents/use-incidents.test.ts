/**
 * @jest-environment jsdom
 */
// Listado paginado del gestor (hooks/useIncidents.ts): la primera página al montar o al cambiar un
// filtro, "Mostrar más" con la página siguiente de la API, su error con reintento, las respuestas
// que llegan tarde y el `offset` tras un cambio de estado. La API y la telemetría están simuladas.
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { useIncidents } from "@/hooks/useIncidents";
import { ApiError } from "@/lib/api-client";
import { listIncidents, updateIncidentStatus } from "@/lib/gestor-incidencias/api";
import { track } from "@/lib/telemetry";
import type { IncidentListItem, IncidentPage, IncidentStatus } from "@/types/incident-manager";

jest.mock("@/lib/gestor-incidencias/api", () => ({
  INCIDENT_PAGE_SIZE: 50,
  listIncidents: jest.fn(),
  updateIncidentStatus: jest.fn(),
}));
jest.mock("@/lib/telemetry", () => ({ track: jest.fn() }));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const listMock = listIncidents as jest.MockedFunction<typeof listIncidents>;
const updateMock = updateIncidentStatus as jest.MockedFunction<typeof updateIncidentStatus>;
const trackMock = track as jest.MockedFunction<typeof track>;

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function incident(id: number, status: IncidentStatus = "open"): IncidentListItem {
  return {
    id,
    title: `Incidencia ${id}`,
    description: "Descripción",
    category: "other",
    status,
    origin: "internal",
    branch: "central",
    created_at: "2026-12-01T10:00:00+00:00",
    updated_at: "2026-12-01T10:00:00+00:00",
  };
}

// Incidencias de `from` a `to` (ids descendentes, la más reciente primero).
function range(from: number, to: number): IncidentListItem[] {
  return Array.from({ length: from - to + 1 }, (_, index) => incident(from - index));
}

type HookResult = ReturnType<typeof useIncidents>;
let root: Root;

beforeEach(() => {
  listMock.mockReset();
  updateMock.mockReset();
  trackMock.mockReset();
  root = createRoot(document.createElement("div"));
});

afterEach(() => {
  act(() => root.unmount());
});

async function mount(firstPage: IncidentPage) {
  listMock.mockResolvedValueOnce(firstPage);
  const result: { current: HookResult | null } = { current: null };
  function Probe() {
    result.current = useIncidents();
    return null;
  }
  await act(async () => root.render(createElement(Probe)));
  return result as { current: HookResult };
}

const ids = (result: { current: HookResult }) => result.current.incidents.map((item) => item.id);

describe("useIncidents", () => {
  test("carga la primera página con el total de la API", async () => {
    const result = await mount({ items: range(120, 71), total: 120 });

    expect(listMock).toHaveBeenCalledWith({ status: "", origin: "", branch: "" });
    expect(result.current).toMatchObject({ total: 120, apiTotal: 120, nextCount: 50 });
    expect(result.current.incidents).toHaveLength(50);
  });

  test("Mostrar más pide la página siguiente, la añade y emite list_page_extended", async () => {
    const result = await mount({ items: range(120, 71), total: 120 });
    listMock.mockResolvedValueOnce({ items: range(70, 21), total: 120 });

    await act(async () => result.current.loadMore());

    expect(listMock).toHaveBeenLastCalledWith({ status: "", origin: "", branch: "" }, { offset: 50 });
    expect(result.current.incidents).toHaveLength(100);
    expect(result.current.nextCount).toBe(20);
    expect(trackMock).toHaveBeenCalledWith("list_page_extended", {
      list_id: "incident_manager",
      visible_rows: 100,
      total_rows: 120,
      filters_active: false,
    });
  });

  test("muestra la carga mientras llega la página e ignora otro clic", async () => {
    const result = await mount({ items: range(120, 71), total: 120 });
    const next = deferred<IncidentPage>();
    listMock.mockReturnValueOnce(next.promise);

    act(() => void result.current.loadMore());
    expect(result.current.moreState.status).toBe("loading");
    await act(async () => result.current.loadMore());
    expect(listMock).toHaveBeenCalledTimes(2);

    await act(async () => next.resolve({ items: range(70, 21), total: 120 }));
    expect(result.current.moreState.status).toBe("idle");
  });

  test("un error de la página siguiente se muestra aparte y se puede reintentar", async () => {
    const result = await mount({ items: range(120, 71), total: 120 });
    listMock.mockRejectedValueOnce(new ApiError("La API no responde.", 502, "api_unavailable"));

    await act(async () => result.current.loadMore());
    expect(result.current.moreState).toMatchObject({ status: "error", message: "La API no responde." });
    expect(result.current.incidents).toHaveLength(50);
    expect(result.current.fetchState.status).toBe("success");

    listMock.mockResolvedValueOnce({ items: range(70, 21), total: 120 });
    await act(async () => result.current.loadMore());
    expect(result.current.moreState.status).toBe("idle");
    expect(result.current.incidents).toHaveLength(100);
  });

  test("descarta la página que llega después de cambiar un filtro", async () => {
    const result = await mount({ items: range(120, 71), total: 120 });
    const late = deferred<IncidentPage>();
    listMock.mockReturnValueOnce(late.promise);
    act(() => void result.current.loadMore());

    listMock.mockResolvedValueOnce({ items: [incident(9, "resolved")], total: 1 });
    await act(async () => result.current.updateFilter("status", "resolved"));
    await act(async () => late.resolve({ items: range(70, 21), total: 120 }));

    expect(ids(result)).toEqual([9]);
    expect(result.current.moreState.status).toBe("idle");
  });

  test("no ofrece más páginas cuando todo está cargado", async () => {
    const result = await mount({ items: range(3, 1), total: 3 });

    expect(result.current.nextCount).toBe(0);
    await act(async () => result.current.loadMore());
    expect(listMock).toHaveBeenCalledTimes(1);
    expect(trackMock).not.toHaveBeenCalledWith("list_page_extended", expect.anything());
  });

  test("con filtro de estado, una incidencia que cambia de estado no hace saltar ninguna de la página siguiente", async () => {
    const result = await mount({ items: range(120, 71), total: 120 });
    listMock.mockResolvedValueOnce({ items: range(120, 71), total: 120 });
    await act(async () => result.current.updateFilter("status", "open"));
    updateMock.mockResolvedValueOnce(incident(100, "in_progress"));

    await act(async () => {
      await result.current.changeStatus(incident(100), "in_progress");
    });
    // El recuento no se mueve: la 100 sigue en pantalla y la API ya no la cuenta (antes subía a 121).
    expect(result.current.total).toBe(120);
    expect(result.current.apiTotal).toBe(119);
    // La API ya no cuenta la 100 entre las abiertas: 119, pero la lista sigue mostrando 120 filas.
    listMock.mockResolvedValueOnce({ items: range(70, 22), total: 119 });
    await act(async () => result.current.loadMore());

    expect(listMock).toHaveBeenLastCalledWith({ status: "open", origin: "", branch: "" }, { offset: 49 });
    expect(result.current.incidents).toHaveLength(99);
    expect(result.current.total).toBe(120);
  });

  test("con filtro de estado, si la API rechaza el cambio el recuento queda como estaba", async () => {
    const result = await mount({ items: range(120, 71), total: 120 });
    listMock.mockResolvedValueOnce({ items: range(120, 71), total: 120 });
    await act(async () => result.current.updateFilter("status", "open"));
    updateMock.mockRejectedValueOnce(new ApiError("Transición no válida.", 400, "invalid_transition"));

    await act(async () => {
      await result.current.changeStatus(incident(100), "in_progress");
    });

    expect(result.current.incidents.find((item) => item.id === 100)?.status).toBe("open");
    expect([result.current.total, result.current.apiTotal]).toEqual([120, 120]);
  });
});
