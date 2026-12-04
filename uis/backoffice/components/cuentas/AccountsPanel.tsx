"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import EmptyMessage from "@/components/EmptyMessage";
import ErrorMessage from "@/components/ErrorMessage";
import LabeledSelect from "@/components/LabeledSelect";
import LoadingMessage from "@/components/LoadingMessage";
import RetryableError from "@/components/RetryableError";
import FormAlert from "@/components/auth/FormAlert";
import AccountFormModal from "@/components/cuentas/AccountFormModal";
import AccountList, { type AccountAction } from "@/components/cuentas/AccountList";
import RejectAccountModal from "@/components/cuentas/RejectAccountModal";
import { useAccounts } from "@/hooks/useAccounts";
import { useLocations } from "@/hooks/useLocations";
import { useSession } from "@/hooks/useSession";
import {
  accountsSummary,
  ADMIN_ONLY_MESSAGE,
  displayName,
  filterAccounts,
  FILTER_OPTIONS,
  parseFilter,
  sortAccounts,
} from "@/lib/cuentas/accounts";
import { toUserMessage } from "@/lib/error-message";
import type { Account, AccountFilter } from "@/types/accounts";

// Pantalla /cuentas (PR 7b, D5): solo administradores. Quien no lo es ve el aviso sin llegar a pedir la
// lista (la API también responde 403).
export default function AccountsPanel() {
  const { user } = useSession();
  if (user?.role !== "admin") return <ErrorMessage>{ADMIN_ONLY_MESSAGE}</ErrorMessage>;
  return <AccountsManager currentUserId={user.id} />;
}

// Modal abierto: aprobar o editar (rol y local) o confirmar el rechazo.
type OpenModal = { account: Account; action: "approve" | "edit" | "reject" } | null;

type Notice = { tone: "success" | "error"; text: string } | null;

function AccountsManager({ currentUserId }: { currentUserId: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const filter = parseFilter(searchParams.get("estado"));

  const { fetchState, reload, save, reject } = useAccounts();
  const { locations } = useLocations();
  const [modal, setModal] = useState<OpenModal>(null);
  const [notice, setNotice] = useState<Notice>(null);
  // Cuenta que se está desactivando o reactivando (sin modal).
  const [busyId, setBusyId] = useState<string | null>(null);

  // El filtro vive en la URL: el enlace del correo a los admins abre /cuentas?estado=pendiente.
  function changeFilter(value: AccountFilter) {
    setNotice(null);
    router.replace(value === "todas" ? pathname : `${pathname}?estado=${value}`, { scroll: false });
  }

  async function toggleActive(account: Account, isActive: boolean) {
    setBusyId(account.id);
    setNotice(null);
    try {
      await save(account.id, { is_active: isActive });
      setNotice({
        tone: "success",
        text: `Cuenta de ${displayName(account)} ${isActive ? "reactivada" : "desactivada"}.`,
      });
    } catch (err) {
      setNotice({ tone: "error", text: toUserMessage(err, "No se pudo cambiar el estado de la cuenta.") });
    } finally {
      setBusyId(null);
    }
  }

  function handleAction(account: Account, action: AccountAction) {
    setNotice(null);
    if (action === "deactivate" || action === "reactivate") {
      void toggleActive(account, action === "reactivate");
    } else {
      setModal({ account, action });
    }
  }

  const accounts = fetchState.status === "success" ? fetchState.data : [];
  const shown = filterAccounts(sortAccounts(accounts), filter);

  return (
    <div className="flex flex-col gap-4">
      <LabeledSelect label="Estado" value={filter} options={FILTER_OPTIONS} onChange={changeFilter} />

      {notice && <FormAlert tone={notice.tone}>{notice.text}</FormAlert>}

      {fetchState.status === "loading" && <LoadingMessage>Cargando cuentas...</LoadingMessage>}

      {fetchState.status === "error" && <RetryableError onRetry={reload}>{fetchState.message}</RetryableError>}

      {fetchState.status === "success" && (
        <>
          <p className="text-sm text-black" aria-live="polite">
            {accountsSummary(accounts)}.
          </p>
          {shown.length === 0 ? (
            <EmptyMessage>
              {filter === "pendiente" ? "No hay cuentas pendientes de aprobación." : "Ninguna cuenta en este estado."}
            </EmptyMessage>
          ) : (
            <AccountList
              accounts={shown}
              locations={locations}
              currentUserId={currentUserId}
              busyId={busyId}
              onAction={handleAction}
            />
          )}
        </>
      )}

      {modal && modal.action !== "reject" && (
        <AccountFormModal
          account={modal.account}
          mode={modal.action}
          isSelf={modal.account.id === currentUserId}
          locations={locations}
          onClose={() => setModal(null)}
          onSave={async (changes) => {
            await save(modal.account.id, changes);
            setModal(null);
            setNotice({
              tone: "success",
              text:
                modal.action === "approve"
                  ? `Cuenta de ${displayName(modal.account)} aprobada. Le avisaremos por correo.`
                  : `Cuenta de ${displayName(modal.account)} actualizada.`,
            });
          }}
        />
      )}

      {modal?.action === "reject" && (
        <RejectAccountModal
          account={modal.account}
          onClose={() => setModal(null)}
          onReject={async () => {
            await reject(modal.account.id);
            setModal(null);
            setNotice({ tone: "success", text: `Cuenta de ${displayName(modal.account)} rechazada y borrada.` });
          }}
        />
      )}
    </div>
  );
}
