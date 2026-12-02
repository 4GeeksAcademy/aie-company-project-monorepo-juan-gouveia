import { useCallback, useEffect, useRef, useState } from "react";
import { useAsyncData } from "@/hooks/useAsyncData";
import { INCIDENT_PAGE_SIZE, listIncidents, updateIncidentStatus } from "@/lib/gestor-incidencias/api";
import { track } from "@/lib/telemetry";
import { pageExtendedProperties } from "@/lib/telemetry/navigation";
import { appendPage, nextOffset, shownTotal } from "@/lib/gestor-incidencias/pages";
import type { IncidentFilters, IncidentListItem, IncidentPage, IncidentStatus } from "@/types/incident-manager";
import { toUserMessage } from "@/lib/error-message";

const NO_FILTERS: IncidentFilters = { status: "", origin: "", branch: "" };

// Estado de "Mostrar más", ligado a los filtros con los que se pidió: con otros filtros vuelve a "idle".
type MoreState =
  | { filters: IncidentFilters; status: "idle" }
  | { filters: IncidentFilters; status: "loading" }
  | { filters: IncidentFilters; status: "error"; message: string };

// Listado del gestor de incidencias, por páginas de 50 que pide a la API (GET /incidents?limit=&offset=).
// Vuelve a pedir la primera página cuando cambia un filtro, sin recargar la página; los filtros los
// aplica la API. Si cambian los filtros antes de que llegue una respuesta, se descarta: useAsyncData lo
// hace con la primera página y `loadMore` con las siguientes.
export function useIncidents() {
  const [filters, setFilters] = useState<IncidentFilters>(NO_FILTERS);
  const load = useCallback(() => listIncidents(filters), [filters]);
  const { state, reload, setData } = useAsyncData<IncidentPage>(load, "No se pudieron cargar las incidencias.");
  const [more, setMore] = useState<MoreState>({ filters, status: "idle" });
  // Filtros vigentes, para que una página que llega tarde sepa si sigue siendo de esta lista.
  const filtersRef = useRef(filters);
  useEffect(() => {
    filtersRef.current = filters;
  }, [filters]);

  const hasFilters = Boolean(filters.status || filters.origin || filters.branch);
  const page = state.status === "success" ? state.data : null;
  const incidents = page?.items ?? [];
  const total = page ? shownTotal(page, filters) : 0;
  const moreState: MoreState = more.filters === filters ? more : { filters, status: "idle" };

  function updateFilter<K extends keyof IncidentFilters>(key: K, value: IncidentFilters[K]) {
    setFilters((prev) => ({ ...prev, [key]: value }));
  }

  function replaceIncident(updated: IncidentListItem) {
    setData((prev) => ({
      ...prev,
      items: prev.items.map((incident) => (incident.id === updated.id ? updated : incident)),
    }));
  }

  // Pide la página siguiente y la añade a las cargadas. Telemetría: `list_page_extended` con el total
  // de la API, al pulsar (como en las listas que se pintan por partes).
  async function loadMore() {
    if (!page || moreState.status === "loading" || incidents.length >= total) return;
    const requested = filters;
    const event = pageExtendedProperties("incident_manager", hasFilters, incidents.length + INCIDENT_PAGE_SIZE, total);
    if (event) track("list_page_extended", event);
    setMore({ filters: requested, status: "loading" });
    try {
      const next = await listIncidents(requested, { offset: nextOffset(incidents, requested) });
      if (filtersRef.current !== requested) return;
      setData((prev) => appendPage(prev, next));
      setMore({ filters: requested, status: "idle" });
    } catch (err) {
      if (filtersRef.current !== requested) return;
      setMore({
        filters: requested,
        status: "error",
        message: toUserMessage(err, "No se pudieron cargar más incidencias."),
      });
    }
  }

  // Cambio de estado optimista: la fila muestra el estado nuevo al momento. Si la API lo rechaza o
  // falla, la fila vuelve a ser exactamente la de antes y se devuelve el mensaje para avisar.
  async function changeStatus(incident: IncidentListItem, next: IncidentStatus): Promise<string | null> {
    replaceIncident({ ...incident, status: next });
    try {
      replaceIncident(await updateIncidentStatus(incident.id, next, incident));
      return null;
    } catch (err) {
      replaceIncident(incident);
      return toUserMessage(err, "No se pudo cambiar el estado. Inténtalo de nuevo.");
    }
  }

  return {
    filters,
    updateFilter,
    clearFilters: () => setFilters(NO_FILTERS),
    hasFilters,
    incidents,
    // Incidencias de la lista (las cargadas y las que faltan por pedir); el de la API, en `apiTotal`.
    total,
    apiTotal: page?.total ?? null,
    nextCount: Math.min(INCIDENT_PAGE_SIZE, total - incidents.length),
    loadMore,
    moreState,
    fetchState: state,
    changeStatus,
    reload,
  };
}
