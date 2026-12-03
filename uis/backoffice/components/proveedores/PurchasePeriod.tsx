import LabeledSelect from "@/components/LabeledSelect";
import { PERIOD_OPTIONS, type PeriodOption } from "@/lib/proveedores/purchases";

interface PurchasePeriodProps {
  value: PeriodOption;
  onChange: (period: PeriodOption) => void;
}

// Período de las compras: 30 días por defecto, 90 días o 12 meses.
export default function PurchasePeriod({ value, onChange }: PurchasePeriodProps) {
  return <LabeledSelect label="Período" value={value} options={PERIOD_OPTIONS} onChange={onChange} />;
}
