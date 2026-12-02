// Páginas del gestor de incidencias (lib/gestor-incidencias/pages.ts): el `offset` de la página
// siguiente, el total que se muestra y la unión de páginas sin repetidas.
import { appendPage, nextOffset, replaceInPage, shownTotal } from "@/lib/gestor-incidencias/pages";
import type { IncidentFilters, IncidentListItem, IncidentStatus } from "@/types/incident-manager";

const NO_FILTERS: IncidentFilters = { status: "", origin: "", branch: "" };
const OPEN_ONLY: IncidentFilters = { ...NO_FILTERS, status: "open" };

function incident(id: number, status: IncidentStatus = "open"): IncidentListItem {
  return {
    id,
    title: `Incidencia ${id}`,
    description: "Descripción",
    category: "other",
    status,
    origin: "internal",
    branch: "central",
    created_at: "2026-12-01T10:00:00+00:00",
    updated_at: "2026-12-01T10:00:00+00:00",
  };
}

describe("nextOffset", () => {
  test("sin filtro de estado, cuenta todas las cargadas", () => {
    const items = [incident(3), incident(2, "resolved"), incident(1)];

    expect(nextOffset(items, NO_FILTERS)).toBe(3);
  });

  test("con filtro de estado, no cuenta las que cambiaron de estado en pantalla", () => {
    // Filtro "open": la 2 se pasó a in_progress desde el gestor; en la API ya no está en la lista.
    const items = [incident(3), incident(2, "in_progress"), incident(1)];

    expect(nextOffset(items, OPEN_ONLY)).toBe(2);
  });
});

describe("shownTotal", () => {
  test("es el total de la API si todas siguen cumpliendo los filtros", () => {
    expect(shownTotal({ items: [incident(2), incident(1)], total: 120 }, OPEN_ONLY)).toBe(120);
  });

  test("suma las que siguen en pantalla aunque ya no cumplan el filtro", () => {
    // La API ya no cuenta la 2 (total 119), pero se ve: la lista tiene 120 filas.
    const page = { items: [incident(3), incident(2, "resolved"), incident(1)], total: 119 };

    expect(shownTotal(page, OPEN_ONLY)).toBe(120);
  });

  test("no queda ninguna página más cuando todo está cargado", () => {
    const page = { items: [incident(2), incident(1, "resolved")], total: 1 };

    expect(shownTotal(page, OPEN_ONLY)).toBe(page.items.length);
  });
});

describe("appendPage", () => {
  test("añade la página siguiente al final y toma su total", () => {
    const merged = appendPage({ items: [incident(4), incident(3)], total: 4 }, { items: [incident(2), incident(1)], total: 5 });

    expect(merged.items.map((item) => item.id)).toEqual([4, 3, 2, 1]);
    expect(merged.total).toBe(5);
  });

  test("descarta las repetidas por id (se registró una incidencia entre dos páginas)", () => {
    const merged = appendPage({ items: [incident(5), incident(4)], total: 4 }, { items: [incident(4), incident(3)], total: 5 });

    expect(merged.items.map((item) => item.id)).toEqual([5, 4, 3]);
  });

  test("conserva la versión cargada de una repetida (con su estado cambiado en pantalla)", () => {
    const merged = appendPage(
      { items: [incident(2, "in_progress")], total: 2 },
      { items: [incident(2, "open"), incident(1)], total: 2 }
    );

    expect(merged.items.map((item) => [item.id, item.status])).toEqual([
      [2, "in_progress"],
      [1, "open"],
    ]);
  });
});

describe("replaceInPage", () => {
  test("con filtro de estado, una que sale del filtro descuenta 1 del total y el total mostrado no cambia", () => {
    const page = { items: [incident(2), incident(1)], total: 806 };

    const changed = replaceInPage(page, incident(2, "in_progress"), OPEN_ONLY);

    expect(changed.items.map((item) => item.status)).toEqual(["in_progress", "open"]);
    expect(changed.total).toBe(805);
    expect(shownTotal(changed, OPEN_ONLY)).toBe(806);
  });

  test("al revertir el cambio vuelve a sumar 1", () => {
    const changed = replaceInPage({ items: [incident(2), incident(1)], total: 806 }, incident(2, "in_progress"), OPEN_ONLY);

    expect(replaceInPage(changed, incident(2, "open"), OPEN_ONLY).total).toBe(806);
  });

  test("la respuesta de la API con el mismo estado no vuelve a descontar", () => {
    const changed = replaceInPage({ items: [incident(2)], total: 10 }, incident(2, "in_progress"), OPEN_ONLY);

    expect(replaceInPage(changed, incident(2, "in_progress"), OPEN_ONLY).total).toBe(9);
  });

  test("sin filtro de estado, el total no cambia", () => {
    expect(replaceInPage({ items: [incident(2)], total: 10 }, incident(2, "resolved"), NO_FILTERS).total).toBe(10);
  });

  test("una incidencia que no está cargada no cambia nada", () => {
    const page = { items: [incident(2)], total: 10 };

    expect(replaceInPage(page, incident(7, "resolved"), OPEN_ONLY)).toBe(page);
  });
});
