// Reenvío del intermediario con la sesión en cookie (PR 7a, lib/bff/proxy.ts).

import { proxyAndStartSession, proxyToApi } from "@/lib/bff/proxy";
import { SESSION_COOKIE } from "@/lib/bff/session";

const API = "http://api.test/api/v1";
const fetchMock = jest.fn();

beforeEach(() => {
  process.env.API_BASE_URL = API;
  fetchMock.mockReset();
  global.fetch = fetchMock;
  jest.spyOn(console, "error").mockImplementation(() => {});
  jest.spyOn(console, "warn").mockImplementation(() => {});
});

afterEach(() => {
  jest.restoreAllMocks();
});

function jwt(claims: Record<string, unknown>): string {
  const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${encode({ alg: "HS256" })}.${encode(claims)}.firma`;
}

const target = (base: string) => `${base}/suppliers`;

function sentHeaders(): Headers {
  return fetchMock.mock.calls[0][1].headers as Headers;
}

describe("proxyToApi", () => {
  it("envía a la API el token de la cookie", async () => {
    fetchMock.mockResolvedValue(new Response("[]", { status: 200 }));
    const req = new Request("http://localhost:3001/api/suppliers", {
      headers: { cookie: `${SESSION_COOKIE}=tok.en.cookie` },
    });
    await proxyToApi(req, target, "GET /suppliers");
    expect(fetchMock.mock.calls[0][0]).toBe(`${API}/suppliers`);
    expect(sentHeaders().get("authorization")).toBe("Bearer tok.en.cookie");
  });

  it("con cookie, el Authorization del navegador no cuenta", async () => {
    fetchMock.mockResolvedValue(new Response("[]", { status: 200 }));
    const req = new Request("http://localhost:3001/api/suppliers", {
      headers: { cookie: `${SESSION_COOKIE}=de.la.cookie`, authorization: "Bearer de.local.storage" },
    });
    await proxyToApi(req, target, "GET /suppliers");
    expect(sentHeaders().get("authorization")).toBe("Bearer de.la.cookie");
  });

  it("ignora el Authorization que envíe el navegador", async () => {
    fetchMock.mockResolvedValue(new Response("[]", { status: 200 }));
    const req = new Request("http://localhost:3001/api/suppliers", {
      headers: { authorization: "Bearer inyectado.por.un.script" },
    });
    await proxyToApi(req, target, "GET /suppliers");
    expect(sentHeaders().get("authorization")).toBeNull();
  });

  it("no reenvía las cookies a la API", async () => {
    fetchMock.mockResolvedValue(new Response("[]", { status: 200 }));
    const req = new Request("http://localhost:3001/api/suppliers", {
      headers: { cookie: `${SESSION_COOKIE}=tok; otra=1` },
    });
    await proxyToApi(req, target, "GET /suppliers");
    expect(sentHeaders().get("cookie")).toBeNull();
  });

  it("rechaza con 403 una escritura de otro sitio sin llamar a la API", async () => {
    const req = new Request("http://localhost:3001/api/suppliers", {
      method: "POST",
      headers: { host: "localhost:3001", origin: "https://otro.example", cookie: `${SESSION_COOKIE}=tok` },
      body: "{}",
    });
    const res = await proxyToApi(req, target, "POST /suppliers");
    expect(res.status).toBe(403);
    expect((await res.json()).error.code).toBe("cross_site_request");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("deja pasar una escritura del propio backoffice", async () => {
    fetchMock.mockResolvedValue(new Response("{}", { status: 201 }));
    const req = new Request("http://localhost:3001/api/suppliers", {
      method: "POST",
      headers: { host: "localhost:3001", origin: "http://localhost:3001" },
      body: "{}",
    });
    expect((await proxyToApi(req, target, "POST /suppliers")).status).toBe(201);
  });
});

describe("proxyAndStartSession", () => {
  const login = (base: string) => `${base}/auth/login`;

  function loginRequest(): Request {
    return new Request("http://localhost:3001/api/auth/login", {
      method: "POST",
      headers: { host: "localhost:3001", origin: "http://localhost:3001", "content-type": "application/json" },
      body: JSON.stringify({ email: "a@b.co", password: "x" }),
    });
  }

  it("guarda el token de la respuesta en la cookie httpOnly", async () => {
    const exp = Math.floor(Date.now() / 1000) + 3600;
    const token = jwt({ sub: "u1", iat: 1_700_000_000, exp });
    fetchMock.mockResolvedValue(
      Response.json({ access_token: token, token_type: "bearer" }, { headers: { "x-request-id": "r1" } }),
    );
    const res = await proxyAndStartSession(loginRequest(), login, "POST /auth/login");
    expect(res.status).toBe(200);
    const cookie = res.headers.get("set-cookie") ?? "";
    expect(cookie.startsWith(`${SESSION_COOKIE}=${token};`)).toBe(true);
    expect(cookie).toContain("HttpOnly");
    expect(res.headers.get("x-request-id")).toBe("r1");
    // Al navegador no le llega el token: solo sus datos públicos.
    const body = await res.json();
    expect(body).toEqual({
      token_type: "bearer",
      session: { user_id: "u1", issued_at: 1_700_000_000, expires_at: exp },
    });
    expect(JSON.stringify(body)).not.toContain(token);
  });

  it("deja pasar los errores de la API sin crear sesión", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ error: { code: "invalid_credentials", message: "No" } }, { status: 401 }),
    );
    const res = await proxyAndStartSession(loginRequest(), login, "POST /auth/login");
    expect(res.status).toBe(401);
    expect(res.headers.get("set-cookie")).toBeNull();
    expect((await res.json()).error.code).toBe("invalid_credentials");
  });

  it("responde 502 si el token no trae sub", async () => {
    fetchMock.mockResolvedValue(Response.json({ access_token: jwt({ exp: 1 }), token_type: "bearer" }));
    const res = await proxyAndStartSession(loginRequest(), login, "POST /auth/login");
    expect(res.status).toBe(502);
    expect(res.headers.get("set-cookie")).toBeNull();
  });

  it("responde 502 si la respuesta correcta no trae token", async () => {
    fetchMock.mockResolvedValue(Response.json({ message: "ok" }));
    const res = await proxyAndStartSession(loginRequest(), login, "POST /auth/login");
    expect(res.status).toBe(502);
    expect(res.headers.get("set-cookie")).toBeNull();
  });

  it("responde 502 si la API no está disponible", async () => {
    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    const res = await proxyAndStartSession(loginRequest(), login, "POST /auth/login");
    expect(res.status).toBe(502);
    expect((await res.json()).error.code).toBe("api_unavailable");
  });
});
