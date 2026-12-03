// Cambio de contraseña con sesión (PR 7a): /api/auth/change-password → API_BASE_URL/auth/change-password.
// La API invalida los tokens anteriores y devuelve el que los sustituye (AUTH-03); el intermediario lo
// guarda en la cookie de la sesión para que el usuario siga dentro. Los errores pasan tal cual.

import { proxyAndStartSession } from "@/lib/bff/proxy";

export async function POST(request: Request) {
  return proxyAndStartSession(
    request,
    (apiBaseUrl) => `${apiBaseUrl}/auth/change-password`,
    "POST /auth/change-password",
  );
}
