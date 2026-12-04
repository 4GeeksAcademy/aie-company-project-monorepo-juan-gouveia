"use client";

import { useState } from "react";
import Button from "@/components/Button";
import LabeledSelect from "@/components/LabeledSelect";
import Modal from "@/components/Modal";
import FormAlert from "@/components/auth/FormAlert";
import {
  accountFormError,
  displayName,
  extraCountriesFor,
  otherCountryLabel,
  ROLE_LABELS,
  SELF_HINT,
} from "@/lib/cuentas/accounts";
import { findLocation, locationOptions } from "@/lib/locations";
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

// Sin local: solo un admin, que ve los dos países y trabaja con cualquier local (PR 10).
const NO_LOCATION = "";

export default function AccountFormModal({ account, mode, isSelf, locations, onSave, onClose }: AccountFormModalProps) {
  const [role, setRole] = useState<Role>(account.role);
  const [location, setLocation] = useState(account.location_id === null ? NO_LOCATION : String(account.location_id));
  // El otro país, abierto por un admin (PR 10): solo para gerentes.
  const [otherOpen, setOtherOpen] = useState(account.extra_countries.length > 0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const approving = mode === "approve";
  const chosen = findLocation(locations, location);

  async function handleSubmit(e: React.SubmitEvent<HTMLFormElement>) {
    e.preventDefault();
    const locationId = location === NO_LOCATION ? null : Number(location);
    const invalid = accountFormError(role, locationId, { approving, active: account.is_active });
    if (invalid) {
      setError(invalid);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave({
        role,
        location_id: locationId,
        extra_countries: extraCountriesFor(role, chosen?.country, otherOpen),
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
            Elige su rol y su local; el local es obligatorio, porque fija el país cuyos datos verá. Al aprobarla
            podrá iniciar sesión, y le avisaremos por correo con estos datos.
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
          placeholder={role === "admin" ? "Sin local asignado" : "Elige un local"}
          disabled={saving}
          fullWidth
        >
          <span className="text-xs text-gray-600">
            Gerentes y usuarios ven solo los datos del país de su local y registran órdenes del inventario de él. Un
            administrador puede quedarse sin local: ve los dos países.
          </span>
        </LabeledSelect>

        {role === "manager" && chosen && (
          <label className="flex items-start gap-2 text-sm text-black">
            <input
              type="checkbox"
              checked={otherOpen}
              onChange={(e) => setOtherOpen(e.target.checked)}
              disabled={saving}
              className="mt-0.5 h-4 w-4 accent-red-700"
            />
            <span>
              {otherCountryLabel(chosen.country)}
              <span className="block text-xs text-gray-600">
                Con los mismos permisos de gerente que en su país. Un usuario nunca ve otro país.
              </span>
            </span>
          </label>
        )}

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
