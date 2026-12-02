"use client";

import Link from "next/link";
import ProfileForm from "@/components/account/ProfileForm";
import FormAlert from "@/components/auth/FormAlert";
import { useLocations } from "@/hooks/useLocations";
import { useSession } from "@/hooks/useSession";
import { locationName } from "@/lib/locations";
import type { CurrentUser, Profile } from "@/types/auth";
import type { Location } from "@/types/locations";

// Local de la cuenta (PR 5, D7): lo asigna un administrador; aquí solo se muestra.
function accountLocationText(user: CurrentUser, locations: Location[]): string {
  if (user.location_id) return locationName(locations, user.location_id);
  if (user.role === "admin") return "Ninguno: como administrador, trabajas con cualquier local.";
  return "Ninguno. Pide a un administrador que te asigne tu local: sin él no puedes registrar órdenes del inventario.";
}

// Datos de la cuenta: el email y el perfil vienen de GET /auth/me, que SessionProvider ya pidió al
// entrar en la zona protegida. Tras guardar, se actualiza la sesión y con ella el nombre de la cabecera.
export default function AccountProfile() {
  const { user, setUser } = useSession();
  // Solo para el nombre del local; si el catálogo no carga, se muestra el número.
  const { locations } = useLocations();
  if (!user) return null;

  function handleSaved(profile: Profile) {
    if (user) setUser({ ...user, profile });
  }

  return (
    <div className="flex flex-col gap-6">
      <section aria-labelledby="account-heading" className="rounded-lg border border-red-200 bg-white p-4 shadow-md md:p-6">
        <h2 id="account-heading" className="mb-3 text-lg font-semibold text-red-700">
          Cuenta
        </h2>
        <dl className="text-sm text-black">
          <dt className="font-semibold text-red-700">Email</dt>
          <dd className="break-all">{user.email}</dd>
          <dt className="mt-2 font-semibold text-red-700">Local</dt>
          <dd>{accountLocationText(user, locations)}</dd>
        </dl>
        <Link
          href="/account/change-password"
          className="mt-4 inline-block text-sm font-semibold text-red-700 underline hover:text-red-800"
        >
          Cambiar contraseña
        </Link>
      </section>

      <section aria-labelledby="profile-heading" className="rounded-lg border border-red-200 bg-white p-4 shadow-md md:p-6">
        <h2 id="profile-heading" className="mb-3 text-lg font-semibold text-red-700">
          Nombre y contacto
        </h2>
        {user.profile ? (
          // La key reinicia el formulario si la sesión pasa a otra cuenta (por ejemplo, desde otra pestaña).
          <ProfileForm key={user.id} profile={user.profile} onSaved={handleSaved} />
        ) : (
          <FormAlert tone="info">Esta cuenta no tiene perfil. Contacta con un administrador.</FormAlert>
        )}
      </section>
    </div>
  );
}
