import Link from "next/link";
import ErrorMessage from "@/components/ErrorMessage";
import { noPermissionMessage } from "@/lib/auth/permissions";
import type { Role } from "@/types/auth";

// Vista "sin permiso" (PR 7b, D6): una cuenta entra por URL en una herramienta que no es de su rol.
// Sustituye a la página entera, así no se piden datos que la API rechazaría con un 403.
export default function NoPermission({ roles }: { roles: readonly Role[] }) {
  return (
    <main className="flex flex-col items-start gap-4 px-3 py-6 md:px-4 lg:mx-auto lg:max-w-6xl lg:px-8">
      <h1 className="text-xl font-semibold text-red-700 md:text-2xl lg:text-3xl">Sin permiso</h1>
      <ErrorMessage>{noPermissionMessage(roles)}</ErrorMessage>
      <Link href="/" className="text-sm font-semibold text-red-700 hover:underline md:text-base">
        Volver a la portada
      </Link>
    </main>
  );
}
