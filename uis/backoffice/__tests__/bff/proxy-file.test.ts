// Proxy de Next.js (proxy.ts, PR 7a): sin la cookie de sesión, las vistas protegidas van al login.

import { NextRequest } from "next/server";
import { config, isPublicPath, proxy } from "@/proxy";
import { SESSION_COOKIE } from "@/lib/bff/session";

function visit(path: string, cookie?: string) {
  return proxy(new NextRequest(`http://localhost:3001${path}`, { headers: cookie ? { cookie } : {} }));
}

describe("proxy", () => {
  it("sin cookie, una vista protegida redirige al login con la ruta pedida", () => {
    const res = visit("/inventario/ingredientes?location_id=3");
    expect(res.status).toBe(307);
    expect(res.headers.get("location")).toBe(
      "http://localhost:3001/login?next=%2Finventario%2Fingredientes%3Flocation_id%3D3",
    );
  });

  it("la portada sin cookie va al login sin ?next", () => {
    expect(visit("/").headers.get("location")).toBe("http://localhost:3001/login");
  });

  it("con cookie deja pasar", () => {
    expect(visit("/proveedores", `${SESSION_COOKIE}=tok`).headers.get("location")).toBeNull();
  });

  it("las vistas públicas no necesitan cookie", () => {
    for (const path of ["/login", "/register", "/forgot-password", "/reset-password"]) {
      expect(visit(path).headers.get("location")).toBeNull();
    }
  });
});

describe("isPublicPath", () => {
  it("no confunde una ruta que solo empieza igual", () => {
    expect(isPublicPath("/login")).toBe(true);
    expect(isPublicPath("/reset-password/x")).toBe(true);
    expect(isPublicPath("/loginx")).toBe(false);
  });
});

describe("config.matcher", () => {
  // La cadena debe llevar la barra invertida antes del punto: sin ella, el punto valía por cualquier
  // carácter y el proxy solo cubría la portada.
  it("excluye los archivos con un punto escapado", () => {
    expect(config.matcher[0]).toContain(String.raw`.*\.[^/]+$`);
  });
});
