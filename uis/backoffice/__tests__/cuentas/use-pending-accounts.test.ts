/**
 * @jest-environment jsdom
 */
// Contador de cuentas pendientes de la cabecera (PR 7b, D4b). Se monta con react-dom y `act`, como
// use-async-data.test.ts; `listAccounts` está simulado.
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { usePendingAccounts } from "@/hooks/usePendingAccounts";
import { listAccounts, notifyAccountsChanged } from "@/lib/cuentas/api";

jest.mock("next/navigation", () => ({ usePathname: () => "/" }));
jest.mock("@/lib/cuentas/api", () => ({
  ...jest.requireActual("@/lib/cuentas/api"),
  listAccounts: jest.fn(),
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const listMock = listAccounts as jest.MockedFunction<typeof listAccounts>;
const pending = { pending_approval: true } as Awaited<ReturnType<typeof listAccounts>>[number];
const approved = { pending_approval: false } as Awaited<ReturnType<typeof listAccounts>>[number];

let root: Root;

beforeEach(() => {
  listMock.mockReset();
  root = createRoot(document.createElement("div"));
});

afterEach(() => {
  act(() => root.unmount());
});

async function render(enabled: boolean) {
  const result: { current: number | null } = { current: null };
  function Probe() {
    result.current = usePendingAccounts(enabled);
    return null;
  }
  await act(async () => root.render(createElement(Probe)));
  return result;
}

it("sin ser admin no pide la lista ni muestra contador", async () => {
  const result = await render(false);

  expect(listMock).not.toHaveBeenCalled();
  expect(result.current).toBeNull();
});

it("un admin ve cuántas cuentas esperan aprobación", async () => {
  listMock.mockResolvedValue([pending, approved, pending]);

  const result = await render(true);

  expect(result.current).toBe(2);
});

it("se vuelve a pedir cuando /cuentas aprueba o rechaza una cuenta", async () => {
  listMock.mockResolvedValueOnce([pending]).mockResolvedValueOnce([]);
  const result = await render(true);
  expect(result.current).toBe(1);

  await act(async () => notifyAccountsChanged());

  expect(listMock).toHaveBeenCalledTimes(2);
  expect(result.current).toBe(0);
});

it("si la API falla, el contador no se muestra", async () => {
  listMock.mockRejectedValue(new Error("sin conexión"));

  const result = await render(true);

  expect(result.current).toBeNull();
});
