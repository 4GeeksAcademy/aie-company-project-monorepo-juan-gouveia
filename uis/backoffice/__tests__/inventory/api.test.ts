// Capa de integración del inventario (lib/inventory.ts, decisión F1): cada llamada va al
// intermediario con su método y su cuerpo, sin `Authorization` (el token va en la cookie, PR 7a), y los errores de la
// API llegan como ApiError con el mensaje en español. `fetch` está simulado: no hay red.
import { ApiError } from "@/lib/api-client";
import {
  attemptDirectStockEdit,
  createEntry,
  createExit,
  getIngredient,
  listIngredientEntries,
  listIngredients,
  listOrders,
  resetMinimum,
  setMinimum,
} from "@/lib/inventory";

jest.mock("@/lib/auth/session", () => ({
  getSessionClaims: () => null,
  endServerSession: jest.fn(),
  forgetSession: jest.fn(),
}));

const fetchMock = jest.fn();

beforeEach(() => {
  fetchMock.mockReset();
  global.fetch = fetchMock as unknown as typeof fetch;
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function lastRequest(): { url: string; method: string; headers: Headers; body: unknown } {
  const [url, init] = fetchMock.mock.calls.at(-1) as [string, RequestInit];
  return {
    url,
    method: init.method ?? "GET",
    headers: new Headers(init.headers),
    body: init.body ? JSON.parse(init.body as string) : undefined,
  };
}

const INGREDIENT = {
  id: 1,
  name: "Falda de ternera",
  sku: "BRS-BEEF-001",
  unit: "kg",
  category: "meat",
  country: "CO",
  current_stock: 52,
};

describe("lecturas", () => {
  it("listIngredients pide GET /api/inventory/products sin el token (va en la cookie)", async () => {
    fetchMock.mockResolvedValue(jsonResponse([INGREDIENT]));

    await expect(listIngredients()).resolves.toEqual([INGREDIENT]);
    const request = lastRequest();
    expect([request.method, request.url]).toEqual(["GET", "/api/inventory/products"]);
    expect(request.headers.get("Authorization")).toBeNull();
  });

  it("listIngredients con país añade el filtro ?country=", async () => {
    fetchMock.mockResolvedValue(jsonResponse([]));

    await listIngredients("US");
    expect(lastRequest().url).toBe("/api/inventory/products?country=US");
  });

  it("getIngredient pide el ingrediente por su id", async () => {
    fetchMock.mockResolvedValue(jsonResponse(INGREDIENT));

    await expect(getIngredient(1)).resolves.toMatchObject({ current_stock: 52 });
    expect(lastRequest().url).toBe("/api/inventory/products/1");
  });

  it("con local, las dos lecturas piden el stock de ese local (PR 5)", async () => {
    fetchMock.mockImplementation(async () => jsonResponse([]));

    await listIngredients(undefined, 2);
    expect(lastRequest().url).toBe("/api/inventory/products?location_id=2");
    await listIngredients("CO", 2);
    expect(lastRequest().url).toBe("/api/inventory/products?country=CO&location_id=2");
    await getIngredient(1, 10);
    expect(lastRequest().url).toBe("/api/inventory/products/1?location_id=10");
    await listIngredients(undefined, null);
    expect(lastRequest().url).toBe("/api/inventory/products");
  });

  it("listOrders sin parámetros pide GET /api/inventory/orders (todas) y lee el total", async () => {
    const response = jsonResponse({ inbound: [], outbound: [] });
    response.headers.set("X-Total-Count", "0");
    fetchMock.mockResolvedValue(response);

    await expect(listOrders()).resolves.toEqual({ orders: { inbound: [], outbound: [] }, total: 0 });
    expect(lastRequest().url).toBe("/api/inventory/orders");
    expect(lastRequest().headers.get("Authorization")).toBeNull();
  });

  it("listOrders envía los filtros y la página, sin texto en blanco ni offset 0", async () => {
    fetchMock.mockImplementation(async () => {
      const response = jsonResponse({ inbound: [], outbound: [] });
      response.headers.set("X-Total-Count", "321");
      return response;
    });

    await expect(listOrders({ type: "outbound", q: " plátano ", limit: 50, offset: 100 })).resolves.toMatchObject({ total: 321 });
    const url = new URL(lastRequest().url, "http://backoffice.test");
    expect(Object.fromEntries(url.searchParams)).toEqual({ type: "outbound", q: "plátano", limit: "50", offset: "100" });

    await listOrders({ q: "   ", limit: 50, offset: 0 });
    expect(lastRequest().url).toBe("/api/inventory/orders?limit=50");
  });

  it("listOrders sin X-Total-Count toma lo recibido como el final", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ inbound: [{ id: 1 }], outbound: [{ id: 1 }, { id: 2 }] }));

    await expect(listOrders({ limit: 50, offset: 50 })).resolves.toMatchObject({ total: 53 });
  });

  it("listIngredientEntries pide solo las entradas del ingrediente, sin página", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ inbound: [{ id: 4 }], outbound: [] }));

    await expect(listIngredientEntries(7)).resolves.toEqual([{ id: 4 }]);
    expect(lastRequest().url).toBe("/api/inventory/orders?type=inbound&ingredient_id=7");
  });
});

describe("escrituras", () => {
  it("createEntry envía POST /api/inventory/orders/inbound en JSON, sin user_uuid", async () => {
    const input = { ingredient_id: 1, quantity: 50, supplier_name: "Carnes del Valle S.A.", unit_cost: 38500, location_id: 1 };
    fetchMock.mockResolvedValue(jsonResponse({ id: 5, ...input }, 201));

    await createEntry(input);
    const request = lastRequest();
    expect([request.method, request.url]).toEqual(["POST", "/api/inventory/orders/inbound"]);
    expect(request.headers.get("Content-Type")).toBe("application/json");
    expect(request.headers.get("Authorization")).toBeNull();
    expect(request.body).toEqual(input);
  });

  it("createExit envía POST /api/inventory/orders/outbound con el motivo", async () => {
    const input = { ingredient_id: 1, quantity: 3, reason: "waste" as const, waste_reason: "expired" as const, location_id: 2 };
    fetchMock.mockResolvedValue(jsonResponse({ id: 9, ...input }, 201));

    await createExit(input);
    expect(lastRequest()).toMatchObject({ method: "POST", url: "/api/inventory/orders/outbound", body: input });
  });
});

describe("ajuste directo del stock (Ajustar stock)", () => {
  it("attemptDirectStockEdit envía el PATCH real con current_stock y devuelve el rechazo de la API", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ error: { code: "http_405", message: "El método PATCH no está permitido en esta ruta." } }, 405)
    );

    const error = await attemptDirectStockEdit(1, 60).catch((err: unknown) => err);

    expect(lastRequest()).toMatchObject({ method: "PATCH", url: "/api/inventory/products/1", body: { current_stock: 60 } });
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 405, code: "http_405" });
  });
});

describe("errores de la API", () => {
  it("el 400 de stock insuficiente llega como ApiError con el mensaje de la API", async () => {
    const message = "Stock insuficiente para el ingrediente 'Falda de ternera'. Disponible: 52, solicitado: 60.";
    fetchMock.mockResolvedValue(jsonResponse({ error: { code: "insufficient_stock", message } }, 400));

    const error = await createExit({ ingredient_id: 1, quantity: 60, reason: "consumption", location_id: 1 }).catch(
      (err: unknown) => err
    );
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 400, code: "insufficient_stock", message });
  });

  it("un 422 conserva el detalle por campo", async () => {
    const details = [{ field: "location_id", message: "Debe ser menor o igual que 14." }];
    fetchMock.mockResolvedValue(
      jsonResponse({ error: { code: "invalid_request", message: "La petición no es válida.", details } }, 422)
    );

    await expect(
      createEntry({ ingredient_id: 1, quantity: 1, supplier_name: "X", unit_cost: 1, location_id: 15 })
    ).rejects.toMatchObject({ status: 422, details });
  });

  it("un 500 sin mensaje propio se muestra con un texto legible, nunca técnico", async () => {
    fetchMock.mockResolvedValue(new Response("Internal Server Error", { status: 500 }));

    await expect(listIngredients()).rejects.toMatchObject({
      status: 500,
      message: expect.stringMatching(/^El servidor tuvo un problema/),
    });
  });

  it("si la red falla, el error es legible", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(listOrders()).rejects.toMatchObject({ status: 0, code: "network_error" });
  });
});

describe("mínimos por local (PR 5, D5)", () => {
  const LOCATION = { location_id: 1, stock: 35, min_quantity: 60, min_source: "configured" };

  it("setMinimum hace PUT con el mínimo y devuelve el stock del local", async () => {
    fetchMock.mockResolvedValue(jsonResponse(LOCATION));

    await expect(setMinimum(1, 1, 60)).resolves.toEqual(LOCATION);
    const request = lastRequest();
    expect([request.method, request.url, request.body]).toEqual([
      "PUT",
      "/api/inventory/products/1/minimums/1",
      { min_quantity: 60 },
    ]);
    expect(request.headers.get("Content-Type")).toBe("application/json");
  });

  it("resetMinimum hace DELETE sobre la misma ruta, sin cuerpo", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ ...LOCATION, min_quantity: 40, min_source: "unit" }));

    await expect(resetMinimum(1, 1)).resolves.toMatchObject({ min_source: "unit" });
    expect([lastRequest().method, lastRequest().url, lastRequest().body]).toEqual([
      "DELETE",
      "/api/inventory/products/1/minimums/1",
      undefined,
    ]);
  });

  it("el 403 de otro local llega con el mensaje de la API", async () => {
    const message = "Tu cuenta solo puede trabajar con el local 2.";
    fetchMock.mockResolvedValue(jsonResponse({ error: { code: "location_not_allowed", message } }, 403));

    const error = await setMinimum(1, 1, 60).catch((e) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 403, code: "location_not_allowed", message });
  });
});
