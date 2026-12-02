/**
 * @jest-environment jsdom
 */
// Sesión de telemetría (lib/telemetry/session.ts): el rol y el local de la cuenta (PR 5, brecha B10)
// no están en el token; SessionProvider los guarda al validar la sesión con /auth/me y se olvidan con
// la sesión.
import { currentUserLocation, currentUserRole, rememberUserRole } from "@/lib/telemetry/session";

function jwt(claims: object): string {
  const encode = (value: object) => btoa(JSON.stringify(value)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
  return `${encode({ alg: "HS256" })}.${encode(claims)}.firma`;
}

function signIn(sub: string): void {
  window.localStorage.setItem("brasaland.access_token", jwt({ sub, iat: Math.floor(Date.now() / 1000) }));
}

beforeEach(() => {
  window.localStorage.clear();
  window.sessionStorage.clear();
});

it("recuerda el rol y el local de la cuenta validada", () => {
  signIn("u1");

  rememberUserRole("manager", 3);

  expect([currentUserRole(), currentUserLocation()]).toEqual(["manager", 3]);
});

it("un cambio de local en /auth/me sustituye al anterior, y null lo quita", () => {
  signIn("u1");
  rememberUserRole("manager", 3);

  rememberUserRole("manager", 7);
  expect(currentUserLocation()).toBe(7);

  rememberUserRole("manager", null);
  expect(currentUserLocation()).toBeNull();
});

it("sin local guardado (o con el rol solo), el local es null", () => {
  signIn("u1");
  rememberUserRole("admin");

  expect([currentUserRole(), currentUserLocation()]).toEqual(["admin", null]);
});

it("otra cuenta empieza sin rol ni local, y sin token no hay ninguno", () => {
  signIn("u1");
  rememberUserRole("manager", 3);

  signIn("u2");
  expect([currentUserRole(), currentUserLocation()]).toEqual([null, null]);

  window.localStorage.clear();
  expect(currentUserLocation()).toBeNull();
});
