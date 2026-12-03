import type { Metadata } from "next";
import { Suspense } from "react";
import LoadingMessage from "@/components/LoadingMessage";
import AccountsPanel from "@/components/cuentas/AccountsPanel";

export const metadata: Metadata = {
  title: "Cuentas",
  description: "Cuentas del backoffice: aprobar o rechazar registros, rol, local y estado. Solo administradores.",
};

// AccountsPanel lee el filtro de ?estado= con useSearchParams, que necesita un Suspense para el build.
export default function AccountsPage() {
  return (
    <main className="px-3 py-6 md:px-4 lg:mx-auto lg:max-w-6xl lg:px-8">
      <h1 className="mb-2 text-xl font-semibold text-red-700 md:text-2xl lg:text-3xl">Cuentas</h1>
      <p className="mb-6 text-sm text-black md:text-base">
        Las cuentas nuevas esperan tu aprobación: al aprobarlas eliges su rol y su local, y al rechazarlas se borran.
        Las dos acciones avisan por correo a quien se registró. Solo para administradores.
      </p>
      <Suspense fallback={<LoadingMessage>Cargando cuentas...</LoadingMessage>}>
        <AccountsPanel />
      </Suspense>
    </main>
  );
}
