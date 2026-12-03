/**
 * @jest-environment jsdom
 */
// Datos públicos de la sesión en el navegador y aviso entre pestañas (lib/auth/session.ts, PR 7a).
// El token no está aquí: vive en la cookie httpOnly del intermediario.

const CLAIMS_KEY = "brasaland.session";

// jsdom no trae BroadcastChannel: uno mínimo que reparte los mensajes entre los canales del mismo nombre.
// Como el real, no entrega un mensaje al canal que lo envía, pero sí a los demás de la misma página.
class FakeChannel {
  static open: FakeChannel[] = [];
  private listeners = new Set<(event: { data: unknown }) => void>();
  constructor(readonly name: string) {
    FakeChannel.open.push(this);
  }
  addEventListener(_type: "message", listener: (event: { data: unknown }) => void) {
    this.listeners.add(listener);
  }
  removeEventListener(_type: "message", listener: (event: { data: unknown }) => void) {
    this.listeners.delete(listener);
  }
  postMessage(data: unknown) {
    for (const channel of FakeChannel.open) {
      if (channel !== this && channel.name === this.name) channel.listeners.forEach((listener) => listener({ data }));
    }
  }
  close() {
    FakeChannel.open = FakeChannel.open.filter((channel) => channel !== this);
  }
}

// El módulo guarda su canal: se carga de nuevo en cada prueba.
let session: typeof import("@/lib/auth/session");

beforeEach(() => {
  window.localStorage.clear();
  FakeChannel.open = [];
  (globalThis as { BroadcastChannel?: unknown }).BroadcastChannel = FakeChannel;
  jest.isolateModules(() => {
    session = jest.requireActual("@/lib/auth/session");
  });
});

afterEach(() => {
  jest.restoreAllMocks();
});

const SESSION = { user_id: "d445afb4-d2f2-4caa-bbf5-9e0023fcfbb2", issued_at: 1763547000, expires_at: 1763550600 };

describe("rememberSession y getSessionClaims", () => {
  it("guarda solo sub e iat, nunca el token", () => {
    session.rememberSession(SESSION);
    expect(session.getSessionClaims()).toEqual({ sub: SESSION.user_id, iat: 1763547000 });
    expect(JSON.parse(window.localStorage.getItem(CLAIMS_KEY) ?? "{}")).toEqual({
      sub: SESSION.user_id,
      iat: 1763547000,
    });
  });

  it("sin nada guardado o con un valor roto no hay sesión", () => {
    expect(session.getSessionClaims()).toBeNull();
    window.localStorage.setItem(CLAIMS_KEY, "{no es json");
    expect(session.getSessionClaims()).toBeNull();
    window.localStorage.setItem(CLAIMS_KEY, JSON.stringify({ iat: 1 }));
    expect(session.getSessionClaims()).toBeNull();
  });

  it("si el navegador bloquea localStorage, no lanza: la sesión está en la cookie", () => {
    jest.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("bloqueado", "SecurityError");
    });
    expect(() => session.rememberSession(SESSION)).not.toThrow();
  });
});

describe("forgetSession", () => {
  it("borra los datos de la sesión", () => {
    session.rememberSession(SESSION);
    session.forgetSession();
    expect(session.getSessionClaims()).toBeNull();
  });
});

describe("subscribeToSession", () => {
  it("avisa de los cambios en esta pestaña y deja de avisar al cancelar", () => {
    const onChange = jest.fn();
    const unsubscribe = session.subscribeToSession(onChange);

    session.rememberSession(SESSION);
    session.forgetSession();
    unsubscribe();
    session.rememberSession(SESSION);

    expect(onChange.mock.calls).toEqual([
      ["this-tab", false],
      ["this-tab", true],
    ]);
  });

  it("avisa de los inicios y cierres de sesión de otra pestaña", () => {
    const onChange = jest.fn();
    const unsubscribe = session.subscribeToSession(onChange);
    const otherTab = new FakeChannel("brasaland-session");

    otherTab.postMessage({ type: "start", sub: "otra-cuenta" });
    otherTab.postMessage({ type: "end" });
    unsubscribe();
    otherTab.postMessage({ type: "end" });

    expect(onChange.mock.calls).toEqual([
      ["other-tab", false],
      ["other-tab", true],
    ]);
  });

  it("sin BroadcastChannel sigue avisando en esta pestaña", () => {
    delete (globalThis as { BroadcastChannel?: unknown }).BroadcastChannel;
    jest.isolateModules(() => {
      session = jest.requireActual("@/lib/auth/session");
    });
    const onChange = jest.fn();
    const unsubscribe = session.subscribeToSession(onChange);
    expect(() => session.rememberSession(SESSION)).not.toThrow();
    unsubscribe();
    expect(onChange).toHaveBeenCalledWith("this-tab", false);
  });
});

describe("endServerSession", () => {
  it("pide al intermediario que borre la cookie, sin esperar a la navegación", async () => {
    const fetchMock = jest.fn().mockResolvedValue({ ok: true, status: 204 });
    global.fetch = fetchMock;
    await session.endServerSession();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/logout",
      expect.objectContaining({ method: "POST", keepalive: true }),
    );
  });

  it("no lanza si el intermediario no responde", async () => {
    global.fetch = jest.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(session.endServerSession()).resolves.toBeUndefined();
  });
});
