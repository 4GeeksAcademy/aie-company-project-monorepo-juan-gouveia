import { useCallback } from "react";
import { useAsyncData } from "@/hooks/useAsyncData";
import { deleteAccount, listAccounts, notifyAccountsChanged, updateAccount } from "@/lib/cuentas/api";
import type { AccountChanges, UpdatedAccount } from "@/types/accounts";

// Cuentas de la pantalla /cuentas, con las acciones del admin. Cada acción espera a la API y después
// actualiza la fila (o la quita, al rechazar) sin volver a pedir la lista, y avisa al contador de la cabecera.
// Si la API falla, la acción lanza el error para que el formulario lo muestre.
export function useAccounts() {
  const { state, reload, setData } = useAsyncData(listAccounts, "No se pudieron cargar las cuentas.");

  const save = useCallback(
    async (id: string, changes: AccountChanges): Promise<UpdatedAccount> => {
      const updated = await updateAccount(id, changes);
      // La respuesta no trae el nombre del perfil: se conserva el de la fila.
      setData((accounts) => accounts.map((account) => (account.id === id ? { ...account, ...updated } : account)));
      notifyAccountsChanged();
      return updated;
    },
    [setData],
  );

  const reject = useCallback(
    async (id: string): Promise<void> => {
      await deleteAccount(id);
      setData((accounts) => accounts.filter((account) => account.id !== id));
      notifyAccountsChanged();
    },
    [setData],
  );

  return { fetchState: state, reload, save, reject };
}
