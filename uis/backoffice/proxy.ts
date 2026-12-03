// Proxy de Next.js (antes `middleware`): corre en el servidor antes de mostrar una página (PR 7a).
//
// Sin la cookie de sesión, las vistas protegidas redirigen a /login?next=<ruta> antes de llegar al
// navegador. Solo mira si la cookie existe: si el token sigue valiendo lo decide la API, a la que
// SessionProvider pregunta con GET /auth/me. Las rutas /api/ no pasan por aquí: el intermediario
// añade el token y la API responde 401 si falta.

import { NextResponse, type NextRequest } from "next/server";
import { LOGIN_PATH, loginUrl } from "@/lib/auth/navigation";
import { SESSION_COOKIE } from "@/lib/bff/session";

// Vistas sin sesión (grupo app/(publico)).
const PUBLIC_PATHS = [LOGIN_PATH, "/register", "/forgot-password", "/reset-password"];

export function isPublicPath(pathname: string): boolean {
  return PUBLIC_PATHS.some((path) => pathname === path || pathname.startsWith(`${path}/`));
}

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (isPublicPath(pathname) || request.cookies.get(SESSION_COOKIE)?.value) return NextResponse.next();
  return NextResponse.redirect(new URL(loginUrl(`${pathname}${search}`), request.url));
}

export const config = {
  // Todo salvo el intermediario (/api), los recursos de Next.js y los archivos con extensión (favicon…).
  matcher: ["/((?!api/|_next/static|_next/image|.*\\.[^/]+$).*)"],
};
