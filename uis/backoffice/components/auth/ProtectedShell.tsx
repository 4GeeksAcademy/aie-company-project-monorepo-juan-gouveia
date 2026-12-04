"use client";

import Button from "@/components/Button";
import ErrorMessage from "@/components/ErrorMessage";
import Header from "@/components/Header";
import LoadingMessage from "@/components/LoadingMessage";
import { usePathname } from "next/navigation";
import AccountMenu from "@/components/auth/AccountMenu";
import NoPermission from "@/components/auth/NoPermission";
import { useSession } from "@/hooks/useSession";
import { hasRole } from "@/lib/auth/permissions";
import { rolesForPath, sectionsForRole } from "@/lib/tools";

// Muestra la zona protegida solo con la sesión comprobada. Mientras tanto, ni la navegación
// ni la página: así no se ve contenido antes de saber si hay sesión. Con sesión, el menú solo tiene las
// herramientas del rol, y una ruta de otro rol muestra "sin permiso" en lugar de la página (PR 7b, D6).
export default function ProtectedShell({ children }: { children: React.ReactNode }) {
  const { status, error, refresh, user } = useSession();
  const pathname = usePathname();

  if (status === "authenticated" && user) {
    const allowed = rolesForPath(pathname);
    return (
      <>
        <Header account={<AccountMenu />} sections={sectionsForRole(user.role)} />
        {allowed && !hasRole(user.role, allowed) ? <NoPermission roles={allowed} /> : children}
      </>
    );
  }

  return (
    <>
      <Header minimal />
      <main className="px-3 py-10 md:px-4 lg:mx-auto lg:max-w-6xl lg:px-8">
        {status === "error" ? (
          <div className="flex flex-col items-center gap-4">
            <ErrorMessage>{error}</ErrorMessage>
            <Button size="md" onClick={refresh}>
              Reintentar
            </Button>
          </div>
        ) : (
          <LoadingMessage>Comprobando la sesión...</LoadingMessage>
        )}
      </main>
    </>
  );
}
