"use client";

import { useState } from "react";
import Button from "@/components/Button";
import Modal from "@/components/Modal";
import FormAlert from "@/components/auth/FormAlert";
import { displayName } from "@/lib/cuentas/accounts";
import { toUserMessage } from "@/lib/error-message";
import type { Account } from "@/types/accounts";

interface RejectAccountModalProps {
  account: Account;
  onReject: () => Promise<void>;
  onClose: () => void;
}

// Confirmación antes de rechazar: rechazar borra la cuenta y no se puede deshacer (D5).
export default function RejectAccountModal({ account, onReject, onClose }: RejectAccountModalProps) {
  const [rejecting, setRejecting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleReject() {
    setRejecting(true);
    setError(null);
    try {
      await onReject();
    } catch (err) {
      setError(toUserMessage(err, "No se pudo rechazar la cuenta."));
      setRejecting(false);
    }
  }

  return (
    <Modal title="Rechazar cuenta" onClose={onClose} busy={rejecting}>
      <div className="flex flex-col gap-4 text-sm text-black">
        <p>
          Se borrará la cuenta de <span className="font-semibold break-all">{displayName(account)}</span>
          {account.name && <> ({account.email})</>}. No se puede deshacer. Le avisaremos por correo de que su solicitud
          no fue aprobada.
        </p>
        {error && <FormAlert>{error}</FormAlert>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" size="md" onClick={onClose} disabled={rejecting}>
            Cancelar
          </Button>
          <Button variant="danger" size="md" onClick={() => void handleReject()} disabled={rejecting}>
            {rejecting ? "Rechazando..." : "Rechazar y borrar"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
