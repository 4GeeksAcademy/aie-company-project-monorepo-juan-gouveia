// Cierre de sesión del intermediario (PR 7a, app/api/auth/logout/route.ts).

import { POST } from "@/app/api/auth/logout/route";
import { SESSION_COOKIE } from "@/lib/bff/session";

describe("POST /api/auth/logout", () => {
  it("borra la cookie de sesión con 204", async () => {
    const req = new Request("http://localhost:3001/api/auth/logout", {
      method: "POST",
      headers: { host: "localhost:3001", origin: "http://localhost:3001", cookie: `${SESSION_COOKIE}=tok` },
    });
    const res = await POST(req);
    expect(res.status).toBe(204);
    expect(res.headers.get("set-cookie")).toBe(`${SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0`);
  });

  it("rechaza con 403 un cierre pedido desde otro sitio", async () => {
    const req = new Request("http://localhost:3001/api/auth/logout", {
      method: "POST",
      headers: { host: "localhost:3001", origin: "https://otro.example" },
    });
    const res = await POST(req);
    expect(res.status).toBe(403);
    expect(res.headers.get("set-cookie")).toBeNull();
  });
});
