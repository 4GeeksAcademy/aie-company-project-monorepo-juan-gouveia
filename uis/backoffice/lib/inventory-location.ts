import { formatQuantity } from "@/lib/inventory-labels";
import type { CurrentUser } from "@/types/auth";
import type { Ingredient, LocationStock, Unit } from "@/types/inventory";

// Stock por local en el backoffice (PR 5). La API decide quién mueve el stock de cada local
// (decisiones D4 y D5); estas funciones solo adaptan la pantalla a lo que la API va a permitir:
//
// - un admin elige cualquier local y puede ver el total de la cadena;
// - un gerente o un usuario con local trabaja con el suyo, fijo en los formularios y en la lista;
// - sin local asignado no se registran órdenes: se muestra a quién pedirlo.

export type AccountScope =
  | { kind: "any" }
  | { kind: "fixed"; locationId: number }
  | { kind: "none" };

export function accountScope(user: Pick<CurrentUser, "role" | "location_id"> | null): AccountScope {
  if (user?.role === "admin") return { kind: "any" };
  if (user?.location_id) return { kind: "fixed", locationId: user.location_id };
  return { kind: "none" };
}

// Quién cambia los mínimos de un local (D5): el admin, de cualquiera; el gerente, del suyo.
export function canEditMinimums(user: Pick<CurrentUser, "role" | "location_id"> | null, locationId: number): boolean {
  if (user?.role === "admin") return true;
  return user?.role === "manager" && user.location_id === locationId;
}

export const NO_LOCATION_MESSAGE =
  "Tu cuenta no tiene un local asignado, así que no puede registrar órdenes ni cambiar mínimos. " +
  "Pide a un administrador que te asigne tu local.";

// El stock del ingrediente en un local, si la API lo trajo.
export function locationStockOf(ingredient: Ingredient, locationId: number): LocationStock | undefined {
  return ingredient.stock_by_location.find((item) => item.location_id === locationId);
}

// "40 kg (el de su unidad)" o "60 kg (fijado para este local)".
export function minimumText(location: LocationStock, unit: Unit): string {
  const source = location.min_source === "configured" ? "fijado para este local" : "el de su unidad";
  return `${formatQuantity(location.min_quantity, unit)} (${source})`;
}

// Stock negativo (D2): salidas registradas cuando la regla del 400 comparaba con el total.
export const INHERITED_NEGATIVE_NOTICE =
  "Más salidas que entradas en este local: son órdenes registradas antes del stock por local, cuando " +
  "una salida podía usar el stock de otro local.";

// Texto del mínimo para validar lo escrito en el editor: un número mayor que 0, con punto o coma.
export function parseMinimum(text: string): number | null {
  const value = Number(text.trim().replace(",", "."));
  return text.trim() !== "" && Number.isFinite(value) && value > 0 ? value : null;
}
