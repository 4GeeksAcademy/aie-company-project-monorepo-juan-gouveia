import { formatDateTime } from "@/lib/format";
import { CURRENCIES, entriesText, linesFor } from "@/lib/proveedores/purchases";
import { formatMoney } from "@/lib/weekly-report";
import type { PurchasesSummary } from "@/types/supplier";

interface PurchaseTableProps {
  summary: PurchasesSummary;
  // En el detalle de un proveedor no hace falta repetir su nombre en cada fila.
  showSupplier?: boolean;
}

const COLUMNS = "md:grid md:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1.2fr)] md:gap-4";

// Compras por moneda: COP y USD por separado, cada una con su total, sin conversión entre ellas.
// Las entradas cuyo proveedor no está en el directorio se marcan: hay que darlo de alta o corregir el nombre.
export default function PurchaseTable({ summary, showSupplier = true }: PurchaseTableProps) {
  return (
    <div className="flex flex-col gap-4">
      {CURRENCIES.map((currency) => {
        const lines = linesFor(summary.suppliers, currency);
        return (
          <section key={currency} aria-label={`Compras en ${currency}`} className="flex flex-col gap-2">
            <p className="text-sm text-black">
              <span className="font-semibold">Total en {currency}: </span>
              <span className="tabular-nums">{formatMoney(summary.totals[currency], currency)}</span>
            </p>
            {lines.length === 0 ? (
              <p className="text-sm text-gray-600">Sin entradas en {currency} en este período.</p>
            ) : (
              <div className="rounded-lg border border-red-200 bg-white">
                <div
                  aria-hidden="true"
                  className={`hidden border-b border-red-200 px-4 py-2 text-xs font-semibold uppercase text-red-700 ${COLUMNS}`}
                >
                  <span>{showSupplier ? "Proveedor" : "Moneda"}</span>
                  <span>Gasto</span>
                  <span>Entradas</span>
                  <span>Última entrada</span>
                </div>
                <ul className="divide-y divide-red-100">
                  {lines.map((line) => (
                    <li
                      key={`${line.supplier_id ?? line.supplier_name}-${line.currency}`}
                      className={`flex flex-col gap-1 px-4 py-3 text-sm ${COLUMNS}`}
                    >
                      <span className="min-w-0 font-semibold text-black">
                        {showSupplier ? line.supplier_name : line.currency}
                        {line.supplier_id === null && (
                          <span className="block text-xs font-normal text-amber-800">
                            No está en el directorio: entradas registradas con este nombre.
                          </span>
                        )}
                      </span>
                      <span className="tabular-nums text-black">{formatMoney(line.spend, line.currency)}</span>
                      <span className="text-black">{entriesText(line)}</span>
                      <span className="text-gray-700">{formatDateTime(line.last_entry_at)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}
