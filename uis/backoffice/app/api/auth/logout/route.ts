// Cierre de sesión (PR 7a): borra la cookie httpOnly de la sesión. Es propia del intermediario: la API
// no guarda sesiones, así que no hay nada que avisarle. Responde 204 aunque no hubiera sesión.

import { clearedSessionCookie, isSameOriginWrite } from "@/lib/bff/session";

export async function POST(request: Request) {
  if (!isSameOriginWrite(request)) {
    return Response.json(
      {
        error: {
          code: "cross_site_request",
          message: "La petición no viene del backoffice. Recarga la página e inténtalo de nuevo.",
        },
      },
      { status: 403 },
    );
  }
  return new Response(null, { status: 204, headers: { "set-cookie": clearedSessionCookie(request) } });
}
