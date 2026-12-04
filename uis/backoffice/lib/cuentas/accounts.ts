import { otherCountries } from "@/lib/auth/countries";
import { COUNTRY_DESCRIPTIONS } from "@/lib/inventory-labels";
import type { Account, AccountFilter, AccountStatus } from "@/types/accounts";
import type { Role } from "@/types/auth";
import type { Country } from "@/types/inventory";

// Reglas y textos de la pantalla /cuentas (PR 7b, decisión D5). Funciones puras: las prueba
// __tests__/cuentas/accounts.test.ts.

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Administrador",
  manager: "Gerente",
  user: "Usuario",
};

export const STATUS_LABELS: Record<AccountStatus, string> = {
  pendiente: "Pendiente de aprobación",
  activa: "Activa",
  desactivada: "Desactivada",
};

export const FILTER_OPTIONS: Record<AccountFilter, string> = {
  todas: "Todas",
  pendiente: "Pendientes",
  activa: "Activas",
  desactivada: "Desactivadas",
};

// Mensaje cuando quien abre /cuentas no es admin (la API también responde 403).
export const ADMIN_ONLY_MESSAGE = "Solo los administradores pueden gestionar las cuentas.";

// Por qué no se puede desactivar ni cambiar el rol de la propia cuenta (la API responde 403).
export const SELF_HINT = "No puedes desactivar tu cuenta ni quitarte el rol de administrador.";

export function accountStatus(account: Account): AccountStatus {
  if (account.pending_approval) return "pendiente";
  return account.is_active ? "activa" : "desactivada";
}

// El estado del filtro a partir de ?estado= (el enlace del correo a los admins usa "pendiente").
// Cualquier otro valor, o ninguno, muestra todas.
export function parseFilter(value: string | null): AccountFilter {
  // Object.hasOwn y no `in`: "toString" no es un estado.
  return value !== null && Object.hasOwn(FILTER_OPTIONS, value) ? (value as AccountFilter) : "todas";
}

const STATUS_ORDER: Record<AccountStatus, number> = { pendiente: 0, activa: 1, desactivada: 2 };

// Pendientes primero; dentro de cada estado, la más reciente primero.
export function sortAccounts(accounts: Account[]): Account[] {
  return [...accounts].sort(
    (a, b) =>
      STATUS_ORDER[accountStatus(a)] - STATUS_ORDER[accountStatus(b)] || b.created_at.localeCompare(a.created_at),
  );
}

export function filterAccounts(accounts: Account[], filter: AccountFilter): Account[] {
  return filter === "todas" ? accounts : accounts.filter((account) => accountStatus(account) === filter);
}

export function countPending(accounts: Account[]): number {
  return accounts.filter((account) => account.pending_approval).length;
}

// Resumen sobre la lista, con todas las cuentas (no solo las filtradas).
export function accountsSummary(accounts: Account[]): string {
  const counts = { pendiente: 0, activa: 0, desactivada: 0 };
  for (const account of accounts) counts[accountStatus(account)] += 1;
  return (
    `${plural(accounts.length, "cuenta")}: ${plural(counts.pendiente, "pendiente")}, ` +
    `${plural(counts.activa, "activa")} y ${plural(counts.desactivada, "desactivada")}`
  );
}

function plural(count: number, word: string): string {
  return `${count} ${count === 1 ? word : `${word}s`}`;
}

// Texto del contador de la cabecera, para el tooltip y los lectores de pantalla.
export function pendingLabel(count: number): string {
  if (count === 0) return "Cuentas";
  return count === 1 ? "Cuentas: 1 pendiente de aprobación" : `Cuentas: ${count} pendientes de aprobación`;
}

// El número que se ve en el contador: a partir de 10, "9+", para que quepa.
export function pendingBadge(count: number): string {
  return count > 9 ? "9+" : String(count);
}

export function displayName(account: Account): string {
  return account.name || account.email;
}

// --- Local y países (PR 10) --------------------------------------------------------------------

// Los mismos textos que la API (422 con el campo `location_id`).
export const APPROVAL_NEEDS_LOCATION = "Para aprobar una cuenta, asígnale un local.";
export const LOCATION_REQUIRED = "Una cuenta que no es de admin necesita un local: su país sale de él.";

// El error del formulario de /cuentas antes de enviarlo, o null. El país de una cuenta sale de su local: la
// API exige local para aprobar y para cualquier cuenta activa que no es de admin.
export function accountFormError(
  role: Role,
  locationId: number | null,
  { approving, active }: { approving: boolean; active: boolean },
): string | null {
  if (role === "admin" || locationId !== null) return null;
  if (approving) return APPROVAL_NEEDS_LOCATION;
  return active ? LOCATION_REQUIRED : null;
}

// `extra_countries` para PUT /users/{id}: el otro país, solo para un gerente con local y la opción marcada.
export function extraCountriesFor(role: Role, locationCountry: Country | undefined, otherOpen: boolean): Country[] {
  return role === "manager" && locationCountry && otherOpen ? otherCountries(locationCountry) : [];
}

// Texto de la opción del formulario: "Ver también los datos de Estados Unidos".
export function otherCountryLabel(locationCountry: Country): string {
  const names = otherCountries(locationCountry).map((country) => COUNTRY_DESCRIPTIONS[country]);
  return `Ver también los datos de ${names.join(" y ")}`;
}

// Junto al local en la lista: "+ Estados Unidos" si un admin le abrió otro país.
export function extraCountriesLabel(account: Pick<Account, "extra_countries">): string | null {
  if (account.extra_countries.length === 0) return null;
  return `+ ${account.extra_countries.map((country) => COUNTRY_DESCRIPTIONS[country]).join(", ")}`;
}
