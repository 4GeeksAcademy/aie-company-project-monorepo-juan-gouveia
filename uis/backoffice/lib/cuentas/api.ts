import { apiJson, jsonBody } from "@/lib/api-client";
import type { Account, AccountChanges, UpdatedAccount } from "@/types/accounts";

// Rutas de cuentas de la API, por el intermediario (/api/users → /api/v1/users). Todas son de admin.
const USERS_PATH = "/users";

// GET /users: todas las cuentas con el nombre de su perfil.
export function listAccounts(): Promise<Account[]> {
  return apiJson(USERS_PATH, { fallback: "no se pudieron cargar las cuentas" });
}

// PUT /users/{id}: rol, estado o local. Activar una cuenta pendiente la aprueba y la API avisa por correo a
// quien se registró.
export function updateAccount(id: string, changes: AccountChanges): Promise<UpdatedAccount> {
  return apiJson(`${USERS_PATH}/${id}`, {
    fallback: "no se pudo guardar la cuenta",
    ...jsonBody("PUT", changes),
  });
}

// DELETE /users/{id}: borrar una cuenta pendiente es rechazarla; la API avisa por correo antes de borrarla.
export function deleteAccount(id: string): Promise<UpdatedAccount> {
  return apiJson(`${USERS_PATH}/${id}`, { fallback: "no se pudo rechazar la cuenta", method: "DELETE" });
}

// --- Aviso entre la pantalla y el contador de la cabecera ---------------------------------------
// Cuando /cuentas aprueba o rechaza una cuenta, el contador de pendientes se vuelve a pedir sin esperar
// a la siguiente navegación.

const ACCOUNTS_CHANGED = "brasaland:accounts-changed";

export function notifyAccountsChanged(): void {
  window.dispatchEvent(new Event(ACCOUNTS_CHANGED));
}

export function onAccountsChanged(listener: () => void): () => void {
  window.addEventListener(ACCOUNTS_CHANGED, listener);
  return () => window.removeEventListener(ACCOUNTS_CHANGED, listener);
}
