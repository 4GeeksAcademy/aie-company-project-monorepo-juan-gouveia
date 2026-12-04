"use client";

import { useState } from "react";
import Button from "@/components/Button";
import LabeledSelect from "@/components/LabeledSelect";
import Modal from "@/components/Modal";
import FormAlert from "@/components/auth/FormAlert";
import { displayName, ROLE_LABELS, SELF_HINT } from "@/lib/cuentas/accounts";
import { locationOptions } from "@/lib/locations";
import { toUserMessage } from "@/lib/error-message";
import type { Account, AccountChanges } from "@/types/accounts";
import type { Role } from "@/types/auth";
import type { Location } from "@/types/locations";

interface AccountFormModalProps {
  account: Account;
  // "approve": activa una cuenta pendiente con el rol y el local elegidos. "edit": cambia rol y local.
  mode: "approve" | "edit";
  // La cuenta es la del admin que la edita: no puede quitarse el rol de admin.
  isSelf: boolean;
  locations: Location[];
  onSave: (changes: AccountChanges) => Promise<unknown>;
  onClose: () => void;
}

// Sin local: la cuenta no registra órdenes del inventario (los admins trabajan con cualquier local).
const NO_LOCATION = "";

export default function AccountFormModal({ account, mode, isSelf, locations, onSave, onClose }: AccountFormModalProps) {
  const [role, setRole] = useState<Role>(account.role);
  const [location, setLocation] = useState(account.location_id === null ? NO_LOCATION : String(account.location_id));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const approving = mode === "approve";

  async function handleSubmit(e: React.SubmitEvent<HTMLFormElement>) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await onSave({
        role,
        location_id: location === NO_LOCATION ? null : Number(location),
        ...(approving && { is_active: true }),
      });
    } catch (err) {
      setError(toUserMessage(err, approving ? "No se pudo aprobar la cuenta." : "No se pudo guardar la cuenta."));
      setSaving(false);
    }
  }

  return (
    <Modal title={approving ? "Aprobar cuenta" : "Editar cuenta"} onClose={onClose} busy={saving}>
      <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
        <p className="text-sm text-black">
          <span className="font-semibold">{displayName(account)}</span>
          {account.name && <span className="block break-all text-gray-600">{account.email}</span>}
        </p>
        {approving && (
          <p className="text-sm text-black">
            Elige su rol y su local. Al aprobarla podrá iniciar sesión, y le avisaremos por correo con estos datos.
          </p>
        )}

        {error && <FormAlert>{error}</FormAlert>}

        <LabeledSelect
          label="Rol"
          value={role}
          options={ROLE_LABELS}
          onChange={setRole}
          disabled={saving || isSelf}
          fullWidth
        >
          {isSelf && <span className="text-xs text-gray-600">{SELF_HINT}</span>}
        </LabeledSelect>

        <LabeledSelect
          label="Local"
          value={location}
          options={locationOptions(locations)}
          onChange={setLocation}
          placeholder="Sin local asignado"
          disabled={saving}
          fullWidth
        >
          <span className="text-xs text-gray-600">
            Gerentes y usuarios solo registran órdenes del inventario de su local; sin local, ninguna.
          </span>
        </LabeledSelect>

        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" size="md" onClick={onClose} disabled={saving}>
            Cancelar
          </Button>
          <Button type="submit" size="md" disabled={saving}>
            {saving ? "Guardando..." : approving ? "Aprobar cuenta" : "Guardar cambios"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
