"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, sessionEndReason } from "@/lib/api-client";
import { getCurrentUser } from "@/lib/auth/api";
import { LOGIN_PATH } from "@/lib/auth/navigation";
import { endServerSession, forgetSession, subscribeToSession } from "@/lib/auth/session";
import { onSessionValidated, trackLogout } from "@/lib/telemetry/auth-events";
import type { CurrentUser } from "@/types/auth";
import { toUserMessage } from "@/lib/error-message";

export type SessionStatus = "checking" | "authenticated" | "error";

export interface SessionValue {
  status: SessionStatus;
  user: CurrentUser | null;
  // Mensaje si /auth/me falla por un motivo que no es la sesión (API caída, 502…).
  error: string | null;
  // Vuelve a pedir /auth/me (tras un error o cuando cambia el perfil).
  refresh: () => void;
  // Sustituye el usuario sin pedirlo a la API (tras guardar el perfil).
  setUser: (user: CurrentUser) => void;
  logout: () => Promise<void>;
}

export const SessionContext = createContext<SessionValue | null>(null);

// Guard de la zona protegida (ticket AUTH-02, decisiones F-3 y F-8; PR 7a):
// - sin cookie de sesión no se llega aquí: proxy.ts redirige a /login?next=<ruta> desde el servidor;
// - comprueba la sesión con GET /auth/me. Un 401 o una cuenta desactivada los resuelve el cliente
//   común: borra la cookie y los datos de la sesión y redirige al login con el motivo;
// - escucha a las demás pestañas: si cierran la sesión, redirige; si la inician, recarga el usuario.
export default function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [status, setStatus] = useState<SessionStatus>("checking");
  const [user, setUserState] = useState<CurrentUser | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Evita que una respuesta antigua de /auth/me pise a una más reciente.
  const requestId = useRef(0);

  // Solo cambia el estado cuando responde la API; el estado inicial ya es "checking".
  const loadUser = useCallback(() => {
    const id = ++requestId.current;
    getCurrentUser()
      .then((current) => {
        if (id !== requestId.current) return;
        // Telemetría: guarda el rol y el local (no están en la sesión) y emite `login_succeeded` tras un login.
        onSessionValidated(current.role, current.location_id);
        setUserState(current);
        setStatus("authenticated");
      })
      .catch((err: unknown) => {
        if (id !== requestId.current) return;
        // Si la sesión terminó (401 o cuenta desactivada), el cliente común ya está redirigiendo al login.
        if (err instanceof ApiError && sessionEndReason(err)) return;
        setError(toUserMessage(err, "No se pudo comprobar la sesión. Revisa tu conexión e inténtalo de nuevo."));
        setStatus("error");
      });
  }, []);

  // Para el botón "Reintentar" y las sesiones iniciadas en otra pestaña.
  const refresh = useCallback(() => {
    setStatus("checking");
    setError(null);
    loadUser();
  }, [loadUser]);

  useEffect(() => {
    loadUser();
    return subscribeToSession((source, ended) => {
      // En esta pestaña, quien cambia la sesión ya navega: el login, el cierre de sesión o el cliente común.
      if (source === "this-tab") return;
      if (ended) {
        requestId.current++;
        setUserState(null);
        router.replace(LOGIN_PATH);
      } else {
        refresh();
      }
    });
  }, [loadUser, refresh, router]);

  const logout = useCallback(async () => {
    requestId.current++;
    // Telemetría: antes de olvidar la sesión, para medir su duración.
    trackLogout();
    // Primero se borra la cookie: si se navegara antes, proxy.ts aún vería la sesión.
    await endServerSession();
    forgetSession();
    setUserState(null);
    router.replace(LOGIN_PATH);
  }, [router]);

  const setUser = useCallback((next: CurrentUser) => setUserState(next), []);

  const value = useMemo<SessionValue>(
    () => ({ status, user, error, refresh, setUser, logout }),
    [status, user, error, refresh, setUser, logout]
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
