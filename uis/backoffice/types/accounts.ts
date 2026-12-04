// Cuentas del backoffice para la pantalla /cuentas (PR 7b, decisión D5): solo administradores.
import type { Role } from "@/types/auth";
import type { Country } from "@/types/inventory";

// Una cuenta de GET /users (`UserListItem`): los datos públicos de la cuenta y el nombre de su perfil.
export interface Account {
  id: string;
  email: string;
  is_active: boolean;
  role: Role;
  // Local de la cuenta (1–14) o null.
  location_id: number | null;
  // Se registró y espera a que un admin la apruebe (activándola) o la rechace (borrándola).
  pending_approval: boolean;
  // Países que un admin le abrió además del de su local (PR 10; solo gerentes).
  extra_countries: Country[];
  created_at: string;
  name: string | null;
}

// Estado que muestra la pantalla. "pendiente" y "desactivada" son las dos inactivas: la API las distingue
// con `pending_approval`.
export type AccountStatus = "pendiente" | "activa" | "desactivada";

// Filtro de la lista: un estado o todas.
export type AccountFilter = AccountStatus | "todas";

// Cuerpo de PUT /users/{id} que usa la pantalla: solo campos de admin.
export interface AccountChanges {
  role?: Role;
  is_active?: boolean;
  location_id?: number | null;
  extra_countries?: Country[];
}

// Respuesta de PUT /users/{id} (`UserPublic`): la cuenta sin el nombre del perfil.
export type UpdatedAccount = Omit<Account, "name">;
