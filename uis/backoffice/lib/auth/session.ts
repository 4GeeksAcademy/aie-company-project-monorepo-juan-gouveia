// Sesión vista desde el navegador (PR 7a). El token vive en la cookie httpOnly del intermediario
// (lib/bff/session.ts) y el navegador no puede leerlo. Aquí solo se guardan sus datos públicos, que
// el intermediario devuelve al iniciar sesión: `sub` (UUID de la cuenta) e `iat` (emisión, en segundos).
// Los usa la telemetría para identificar la sesión y medir la antigüedad del token; nunca deciden
// permisos (eso lo hace la API).
//
// - Se guardan en localStorage, compartido por las pestañas. Si el navegador lo bloquea, la sesión
//   funciona igual (la cookie es lo que cuenta) y la telemetría sale sin usuario.
// - Las pestañas se avisan con BroadcastChannel: al cerrar la sesión en una, las demás van al login;
//   al iniciarla con otra cuenta, recargan el usuario.

import type { SessionInfo } from "@/types/auth";

const CLAIMS_KEY = "brasaland.session";
const CHANNEL_NAME = "brasaland-session";
// BroadcastChannel no avisa a la pestaña que envía; este evento sí.
const THIS_TAB_EVENT = "brasaland:session-change";

export interface SessionClaims {
  sub: string;
  iat: number | null;
}

type SessionMessage = { type: "start"; sub: string } | { type: "end" };

function storage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage ?? null;
  } catch {
    return null;
  }
}

// Un solo canal por página para enviar y escuchar: un BroadcastChannel no recibe sus propios mensajes,
// pero sí los de otro canal del mismo nombre en la misma página, que esta pestaña tomaría por otra.
let channel: BroadcastChannel | null | undefined;

function sessionChannel(): BroadcastChannel | null {
  if (channel !== undefined) return channel;
  try {
    channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(CHANNEL_NAME);
  } catch {
    channel = null;
  }
  return channel;
}

function broadcast(message: SessionMessage): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(THIS_TAB_EVENT));
  try {
    sessionChannel()?.postMessage(message);
  } catch {
    // Sin BroadcastChannel las demás pestañas se enteran en su siguiente llamada a la API.
  }
}

// Datos públicos de la sesión iniciada en este navegador, o null si no hay.
export function getSessionClaims(): SessionClaims | null {
  try {
    const raw = storage()?.getItem(CLAIMS_KEY);
    if (!raw) return null;
    const value = JSON.parse(raw) as Partial<SessionClaims>;
    if (typeof value.sub !== "string" || !value.sub) return null;
    return { sub: value.sub, iat: typeof value.iat === "number" ? value.iat : null };
  } catch {
    return null;
  }
}

// Tras el login o el cambio de contraseña: guarda los datos públicos y avisa a las demás pestañas.
export function rememberSession(session: SessionInfo): void {
  const claims: SessionClaims = { sub: session.user_id, iat: session.issued_at };
  try {
    storage()?.setItem(CLAIMS_KEY, JSON.stringify(claims));
  } catch {
    // localStorage bloqueado: la sesión sigue en la cookie; solo la telemetría queda sin usuario.
  }
  broadcast({ type: "start", sub: claims.sub });
}

// Olvida la sesión en el navegador y avisa a las demás pestañas. La cookie la borra endServerSession.
export function forgetSession(): void {
  try {
    storage()?.removeItem(CLAIMS_KEY);
  } catch {
    // Sin almacenamiento no hay nada guardado que borrar.
  }
  broadcast({ type: "end" });
}

// Pide al intermediario que borre la cookie de la sesión (POST /api/auth/logout). `keepalive` deja
// terminar la petición aunque la página navegue justo después. Nunca lanza: si el intermediario no
// responde, la cookie caduca con el token.
export async function endServerSession(): Promise<void> {
  try {
    await fetch("/api/auth/logout", { method: "POST", cache: "no-store", keepalive: true });
  } catch {
    // Sin conexión con el backoffice: no hay nada más que hacer desde el navegador.
  }
}

// De dónde viene el cambio y si la sesión terminó. En esta pestaña, quien lo provoca (el login, el
// cierre de sesión o el cliente común ante un 401) ya decide a dónde navegar.
export type SessionChangeSource = "this-tab" | "other-tab";

export function subscribeToSession(onChange: (source: SessionChangeSource, ended: boolean) => void): () => void {
  if (typeof window === "undefined") return () => {};

  function onThisTab() {
    onChange("this-tab", getSessionClaims() === null);
  }
  window.addEventListener(THIS_TAB_EVENT, onThisTab);

  function onOtherTab(event: MessageEvent<SessionMessage>) {
    onChange("other-tab", event.data?.type === "end");
  }
  const shared = sessionChannel();
  shared?.addEventListener("message", onOtherTab);

  return () => {
    window.removeEventListener(THIS_TAB_EVENT, onThisTab);
    shared?.removeEventListener("message", onOtherTab);
  };
}
