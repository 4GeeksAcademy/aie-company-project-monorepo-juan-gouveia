import type { IncidentFilters, IncidentListItem, IncidentPage } from "@/types/incident-manager";

// Páginas del listado del gestor: la API devuelve 50 incidencias desde `offset` y el total en
// X-Total-Count; "Mostrar más" añade la página siguiente a las ya cargadas.
//
// Lo único que cambia en una incidencia desde el gestor es su estado. Con el filtro de estado activo,
// una incidencia que cambia de estado sigue en pantalla (no se pliega la lista), pero en la API ya no
// cumple el filtro: deja de contar en el total y en los `offset`. Por eso el `offset` siguiente cuenta
// solo las cargadas que siguen cumpliéndolo; si contara todas, la página siguiente se saltaría una.

function stillMatches(incident: IncidentListItem, filters: IncidentFilters): boolean {
  return !filters.status || incident.status === filters.status;
}

// Posición desde la que pedir la página siguiente.
export function nextOffset(items: IncidentListItem[], filters: IncidentFilters): number {
  return items.filter((incident) => stillMatches(incident, filters)).length;
}

// Total que se muestra: el de la API más las incidencias en pantalla que ya no cumplen el filtro.
// Así "Mostrando X de Y" nunca da X > Y, y quedan más páginas mientras X < Y. `page.total` debe
// descontar ya esas incidencias, como lo haría la API: `replaceInPage` lo mantiene así.
export function shownTotal(page: IncidentPage, filters: IncidentFilters): number {
  return page.total + page.items.length - nextOffset(page.items, filters);
}

// Sustituye una incidencia cargada (cambio de estado, su reversión o la respuesta de la API) y ajusta
// el total como lo haría la API: −1 si deja de cumplir el filtro, +1 si vuelve a cumplirlo. Sin ese
// ajuste, el total de la carga anterior al cambio contaría dos veces la que salió del filtro.
export function replaceInPage(page: IncidentPage, updated: IncidentListItem, filters: IncidentFilters): IncidentPage {
  const previous = page.items.find((incident) => incident.id === updated.id);
  if (!previous) return page;
  const delta = Number(stillMatches(updated, filters)) - Number(stillMatches(previous, filters));
  return {
    items: page.items.map((incident) => (incident.id === updated.id ? updated : incident)),
    total: page.total + delta,
  };
}

// Añade una página a las cargadas. Si se registró una incidencia entre dos peticiones, la página
// siguiente repite la última fila de la anterior: las repetidas se descartan por `id`.
export function appendPage(current: IncidentPage, next: IncidentPage): IncidentPage {
  const seen = new Set(current.items.map((incident) => incident.id));
  return {
    items: [...current.items, ...next.items.filter((incident) => !seen.has(incident.id))],
    total: next.total,
  };
}
