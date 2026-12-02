/**
 * @jest-environment jsdom
 */
// Buscador del historial: el texto llega a la API cuando se deja de escribir (hooks/useDebouncedValue.ts).
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;

beforeEach(() => {
  jest.useFakeTimers();
  root = createRoot(document.createElement("div"));
});

afterEach(() => {
  act(() => root.unmount());
  jest.useRealTimers();
});

function renderHook() {
  const seen: { current: string | null } = { current: null };
  function Probe({ value }: { value: string }) {
    seen.current = useDebouncedValue(value, 300);
    return null;
  }
  const render = (value: string) => act(() => root.render(createElement(Probe, { value })));
  return { seen, render };
}

test("empieza con el valor inicial", () => {
  const { seen, render } = renderHook();
  render("");
  expect(seen.current).toBe("");
});

test("solo cambia tras 300 ms sin pulsaciones, con el último texto", () => {
  const { seen, render } = renderHook();
  render("");
  render("p");
  act(() => jest.advanceTimersByTime(200));
  render("pl");
  act(() => jest.advanceTimersByTime(299));
  expect(seen.current).toBe("");

  act(() => jest.advanceTimersByTime(1));
  expect(seen.current).toBe("pl");
});
