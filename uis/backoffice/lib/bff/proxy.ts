// Reenvío del intermediario (Backend for Frontend) a la API de Brasaland. Solo reenvía la petición:
// no aplica reglas de negocio ni decide permisos (propuesta 5.2). Así la URL de la API es una variable
// de servidor y el navegador no necesita CORS.
//
// Sesión (PR 7a): el token JWT vive en la cookie httpOnly de lib/bff/session.ts y el intermediario lo
// añade en `Authorization: Bearer`; la API es quien lo valida. El token nunca llega al navegador, y un
// `Authorization` que envíe el navegador se ignora. Las escrituras que no vienen del propio backoffice
// se rechazan antes de llegar a la API (CSRF).
//
// Lo usan las rutas de app/api/: el catch-all (todo /api/v1) y las del reporte técnico de telemetría,
// del estado de las tareas (/tasks) y del reporte semanal (/reporting),
// que la API sirve fuera de /api/v1, y las de la sesión (app/api/auth/). Solo se ejecuta en el servidor.

import { isSameOriginWrite, readSessionToken, sessionCookie, tokenClaims } from "@/lib/bff/session";

// Si la API no responde en este tiempo, se corta la petición y se responde 504: el navegador no
// se queda esperando indefinidamente.
const API_TIMEOUT_MS = 15_000;

// Cabeceras que se copian en cada sentido; el resto (host, cookies…) no se reenvía.
// x-request-id: correlación de la telemetría (el navegador lo crea, la API lo registra y lo devuelve).
// x-cache: HIT o MISS de las cachés de la API (inventario, locales y reporte semanal), para `api_latency_recorded`.
// x-total-count: total de los listados paginados (GET /incidents y GET /inventory/orders), sin `limit` ni `offset`.
const REQUEST_HEADERS = ["content-type", "accept", "x-request-id"];
const RESPONSE_HEADERS = ["content-type", "content-disposition", "x-request-id", "x-cache", "x-total-count"];

function errorResponse(status: number, code: string, message: string) {
  return Response.json({ error: { code, message } }, { status });
}

// Describe un fallo de red para el log: Node solo dice "fetch failed" y el motivo real (ECONNREFUSED,
// ENOTFOUND…) está en `cause`.
function describeFetchError(error: unknown): string {
  if (!(error instanceof Error)) return String(error);
  const cause = error.cause as { code?: string; message?: string } | undefined;
  const reason = cause?.code ?? cause?.message;
  return reason ? `${error.name}: ${error.message} (${reason})` : `${error.name}: ${error.message}`;
}

function pickHeaders(source: Headers, names: string[]) {
  const headers = new Headers();
  for (const name of names) {
    const value = source.get(name);
    if (value) headers.set(name, value);
  }
  return headers;
}

// Cabeceras que se envían a la API: las de REQUEST_HEADERS y el token de la sesión.
function apiHeaders(request: Request): Headers {
  const headers = pickHeaders(request.headers, REQUEST_HEADERS);
  const token = readSessionToken(request);
  if (token) headers.set("authorization", `Bearer ${token}`);
  return headers;
}

// Resultado de llamar a la API: su respuesta, o la respuesta de error que hay que devolver al navegador.
export type ApiCall = { ok: true; upstream: Response } | { ok: false; response: Response };

// Llama a la URL que `buildTarget` construye a partir de API_BASE_URL (sin barra final).
// `route` es el método y la ruta sin query, solo para el log.
export async function callApi(
  request: Request,
  buildTarget: (apiBaseUrl: string) => string,
  route: string,
): Promise<ApiCall> {
  if (!isSameOriginWrite(request)) {
    console.warn(`[BFF] ${route}: escritura rechazada, no viene del backoffice.`);
    return {
      ok: false,
      response: errorResponse(403, "cross_site_request", "La petición no viene del backoffice. Recarga la página e inténtalo de nuevo."),
    };
  }

  const apiBaseUrl = process.env.API_BASE_URL;
  if (!apiBaseUrl) {
    // El detalle de configuración queda en el log del servidor; el usuario recibe un mensaje genérico.
    console.error("[BFF] Falta la variable de entorno API_BASE_URL; defínela en .env.local (ver README).");
    return {
      ok: false,
      response: errorResponse(
        500,
        "api_not_configured",
        "El servicio no está disponible en este momento. Inténtalo más tarde y, si continúa, avisa al equipo técnico.",
      ),
    };
  }

  const target = buildTarget(apiBaseUrl.replace(/\/$/, ""));
  const hasBody = request.method !== "GET" && request.method !== "HEAD";

  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers: apiHeaders(request),
      // El cuerpo se reenvía tal cual; content-type conserva el boundary del multipart.
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(API_TIMEOUT_MS),
    });
    return { ok: true, upstream };
  } catch (error) {
    // Se registran el método, la ruta (sin query) y el tipo de error; nunca cabeceras ni cuerpo,
    // que pueden llevar el token o datos personales.
    if (error instanceof DOMException && error.name === "TimeoutError") {
      console.error(`[BFF] ${route}: la API no respondió en ${API_TIMEOUT_MS / 1000} s.`);
      return {
        ok: false,
        response: errorResponse(504, "api_timeout", "La API tarda demasiado en responder. Inténtalo de nuevo en unos minutos."),
      };
    }
    console.error(`[BFF] ${route}: no se pudo conectar con la API. ${describeFetchError(error)}`);
    return {
      ok: false,
      response: errorResponse(502, "api_unavailable", "La API de Brasaland no está disponible. Inténtalo más tarde."),
    };
  }
}

// Respuesta de la API tal cual, con las cabeceras de RESPONSE_HEADERS.
function passThrough(upstream: Response): Response {
  return new Response(upstream.body, {
    status: upstream.status,
    headers: pickHeaders(upstream.headers, RESPONSE_HEADERS),
  });
}

// Reenvía `request` a la API y devuelve su respuesta (o el error del intermediario).
export async function proxyToApi(
  request: Request,
  buildTarget: (apiBaseUrl: string) => string,
  route: string,
): Promise<Response> {
  const call = await callApi(request, buildTarget, route);
  return call.ok ? passThrough(call.upstream) : call.response;
}

// Reenvía una petición cuya respuesta correcta trae un token (`access_token`: login y cambio de
// contraseña) y lo guarda en la cookie de sesión. Al navegador le llega el resto del cuerpo sin el
// token y, en `session`, sus datos públicos para la telemetría: `user_id` (el `sub`), `issued_at` y
// `expires_at` (segundos). Los errores de la API pasan tal cual.
export async function proxyAndStartSession(
  request: Request,
  buildTarget: (apiBaseUrl: string) => string,
  route: string,
): Promise<Response> {
  const call = await callApi(request, buildTarget, route);
  if (!call.ok) return call.response;
  const { upstream } = call;
  if (!upstream.ok) return passThrough(upstream);

  let body: Record<string, unknown>;
  try {
    body = await upstream.json();
  } catch {
    console.error(`[BFF] ${route}: la API respondió sin un JSON válido.`);
    return errorResponse(502, "invalid_api_response", "No se pudo iniciar la sesión. Inténtalo de nuevo.");
  }
  const { access_token: token, ...rest } = body;
  const claims = typeof token === "string" && token ? tokenClaims(token) : null;
  if (typeof token !== "string" || !claims?.sub) {
    console.error(`[BFF] ${route}: la respuesta de la API no trae un access_token válido.`);
    return errorResponse(502, "invalid_api_response", "No se pudo iniciar la sesión. Inténtalo de nuevo.");
  }

  const headers = pickHeaders(upstream.headers, RESPONSE_HEADERS);
  headers.set("set-cookie", sessionCookie(request, token));
  const session = { user_id: claims.sub, issued_at: claims.iat, expires_at: claims.exp };
  return Response.json({ ...rest, session }, { status: upstream.status, headers });
}

// Origen de la API (protocolo, host y puerto) a partir de API_BASE_URL, para las rutas que la API
// sirve fuera de /api/v1: http://api:8000/api/v1 → http://api:8000.
export function apiOrigin(apiBaseUrl: string): string {
  return new URL(apiBaseUrl).origin;
}
