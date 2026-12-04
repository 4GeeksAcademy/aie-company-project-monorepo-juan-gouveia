"use client";

import LoadingMessage from "@/components/LoadingMessage";
import PurchasePeriod from "@/components/proveedores/PurchasePeriod";
import PurchaseTable from "@/components/proveedores/PurchaseTable";
import RetryableError from "@/components/RetryableError";
import { useRateHistory } from "@/hooks/useRateHistory";
import { useSupplierPurchases } from "@/hooks/useSupplierPurchases";
import { formatDateTime } from "@/lib/format";
import { formatRate, recorderText } from "@/lib/proveedores/labels";
import type { Supplier } from "@/types/supplier";

interface SupplierDetailProps {
  supplier: Supplier;
  // Las compras son de admin y gerente (PR 7b, D6); a los usuarios solo se les muestra el historial.
  showPurchases: boolean;
}

// Lo que se le compró a un proveedor en el período. Va aparte para que solo se pida (GET /purchases)
// cuando la cuenta puede verlo.
function SupplierDetailPurchases({ supplier }: { supplier: Supplier }) {
  const purchases = useSupplierPurchases(supplier.id);

  return (
    <section aria-label={`Compras a ${supplier.name}`} className="flex flex-col gap-2">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <h3 className="font-semibold text-black">Compras</h3>
        <PurchasePeriod value={purchases.period} onChange={purchases.setPeriod} />
      </div>
      {purchases.state.status === "loading" && <LoadingMessage>Cargando compras...</LoadingMessage>}
      {purchases.state.status === "error" && (
        <RetryableError onRetry={purchases.reload}>{purchases.state.message}</RetryableError>
      )}
      {purchases.state.status === "success" && <PurchaseTable summary={purchases.state.data} showSupplier={false} />}
    </section>
  );
}

// Detalle de un proveedor (PR 6): su historial de tarifas y, si la cuenta puede verlas, lo que se le
// compró en el período. Quien lo usa le da `key={supplier.updated_at}`, así un cambio de tarifa vuelve
// a pedir el historial.
export default function SupplierDetail({ supplier, showPurchases }: SupplierDetailProps) {
  const history = useRateHistory(supplier.id);

  return (
    <div
      className={`grid gap-6 rounded-md border border-red-100 bg-red-50/40 p-4 ${
        showPurchases ? "lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]" : ""
      }`}
    >
      <section aria-label={`Historial de tarifas de ${supplier.name}`} className="flex flex-col gap-2">
        <h3 className="font-semibold text-black">Historial de tarifas</h3>
        {history.state.status === "loading" && <LoadingMessage>Cargando historial...</LoadingMessage>}
        {history.state.status === "error" && (
          <RetryableError onRetry={history.reload}>{history.state.message}</RetryableError>
        )}
        {history.state.status === "success" && (
          <>
            <ol className="flex flex-col gap-1 text-sm">
              {history.state.data.map((change, index) => (
                <li key={`${change.recorded_at}-${index}`} className="flex flex-wrap justify-between gap-2">
                  <span className="font-semibold tabular-nums text-black">
                    {formatRate(change.rate_per_unit, change.currency)}
                    {index === 0 && <span className="ml-2 text-xs font-normal text-green-700">vigente</span>}
                  </span>
                  <span className="text-right text-gray-700">
                    {formatDateTime(change.recorded_at)}
                    <span className="block text-xs text-gray-600">{recorderText(change)}</span>
                  </span>
                </li>
              ))}
            </ol>
            <p className="text-xs text-gray-600">
              El historial empieza cuando el directorio pasó a Supabase: antes solo se guardaba la tarifa vigente.
            </p>
          </>
        )}
      </section>

      {showPurchases && <SupplierDetailPurchases supplier={supplier} />}
    </div>
  );
}
