// Pantalla /cuentas (PR 7b, D5): estado, filtro, orden y textos de lib/cuentas/accounts.ts, y las rutas del
// intermediario de lib/cuentas/api.ts. `fetch` está simulado: no hay red.
import {
  accountFormError,
  accountStatus,
  accountsSummary,
  APPROVAL_NEEDS_LOCATION,
  countPending,
  displayName,
  extraCountriesFor,
  extraCountriesLabel,
  filterAccounts,
  LOCATION_REQUIRED,
  otherCountryLabel,
  parseFilter,
  pendingBadge,
  pendingLabel,
  sortAccounts,
} from "@/lib/cuentas/accounts";
import { deleteAccount, listAccounts, updateAccount } from "@/lib/cuentas/api";
import type { Account } from "@/types/accounts";

jest.mock("@/lib/auth/session", () => ({
  getSessionClaims: () => null,
  endServerSession: jest.fn(),
  forgetSession: jest.fn(),
}));

function account(changes: Partial<Account>): Account {
  return {
    id: "a",
    email: "ana@brasaland.com",
    is_active: true,
    role: "user",
    location_id: null,
    pending_approval: false,
    extra_countries: [],
    created_at: "2026-12-01T10:00:00Z",
    name: null,
    ...changes,
  };
}

const pending = account({ id: "p", is_active: false, pending_approval: true, created_at: "2026-12-02T10:00:00Z" });
const oldPending = account({ id: "p0", is_active: false, pending_approval: true, created_at: "2026-11-01T10:00:00Z" });
const active = account({ id: "a", created_at: "2026-12-03T10:00:00Z" });
const inactive = account({ id: "d", is_active: false, created_at: "2026-12-04T10:00:00Z" });

describe("accountStatus", () => {
  it("distingue pendiente de desactivada aunque las dos estén inactivas", () => {
    expect([pending, active, inactive].map(accountStatus)).toEqual(["pendiente", "activa", "desactivada"]);
  });
});

describe("parseFilter", () => {
  it("acepta los estados del filtro y deja el resto en todas", () => {
    expect(parseFilter("pendiente")).toBe("pendiente");
    expect(parseFilter("desactivada")).toBe("desactivada");
    expect(parseFilter(null)).toBe("todas");
    expect(parseFilter("borrada")).toBe("todas");
    expect(parseFilter("toString")).toBe("todas");
  });
});

describe("sortAccounts y filterAccounts", () => {
  it("pone las pendientes primero y, dentro de cada estado, la más reciente", () => {
    expect(sortAccounts([inactive, active, oldPending, pending]).map((item) => item.id)).toEqual(["p", "p0", "a", "d"]);
  });

  it("filtra por estado sin cambiar el orden", () => {
    const sorted = sortAccounts([inactive, active, oldPending, pending]);
    expect(filterAccounts(sorted, "pendiente").map((item) => item.id)).toEqual(["p", "p0"]);
    expect(filterAccounts(sorted, "todas")).toHaveLength(4);
  });
});

describe("textos", () => {
  it("resume con plurales correctos", () => {
    expect(accountsSummary([pending, active, oldPending])).toBe("3 cuentas: 2 pendientes, 1 activa y 0 desactivadas");
    expect(accountsSummary([inactive])).toBe("1 cuenta: 0 pendientes, 0 activas y 1 desactivada");
  });

  it("cuenta las pendientes y prepara el contador de la cabecera", () => {
    expect(countPending([pending, active, oldPending])).toBe(2);
    expect(pendingLabel(0)).toBe("Cuentas");
    expect(pendingLabel(1)).toBe("Cuentas: 1 pendiente de aprobación");
    expect(pendingLabel(3)).toBe("Cuentas: 3 pendientes de aprobación");
    expect([pendingBadge(9), pendingBadge(10)]).toEqual(["9", "9+"]);
  });

  it("muestra el nombre o, sin él, el email", () => {
    expect(displayName(account({ name: "Ana Gómez" }))).toBe("Ana Gómez");
    expect(displayName(account({ name: null }))).toBe("ana@brasaland.com");
  });
});

describe("lib/cuentas/api", () => {
  const fetchMock = jest.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    global.fetch = fetchMock as unknown as typeof fetch;
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } }),
      ),
    );
  });

  function lastCall(): [string, RequestInit] {
    return fetchMock.mock.calls.at(-1) as [string, RequestInit];
  }

  it("lista, actualiza y borra por el intermediario", async () => {
    await listAccounts();
    expect(lastCall()[0]).toBe("/api/users");

    await updateAccount("p", { is_active: true, role: "manager", location_id: 3 });
    const [url, init] = lastCall();
    expect([url, init.method]).toEqual(["/api/users/p", "PUT"]);
    expect(JSON.parse(String(init.body))).toEqual({ is_active: true, role: "manager", location_id: 3 });

    await deleteAccount("p");
    expect([lastCall()[0], lastCall()[1].method]).toEqual(["/api/users/p", "DELETE"]);
  });
});

// Permisos por país (PR 10): el local fija el país de la cuenta, y un admin puede abrir el otro a un gerente.
describe("accountFormError", () => {
  it("no deja aprobar sin local, salvo a un admin", () => {
    expect(accountFormError("user", null, { approving: true, active: false })).toBe(APPROVAL_NEEDS_LOCATION);
    expect(accountFormError("manager", null, { approving: true, active: false })).toBe(APPROVAL_NEEDS_LOCATION);
    expect(accountFormError("admin", null, { approving: true, active: false })).toBeNull();
    expect(accountFormError("user", 3, { approving: true, active: false })).toBeNull();
  });

  it("no deja una cuenta activa que no es de admin sin local", () => {
    expect(accountFormError("manager", null, { approving: false, active: true })).toBe(LOCATION_REQUIRED);
    expect(accountFormError("admin", null, { approving: false, active: true })).toBeNull();
  });

  it("deja editar sin local una cuenta desactivada", () => {
    expect(accountFormError("user", null, { approving: false, active: false })).toBeNull();
  });
});

describe("extraCountriesFor", () => {
  it("abre el otro país solo a un gerente con local y la opción marcada", () => {
    expect(extraCountriesFor("manager", "CO", true)).toEqual(["US"]);
    expect(extraCountriesFor("manager", "US", true)).toEqual(["CO"]);
    expect(extraCountriesFor("manager", "CO", false)).toEqual([]);
    expect(extraCountriesFor("manager", undefined, true)).toEqual([]);
  });

  it("a un usuario o a un admin, nunca", () => {
    expect(extraCountriesFor("user", "CO", true)).toEqual([]);
    expect(extraCountriesFor("admin", "CO", true)).toEqual([]);
  });
});

describe("textos de los países", () => {
  it("nombra el otro país", () => {
    expect(otherCountryLabel("CO")).toBe("Ver también los datos de Estados Unidos");
    expect(otherCountryLabel("US")).toBe("Ver también los datos de Colombia");
  });

  it("marca en la lista los países abiertos", () => {
    expect(extraCountriesLabel(account({ role: "manager", extra_countries: ["US"] }))).toBe("+ Estados Unidos");
    expect(extraCountriesLabel(account({}))).toBeNull();
  });
});
