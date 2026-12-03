// Datos públicos de un JWT leídos sin verificar la firma (lib/auth/jwt.ts): solo para la telemetría
// del enlace de recuperación de contraseña.
import { readTokenClaims } from "@/lib/auth/jwt";

describe("readTokenClaims", () => {
  function encode(value: unknown): string {
    return btoa(JSON.stringify(value)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
  }

  it("lee sub e iat del payload", () => {
    const token = `${encode({ alg: "HS256" })}.${encode({ sub: "d445afb4-d2f2-4caa-bbf5-9e0023fcfbb2", iat: 1763547000 })}.firma`;
    expect(readTokenClaims(token)).toEqual({ sub: "d445afb4-d2f2-4caa-bbf5-9e0023fcfbb2", iat: 1763547000 });
  });

  it("decodifica base64url con caracteres que no existen en base64 (- y _)", () => {
    // "¿?>" en el payload produce "-" o "_" al codificarlo en base64url.
    const token = `x.${encode({ sub: "abc", nota: "¿?>¿?>" })}.y`;
    expect(readTokenClaims(token)).toEqual({ sub: "abc", iat: null });
  });

  it.each([null, "", "sin-puntos", "a.%%%.c", `a.${btoa("[1,2]")}.c`, `a.${btoa('{"iat":1}')}.c`])(
    "devuelve null si el token no tiene el formato esperado (%p)",
    (token) => {
      expect(readTokenClaims(token)).toBeNull();
    },
  );
});
