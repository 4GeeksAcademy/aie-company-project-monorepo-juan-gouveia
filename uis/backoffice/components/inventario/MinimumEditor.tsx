"use client";

import { useId, useState } from "react";
import { toUserMessage } from "@/lib/error-message";
import { resetMinimum, setMinimum } from "@/lib/inventory";
import { minimumText, parseMinimum } from "@/lib/inventory-location";
import type { Ingredient, LocationStock } from "@/types/inventory";

interface MinimumEditorProps {
  ingredient: Ingredient;
  location: LocationStock;
  // El admin, o el gerente de este local (PR 5, D5). Los demás solo ven el mínimo.
  editable: boolean;
  // Tras guardar o quitar: la lista se vuelve a pedir para recalcular el nivel.
  onChanged: () => void;
}

const SMALL_BUTTON =
  "rounded-md border border-red-200 px-2 py-1 text-xs font-semibold text-red-700 hover:bg-red-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-700 disabled:opacity-60";

// Mínimo de un ingrediente en un local: "40 kg (el de su unidad)", con "Cambiar" y, si se fijó uno,
// "Usar el de la unidad". Al cambiarlo, un campo con la unidad y Guardar o Cancelar.
export default function MinimumEditor({ ingredient, location, editable, onChanged }: MinimumEditorProps) {
  const inputId = useId();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function start() {
    setText(String(location.min_quantity));
    setError(null);
    setEditing(true);
  }

  async function run(action: () => Promise<LocationStock>) {
    setSaving(true);
    setError(null);
    try {
      await action();
      setEditing(false);
      onChanged();
    } catch (err) {
      setError(toUserMessage(err, "No se pudo cambiar el mínimo."));
    } finally {
      setSaving(false);
    }
  }

  function save(e: React.SubmitEvent<HTMLFormElement>) {
    e.preventDefault();
    const value = parseMinimum(text);
    if (value === null) {
      setError(`Escribe un número mayor que 0, en ${ingredient.unit}.`);
      return;
    }
    void run(() => setMinimum(ingredient.id, location.location_id, value));
  }

  if (editing) {
    return (
      <form onSubmit={save} className="flex flex-col gap-1 text-sm">
        <label htmlFor={inputId} className="text-xs font-semibold text-red-700">
          Mínimo de {ingredient.name} ({ingredient.unit})
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <input
            id={inputId}
            value={text}
            onChange={(e) => setText(e.target.value)}
            inputMode="decimal"
            autoComplete="off"
            aria-invalid={Boolean(error)}
            disabled={saving}
            className="w-24 rounded-md border border-red-200 px-2 py-1 text-black focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-700"
          />
          <button type="submit" disabled={saving} className={SMALL_BUTTON}>
            {saving ? "Guardando..." : "Guardar"}
          </button>
          <button type="button" disabled={saving} onClick={() => setEditing(false)} className={SMALL_BUTTON}>
            Cancelar
          </button>
        </div>
        {error && (
          <p role="alert" className="text-xs text-red-700">
            {error}
          </p>
        )}
      </form>
    );
  }

  return (
    <div className="flex flex-col items-start gap-1 text-sm text-black">
      <span>{minimumText(location, ingredient.unit)}</span>
      {editable && (
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={start} disabled={saving} aria-label={`Cambiar el mínimo de ${ingredient.name}`} className={SMALL_BUTTON}>
            Cambiar
          </button>
          {location.min_source === "configured" && (
            <button
              type="button"
              disabled={saving}
              onClick={() => void run(() => resetMinimum(ingredient.id, location.location_id))}
              aria-label={`Usar para ${ingredient.name} el mínimo de su unidad`}
              className={SMALL_BUTTON}
            >
              Usar el de la unidad
            </button>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="text-xs text-red-700">
          {error}
        </p>
      )}
    </div>
  );
}
