// Listado paginado del gestor (lib/gestor-incidencias/api.ts): cada página va al intermediario con los
// filtros, `limit` y `offset`, y el total sale de X-Total-Count. `fetch` está simulado: no hay red.
import { apiJsonWithTotal } from "@/lib/api-client";
import { INCIDENT_PAGE_SIZE, listIncidents } from "@/lib/gestor-incidencias/api";
import type { IncidentFilters } from "@/types/incident-manager";

jest.mock("@/lib/auth/session", () => ({
  getSessionClaims: () => null,
  endServerSession: jest.fn(),
  forgetSession: jest.fn(),
}));

const fetchMock = jest.fn();
const NO_FILTERS: IncidentFilters = { status: "", origin: "", branch: "" };

beforeEach(() => {
  fetchMock.mockReset();
  global.fetch = fetchMock as unknown as typeof fetch;
});

function listResponse(body: unknown[], total?: string): Response {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (total !== undefined) headers["X-Total-Count"] = total;
  return new Response(JSON.stringify(body), { status: 200, headers });
}

function lastUrl(): URL {
  const [url] = fetchMock.mock.calls.at(-1) as [string];
  return new URL(url, "http://backoffice.test");
}

describe("listIncidents", () => {
  test("pide la primera página de 50 sin filtros vacíos y devuelve el total de la cabecera", async () => {
    fetchMock.mockResolvedValue(listResponse([{ id: 1 }], "120"));

    await expect(listIncidents(NO_FILTERS)).resolves.toEqual({ items: [{ id: 1 }], total: 120 });
    const url = lastUrl();
    expect(url.pathname).toBe("/api/incidents");
    expect(Object.fromEntries(url.searchParams)).toEqual({ limit: String(INCIDENT_PAGE_SIZE), offset: "0" });
  });

  test("envía los filtros elegidos junto con el offset de la página", async () => {
    fetchMock.mockResolvedValue(listResponse([], "3"));

    await listIncidents({ status: "open", origin: "", branch: "central" }, { offset: 50 });
    expect(Object.fromEntries(lastUrl().searchParams)).toEqual({
      status: "open",
      branch: "central",
      limit: "50",
      offset: "50",
    });
  });

  test("sin X-Total-Count, lo recibido es el final de la lista", async () => {
    fetchMock.mockResolvedValue(listResponse([{ id: 2 }, { id: 1 }]));

    await expect(listIncidents(NO_FILTERS, { offset: 50 })).resolves.toMatchObject({ total: 52 });
  });
});

describe("apiJsonWithTotal", () => {
  test.each([
    ["7", 7],
    ["0", 0],
    [" 12 ", 12],
    ["", null],
    ["-1", null],
    ["3.5", null],
    ["muchas", null],
  ])("la cabecera %p da el total %p", async (header, expected) => {
    fetchMock.mockResolvedValue(listResponse([], header));

    await expect(apiJsonWithTotal("/incidents", { fallback: "x" })).resolves.toEqual({ data: [], total: expected });
  });
});
