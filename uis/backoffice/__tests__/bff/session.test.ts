// Cookie de sesión del intermediario y defensa CSRF (PR 7a, lib/bff/session.ts).

import {
  clearedSessionCookie,
  isSameOriginWrite,
  readSessionToken,
  SESSION_COOKIE,
  sessionCookie,
  tokenExpiry,
} from "@/lib/bff/session";

function jwt(claims: Record<string, unknown>): string {
  const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${encode({ alg: "HS256", typ: "JWT" })}.${encode(claims)}.firma`;
}

function request(url: string, init: RequestInit = {}): Request {
  return new Request(url, init);
}

describe("readSessionToken", () => {
  it("lee la cookie de sesión entre otras", () => {
    const req = request("http://localhost:3001/api/auth/me", {
      headers: { cookie: `otra=1; ${SESSION_COOKIE}=abc.def.ghi; tema=oscuro` },
    });
    expect(readSessionToken(req)).toBe("abc.def.ghi");
  });

  it("devuelve null sin cookie o con la cookie vacía", () => {
    expect(readSessionToken(request("http://localhost:3001/"))).toBeNull();
    const empty = request("http://localhost:3001/", { headers: { cookie: `${SESSION_COOKIE}=` } });
    expect(readSessionToken(empty)).toBeNull();
  });
});

describe("tokenExpiry", () => {
  it("lee exp del token sin verificar la firma", () => {
    expect(tokenExpiry(jwt({ sub: "u1", exp: 1_800_000_000 }))).toBe(1_800_000_000);
  });

  it("devuelve null si el token no tiene exp o no es un JWT", () => {
    expect(tokenExpiry(jwt({ sub: "u1" }))).toBeNull();
    expect(tokenExpiry("no-es-un-jwt")).toBeNull();
    expect(tokenExpiry("a.%%%.c")).toBeNull();
  });
});

describe("sessionCookie", () => {
  const token = jwt({ sub: "u1", exp: 1_003_600 });

  it("es httpOnly, SameSite=Lax y caduca con el token", () => {
    const cookie = sessionCookie(request("http://localhost:3001/api/auth/login"), token, 1_000_000);
    expect(cookie).toBe(`${SESSION_COOKIE}=${token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=3600`);
  });

  it("es Secure fuera de localhost", () => {
    const req = request("https://backoffice.example/api/auth/login", { headers: { host: "backoffice.example" } });
    expect(sessionCookie(req, token, 1_000_000)).toContain("; Secure");
  });

  it("usa el host del proxy inverso si lo hay", () => {
    const req = request("http://localhost:3001/api/auth/login", {
      headers: { host: "localhost:3001", "x-forwarded-host": "backoffice.example" },
    });
    expect(sessionCookie(req, token, 1_000_000)).toContain("; Secure");
  });

  it("sin exp, dura lo que el navegador abierto", () => {
    const cookie = sessionCookie(request("http://localhost:3001/"), jwt({ sub: "u1" }));
    expect(cookie).not.toContain("Max-Age");
  });

  it("un token ya caducado da Max-Age=0", () => {
    expect(sessionCookie(request("http://localhost:3001/"), token, 2_000_000)).toContain("Max-Age=0");
  });
});

describe("clearedSessionCookie", () => {
  it("vacía la cookie con los mismos atributos", () => {
    expect(clearedSessionCookie(request("http://localhost:3001/api/auth/logout"))).toBe(
      `${SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0`,
    );
  });
});

describe("isSameOriginWrite", () => {
  const url = "http://localhost:3001/api/suppliers";

  it("acepta las lecturas sin mirar el origen", () => {
    expect(isSameOriginWrite(request(url, { headers: { origin: "https://otro.example" } }))).toBe(true);
  });

  it("acepta una escritura del propio backoffice", () => {
    const req = request(url, { method: "POST", headers: { host: "localhost:3001", origin: "http://localhost:3001" } });
    expect(isSameOriginWrite(req)).toBe(true);
  });

  it("rechaza una escritura desde otro sitio", () => {
    for (const method of ["POST", "PUT", "PATCH", "DELETE"]) {
      const req = request(url, { method, headers: { host: "localhost:3001", origin: "https://otro.example" } });
      expect(isSameOriginWrite(req)).toBe(false);
    }
  });

  it("rechaza el origen null", () => {
    const req = request(url, { method: "POST", headers: { host: "localhost:3001", origin: "null" } });
    expect(isSameOriginWrite(req)).toBe(false);
  });

  it("sin Origin, decide con Sec-Fetch-Site", () => {
    const same = request(url, { method: "POST", headers: { "sec-fetch-site": "same-origin" } });
    const cross = request(url, { method: "POST", headers: { "sec-fetch-site": "cross-site" } });
    expect(isSameOriginWrite(same)).toBe(true);
    expect(isSameOriginWrite(cross)).toBe(false);
  });

  it("sin ninguna de las dos no es un navegador y se acepta", () => {
    expect(isSameOriginWrite(request(url, { method: "POST" }))).toBe(true);
  });
});
