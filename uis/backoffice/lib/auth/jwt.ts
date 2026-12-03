// Datos públicos de un JWT leídos en el navegador SIN verificar la firma: `sub` e `iat` (emisión, en
// segundos). Hoy solo se usa con el token del enlace de recuperación de contraseña, que llega en la
// URL, para medir su antigüedad en la telemetría. Nunca sirve para decidir permisos (eso lo hace la
// API). Devuelve null si el token no tiene el formato esperado.

export interface TokenClaims {
  sub: string;
  iat: number | null;
}

export function readTokenClaims(token: string | null): TokenClaims | null {
  const payload = token?.split(".")[1];
  if (!payload) return null;
  try {
    const base64 = payload
      .replace(/-/g, "+")
      .replace(/_/g, "/")
      .padEnd(Math.ceil(payload.length / 4) * 4, "=");
    const claims: unknown = JSON.parse(atob(base64));
    if (typeof claims !== "object" || claims === null) return null;
    const { sub, iat } = claims as { sub?: unknown; iat?: unknown };
    if (typeof sub !== "string" || !sub) return null;
    return { sub, iat: typeof iat === "number" ? iat : null };
  } catch {
    return null;
  }
}
