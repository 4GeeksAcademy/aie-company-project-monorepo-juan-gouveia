// Inicio de sesión (PR 7a): /api/auth/login → API_BASE_URL/auth/login. Si la API acepta las
// credenciales, el intermediario guarda el token en la cookie httpOnly de la sesión (lib/bff/session.ts).
// Next.js elige esta ruta antes que el catch-all; los errores de la API (401, 403, 422) pasan tal cual.

import { proxyAndStartSession } from "@/lib/bff/proxy";

export async function POST(request: Request) {
  return proxyAndStartSession(request, (apiBaseUrl) => `${apiBaseUrl}/auth/login`, "POST /auth/login");
}
