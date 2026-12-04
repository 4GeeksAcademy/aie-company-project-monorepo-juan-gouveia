"use client";

import Button from "@/components/Button";
import {
  accountStatus,
  displayName,
  extraCountriesLabel,
  ROLE_LABELS,
  SELF_HINT,
  STATUS_LABELS,
} from "@/lib/cuentas/accounts";
import { formatDate } from "@/lib/format";
import { locationName } from "@/lib/locations";
import type { Account, AccountStatus } from "@/types/accounts";
import type { Location } from "@/types/locations";

export type AccountAction = "approve" | "reject" | "edit" | "deactivate" | "reactivate";

interface AccountListProps {
  accounts: Account[];
  locations: Location[];
  // La cuenta del admin que mira la lista: no puede desactivarse.
  currentUserId: string;
  // Cuenta con una acción en curso (desactivar o reactivar); sus botones se bloquean.
  busyId: string | null;
  onAction: (account: Account, action: AccountAction) => void;
}

const STATUS_CLASS: Record<AccountStatus, string> = {
  pendiente: "border-amber-300 bg-amber-50 text-amber-900",
  activa: "border-green-300 bg-green-50 text-green-800",
  desactivada: "border-gray-300 bg-gray-100 text-gray-700",
};

// Tarjetas apiladas en móvil y columnas alineadas desde md, como el directorio de proveedores.
const COLUMNS = "md:grid md:grid-cols-[minmax(0,2fr)_7rem_minmax(0,1.2fr)_9rem_8rem_minmax(0,1.3fr)] md:gap-4";

export default function AccountList({ accounts, locations, currentUserId, busyId, onAction }: AccountListProps) {
  return (
    <div className="rounded-lg border border-red-200 bg-white shadow-md">
      <div
        aria-hidden="true"
        className={`hidden border-b border-red-200 px-4 py-2 text-xs font-semibold uppercase text-red-700 ${COLUMNS}`}
      >
        <span>Cuenta</span>
        <span>Rol</span>
        <span>Local</span>
        <span>Estado</span>
        <span>Alta</span>
        <span>Acciones</span>
      </div>

      <ul className="divide-y divide-red-100">
        {accounts.map((account) => {
          const status = accountStatus(account);
          const isSelf = account.id === currentUserId;
          const busy = busyId === account.id;
          return (
            <li key={account.id} className={`flex flex-col gap-3 px-4 py-4 md:items-center ${COLUMNS}`}>
              <div className="min-w-0">
                <p className="font-semibold text-black">
                  {displayName(account)}
                  {isSelf && <span className="font-normal text-gray-600"> (tú)</span>}
                </p>
                {account.name && <p className="break-all text-xs text-gray-600">{account.email}</p>}
              </div>

              <p className="text-sm text-black">
                <span className="font-semibold text-red-700 md:hidden">Rol: </span>
                {ROLE_LABELS[account.role]}
              </p>

              <p className="text-sm text-black">
                <span className="font-semibold text-red-700 md:hidden">Local: </span>
                {account.location_id === null ? (
                  <span className="text-gray-600">Sin local</span>
                ) : (
                  locationName(locations, account.location_id)
                )}
                {extraCountriesLabel(account) && (
                  <span className="block text-xs text-gray-600">{extraCountriesLabel(account)}</span>
                )}
              </p>

              <p>
                <span
                  className={`inline-block rounded border px-2 py-0.5 text-xs font-semibold ${STATUS_CLASS[status]}`}
                >
                  {STATUS_LABELS[status]}
                </span>
              </p>

              <p className="text-sm text-black">
                <span className="font-semibold text-red-700 md:hidden">Alta: </span>
                <time dateTime={account.created_at}>{formatDate(account.created_at)}</time>
              </p>

              <div className="flex flex-wrap gap-2">
                {status === "pendiente" ? (
                  <>
                    <Button onClick={() => onAction(account, "approve")} disabled={busy}>
                      Aprobar
                    </Button>
                    <Button variant="danger" onClick={() => onAction(account, "reject")} disabled={busy}>
                      Rechazar
                    </Button>
                  </>
                ) : (
                  <>
                    <Button variant="secondary" onClick={() => onAction(account, "edit")} disabled={busy}>
                      Editar
                    </Button>
                    {status === "activa" ? (
                      <Button
                        variant="secondary"
                        onClick={() => onAction(account, "deactivate")}
                        disabled={busy || isSelf}
                        title={isSelf ? SELF_HINT : undefined}
                      >
                        Desactivar
                      </Button>
                    ) : (
                      <Button variant="secondary" onClick={() => onAction(account, "reactivate")} disabled={busy}>
                        Reactivar
                      </Button>
                    )}
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
