"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import Button from "@/components/Button";
import EmptyMessage from "@/components/EmptyMessage";
import LoadingMessage from "@/components/LoadingMessage";
import SupplierFilters from "@/components/proveedores/SupplierFilters";
import SupplierList from "@/components/proveedores/SupplierList";
import SupplierPurchases from "@/components/proveedores/SupplierPurchases";
import RetryableError from "@/components/RetryableError";
import { useListFilterTelemetry } from "@/hooks/useListFilterTelemetry";
import { useSession } from "@/hooks/useSession";
import { useSuppliers } from "@/hooks/useSuppliers";
import { canManageSuppliers } from "@/lib/auth/permissions";
import type { Supplier } from "@/types/supplier";

// Carga diferida: el formulario de alta (con su validación y sus opciones) solo se descarga la primera
// vez que se pulsa "Registrar proveedor". Quien solo consulta el directorio, que es el uso habitual,
// nunca lo descarga.
const SupplierFormModal = dynamic(() => import("@/components/proveedores/SupplierFormModal"));

// Cualquier cuenta consulta el directorio y el historial de tarifas; el alta, la tarifa, el estado y
// las compras son de admin y gerente (PR 7b, D6), así que a los usuarios no se les muestran.
const READ_ONLY_NOTICE =
  "Solo los administradores y los gerentes pueden registrar proveedores, cambiar tarifas o estados y ver las compras.";

export default function SupplierDirectory() {
  const { user } = useSession();
  const canManage = canManageSuppliers(user?.role);
  const { filters, updateFilter, clearFilters, hasFilters, suppliers, fetchState, replaceSupplier, reload } =
    useSuppliers();
  // Telemetría: qué filtros se usan, con los proveedores que devuelve la API para ellos.
  useListFilterTelemetry(
    "supplier_directory",
    { country: filters.country, category: filters.category },
    fetchState.status === "success" ? suppliers.length : null
  );
  const [formOpen, setFormOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const activeCount = suppliers.filter((supplier) => supplier.status === "active").length;
  const summary = `${suppliers.length} proveedores: ${activeCount} activos y ${suppliers.length - activeCount} suspendidos`;

  function handleCreated(supplier: Supplier) {
    setFormOpen(false);
    setNotice(`Proveedor «${supplier.name}» registrado.`);
    // Se vuelve a pedir la lista: el nuevo proveedor solo aparece si cumple los filtros activos.
    reload();
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <SupplierFilters filters={filters} onChange={updateFilter} onClear={clearFilters} hasFilters={hasFilters} />
        {canManage && (
          <Button
            size="md"
            onClick={() => {
              setNotice(null);
              setFormOpen(true);
            }}
          >
            Registrar proveedor
          </Button>
        )}
      </div>

      {!canManage && <p className="text-sm text-gray-700">{READ_ONLY_NOTICE}</p>}

      {notice && (
        <p role="status" className="text-sm font-semibold text-green-700">
          {notice}
        </p>
      )}

      {formOpen && <SupplierFormModal onClose={() => setFormOpen(false)} onCreated={handleCreated} />}

      {fetchState.status === "loading" && <LoadingMessage>Cargando proveedores...</LoadingMessage>}

      {fetchState.status === "error" && (
        <RetryableError onRetry={reload}>
          {fetchState.message}
        </RetryableError>
      )}

      {fetchState.status === "success" && (
        <>
          <p className="text-sm text-black" aria-live="polite">
            {summary}
            {hasFilters && " con los filtros aplicados"}.
          </p>
          {suppliers.length === 0 ? (
            <EmptyMessage>
              {hasFilters ? "Ningún proveedor coincide con los filtros." : "Todavía no hay proveedores registrados."}
            </EmptyMessage>
          ) : (
            <SupplierList suppliers={suppliers} onUpdated={replaceSupplier} canManage={canManage} />
          )}
        </>
      )}

      {canManage && <SupplierPurchases />}
    </div>
  );
}
