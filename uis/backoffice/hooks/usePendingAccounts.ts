import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { countPending } from "@/lib/cuentas/accounts";
import { listAccounts, onAccountsChanged } from "@/lib/cuentas/api";

// Cuentas pendientes de aprobación, para el contador de la cabecera (PR 7b, D4b): por si el correo a los
// admins no llega o falta RESEND_API_KEY. Solo pide la lista si `enabled` (un admin).
//
// Se vuelve a pedir al navegar y cuando /cuentas aprueba o rechaza una cuenta. Si la API falla, el contador
// no se muestra (null): no es motivo para un error en la cabecera.
export function usePendingAccounts(enabled: boolean): number | null {
  const pathname = usePathname();
  const [count, setCount] = useState<number | null>(null);
  const [changes, setChanges] = useState(0);

  useEffect(() => {
    if (!enabled) return;
    return onAccountsChanged(() => setChanges((value) => value + 1));
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    listAccounts()
      .then((accounts) => {
        if (!cancelled) setCount(countPending(accounts));
      })
      .catch(() => {
        if (!cancelled) setCount(null);
      });
    return () => {
      cancelled = true;
    };
  }, [enabled, pathname, changes]);

  return enabled ? count : null;
}
