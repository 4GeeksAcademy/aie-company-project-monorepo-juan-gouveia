import type { Role } from "@/types/auth";

// Permisos por rol del backoffice (PR 7b, D6). La API aplica la misma matriz en cada router; aquí solo
// sirve para no mostrar lo que la API rechazaría con un 403.

export const ALL_ROLES: readonly Role[] = ["admin", "manager", "user"];
export const ADMINS_AND_MANAGERS: readonly Role[] = ["admin", "manager"];
export const ADMINS_ONLY: readonly Role[] = ["admin"];

// Sin usuario (la sesión aún no se comprobó) no hay permiso.
export function hasRole(role: Role | null | undefined, allowed: readonly Role[]): boolean {
  return role != null && allowed.includes(role);
}

// Alta, tarifa, estado y borrado de proveedores, y las compras (GET /purchases): admin o gerente.
export function canManageSuppliers(role: Role | null | undefined): boolean {
  return hasRole(role, ADMINS_AND_MANAGERS);
}

const ROLE_PLURALS: Record<Role, string> = {
  admin: "los administradores",
  manager: "los gerentes",
  user: "los usuarios",
};

// "Solo los administradores y los gerentes pueden usar esta herramienta." para la vista "sin permiso".
export function noPermissionMessage(allowed: readonly Role[]): string {
  const names = ALL_ROLES.filter((role) => allowed.includes(role)).map((role) => ROLE_PLURALS[role]);
  const who = names.length > 1 ? `${names.slice(0, -1).join(", ")} y ${names[names.length - 1]}` : names[0];
  return `Solo ${who} pueden usar esta herramienta.`;
}
