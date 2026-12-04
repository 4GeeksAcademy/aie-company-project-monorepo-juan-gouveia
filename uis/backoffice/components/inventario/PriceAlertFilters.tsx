"use client";

import Button from "@/components/Button";
import LabeledSelect from "@/components/LabeledSelect";
import { useSession } from "@/hooks/useSession";
import { seesSeveralCountries } from "@/lib/auth/countries";
import { COUNTRY_DESCRIPTIONS } from "@/lib/inventory-labels";
import {
  DIRECTION_OPTIONS,
  WINDOW_OPTIONS,
  type PriceAlertFilters as Filters,
} from "@/lib/inventory-price-alerts";
import type { Country, PriceAlertDirection } from "@/types/inventory";

interface PriceAlertFiltersProps {
  filters: Filters;
  onChange: (filters: Filters) => void;
  onReset: () => void;
  // true si los filtros no son los de entrada (30 días, los dos países, subidas).
  changed: boolean;
}

// Filtros de las alertas de precio: periodo (7, 30 o 90 días), país y sentido. Los aplica la API
// (GET /inventory/price-alerts?days=&country=&direction=). El país solo se ofrece a quien ve los dos (PR 10):
// al resto, la API ya le da solo el suyo.
export default function PriceAlertFilters({ filters, onChange, onReset, changed }: PriceAlertFiltersProps) {
  const { user } = useSession();
  return (
    <div className="flex flex-wrap items-end gap-3">
      <LabeledSelect
        label="Periodo"
        value={String(filters.days)}
        options={WINDOW_OPTIONS}
        onChange={(value) => onChange({ ...filters, days: Number(value) as Filters["days"] })}
      />
      {seesSeveralCountries(user) && (
        <LabeledSelect
          label="País"
          value={filters.country}
          options={COUNTRY_DESCRIPTIONS}
          placeholder="Los dos"
          onChange={(value: Country | "") => onChange({ ...filters, country: value })}
        />
      )}
      <LabeledSelect
        label="Variación"
        value={filters.direction}
        options={DIRECTION_OPTIONS}
        onChange={(value: PriceAlertDirection) => onChange({ ...filters, direction: value })}
      />
      <Button variant="secondary" onClick={onReset} disabled={!changed}>
        Restablecer
      </Button>
    </div>
  );
}
