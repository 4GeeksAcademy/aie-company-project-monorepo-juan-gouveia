"use client";

import LoadingMessage from "@/components/LoadingMessage";
import PurchasePeriod from "@/components/proveedores/PurchasePeriod";
import PurchaseTable from "@/components/proveedores/PurchaseTable";
import RetryableError from "@/components/RetryableError";
import { useSupplierPurchases } from "@/hooks/useSupplierPurchases";

// Compras consolidadas de la cadena por proveedor (PR 6): cuánto se compró a cada uno en el período,
// en COP y en USD, a partir de las entradas del inventario. Es la vista que pedía Compras para negociar
// de forma centralizada en los dos mercados.
export default function SupplierPurchases() {
  const { period, setPeriod, state, reload } = useSupplierPurchases();

  return (
    <section aria-labelledby="compras-consolidadas" className="flex flex-col gap-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 id="compras-consolidadas" className="text-xl font-bold text-black">
            Compras consolidadas
          </h2>
          <p className="text-sm text-gray-700">
            Entradas del inventario de toda la cadena, por proveedor. Cada moneda se suma por separado.
          </p>
        </div>
        <PurchasePeriod value={period} onChange={setPeriod} />
      </div>

      {state.status === "loading" && <LoadingMessage>Cargando compras...</LoadingMessage>}
      {state.status === "error" && <RetryableError onRetry={reload}>{state.message}</RetryableError>}
      {state.status === "success" && <PurchaseTable summary={state.data} />}
    </section>
  );
}
