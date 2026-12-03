// Sesión del backoffice en una cookie httpOnly (PR 7a, riesgos de AUTH-02). Solo se ejecuta en el servidor.
//
// El intermediario guarda el JWT de la API en una cookie que JavaScript no puede leer, así que un script
// inyectado en la página no puede robarlo. En cada reenvío, el intermediario lo saca de la cookie y lo
// envía a la API en `Authorization: Bearer`; la API sigue siendo quien lo valida (propuesta 5.2).
//
// Atributos de la cookie:
// - HttpOnly: invisible para `document.cookie`.
// - SameSite=Lax: el navegador no la envía en peticiones de otros sitios que no sean navegaciones.
// - Secure, salvo en localhost (http://localhost:3001 en desarrollo y en Docker).
// - Path=/ y Max-Age hasta el `exp` del token: caduca a la vez que el token.

export const SESSION_COOKIE = "brasaland_session";

const LOCAL_HOSTNAMES = new Set(["localhost", "127.0.0.1", "[::1]"]);

// Host con el que el navegador llegó al backoffice. Detrás de un proxy inverso, el que este indique.
function requestHost(request: Request): string {
  return request.headers.get("x-forwarded-host") ?? request.headers.get("host") ?? new URL(request.url).host;
}

function isLocalHost(request: Request): boolean {
  const hostname = requestHost(request).replace(/:\d+$/, "").toLowerCase();
  return LOCAL_HOSTNAMES.has(hostname);
}

// Token de la cookie de sesión, o null si no hay.
export function readSessionToken(request: Request): string | null {
  const header = request.headers.get("cookie");
  if (!header) return null;
  for (const part of header.split(";")) {
    const separator = part.indexOf("=");
    if (separator === -1) continue;
    if (part.slice(0, separator).trim() !== SESSION_COOKIE) continue;
    const value = part.slice(separator + 1).trim();
    return value || null;
  }
  return null;
}

// Datos públicos del JWT, leídos sin verificar la firma: `exp` para que la cookie caduque con el token,
// y `sub` e `iat` para la telemetría del navegador (lib/auth/session.ts). Ninguno es secreto ni sirve
// para decidir permisos: quien decide si el token vale es la API.
export interface TokenClaims {
  sub: string | null;
  iat: number | null;
  exp: number | null;
}

export function tokenClaims(token: string): TokenClaims | null {
  const payload = token.split(".")[1];
  if (!payload) return null;
  try {
    const claims: unknown = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
    if (typeof claims !== "object" || claims === null) return null;
    const { sub, iat, exp } = claims as { sub?: unknown; iat?: unknown; exp?: unknown };
    return {
      sub: typeof sub === "string" && sub ? sub : null,
      iat: typeof iat === "number" ? iat : null,
      exp: typeof exp === "number" ? exp : null,
    };
  } catch {
    return null;
  }
}

// Segundos de `exp` del JWT, o null si no lo tiene.
export function tokenExpiry(token: string): number | null {
  return tokenClaims(token)?.exp ?? null;
}

function cookieAttributes(request: Request, maxAge: number | null): string {
  const attributes = ["Path=/", "HttpOnly", "SameSite=Lax"];
  if (!isLocalHost(request)) attributes.push("Secure");
  if (maxAge !== null) attributes.push(`Max-Age=${maxAge}`);
  return attributes.join("; ");
}

// Cabecera Set-Cookie que guarda el token. Sin `exp` en el token, la cookie dura lo que el navegador abierto.
export function sessionCookie(request: Request, token: string, nowSeconds: number = Date.now() / 1000): string {
  const exp = tokenExpiry(token);
  const maxAge = exp === null ? null : Math.max(0, Math.floor(exp - nowSeconds));
  return `${SESSION_COOKIE}=${token}; ${cookieAttributes(request, maxAge)}`;
}

// Cabecera Set-Cookie que borra la sesión.
export function clearedSessionCookie(request: Request): string {
  return `${SESSION_COOKIE}=; ${cookieAttributes(request, 0)}`;
}

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

// Defensa contra peticiones falsificadas desde otro sitio (CSRF), además de SameSite=Lax: una escritura
// solo se acepta si el navegador dice que viene del propio backoffice.
// - Con `Origin` (los navegadores lo envían en todo POST, PUT, PATCH y DELETE), su host debe ser el del backoffice.
// - Sin `Origin`, `Sec-Fetch-Site` debe ser same-origin (o none: la escribió el propio usuario).
// - Sin ninguna de las dos, no es un navegador (curl, pruebas): no hay cookie ajena que aprovechar.
export function isSameOriginWrite(request: Request): boolean {
  if (!UNSAFE_METHODS.has(request.method.toUpperCase())) return true;
  const origin = request.headers.get("origin");
  if (origin) {
    try {
      return new URL(origin).host === requestHost(request);
    } catch {
      // "null" (documentos sandbox, redirecciones entre sitios) u otro valor que no es una URL.
      return false;
    }
  }
  const site = request.headers.get("sec-fetch-site");
  if (site) return site === "same-origin" || site === "none";
  return true;
}
