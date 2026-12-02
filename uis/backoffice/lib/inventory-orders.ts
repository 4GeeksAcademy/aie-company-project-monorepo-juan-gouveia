import type { IngredientEntry, IngredientExit, OrdersQuery, OrdersResponse } from "@/types/inventory";

// Una fila del historial: la API devuelve las entradas y las salidas en listas separadas, y el
// historial las muestra juntas. `kind` dice de cuál viene cada una.
export type OrderRow =
  | { kind: "entry"; key: string; order: IngredientEntry }
  | { kind: "exit"; key: string; order: IngredientExit };

// Entradas y salidas en una sola lista, de la más reciente a la más antigua. Los ids de entradas y
// salidas son secuencias distintas, así que la clave de React lleva el tipo delante ("entry-5").
// Con la misma fecha, se mantiene el orden de la API (sort es estable): entradas antes que salidas y
// el id mayor antes, el mismo desempate con el que la API corta las páginas.
export function mergeOrders({ inbound, outbound }: OrdersResponse): OrderRow[] {
  const rows: OrderRow[] = [
    ...inbound.map((order) => ({ kind: "entry" as const, key: `entry-${order.id}`, order })),
    ...outbound.map((order) => ({ kind: "exit" as const, key: `exit-${order.id}`, order })),
  ];
  return rows.sort((a, b) => Date.parse(b.order.created_at) - Date.parse(a.order.created_at));
}

// Filtros del historial: tipo de orden ("" = todas) y texto que se busca en el nombre o el SKU del
// ingrediente. Los aplica la API (`type` y `q`), sin distinguir mayúsculas ni tildes ("platano"
// encuentra "Plátano maduro").
export interface OrderFilters {
  kind: "" | OrderRow["kind"];
  ingredient: string;
}

export const NO_ORDER_FILTERS: OrderFilters = { kind: "", ingredient: "" };

const KIND_TO_TYPE = { entry: "inbound", exit: "outbound" } as const;

// Filtros del historial → parámetros de GET /inventory/orders (sin la página).
export function toOrdersQuery({ kind, ingredient }: OrderFilters): OrdersQuery {
  const query: OrdersQuery = {};
  if (kind) query.type = KIND_TO_TYPE[kind];
  const text = ingredient.trim();
  if (text) query.q = text;
  return query;
}

// Desglose del recuento ("N órdenes: X entradas y Y salidas"). La API solo da el total combinado;
// sin filtro de tipo, las entradas salen de una petición aparte (`inboundTotal`) y las salidas son el
// resto. Si esa petición falló (`null`), no hay desglose.
export function splitCounts(
  kind: OrderFilters["kind"],
  total: number,
  inboundTotal: number | null
): { entries: number; exits: number } | null {
  if (kind === "entry") return { entries: total, exits: 0 };
  if (kind === "exit") return { entries: 0, exits: total };
  if (inboundTotal === null) return null;
  const entries = Math.min(inboundTotal, total);
  return { entries, exits: total - entries };
}

// Añade una página a las filas cargadas. Si se registró una orden entre dos peticiones, la página
// siguiente repite la última fila de la anterior: las repetidas se descartan por su clave (tipo e id).
export function appendRows(current: OrderRow[], next: OrderRow[]): OrderRow[] {
  const seen = new Set(current.map((row) => row.key));
  return [...current, ...next.filter((row) => !seen.has(row.key))];
}
