// Tipos de los dominios auth, users y profiles de la API de Brasaland (ticket AUTH-01).
import type { Country } from "@/types/inventory";

export type Role = "admin" | "manager" | "user";

// Perfil tal como lo devuelve la API (`ProfileRead`): solo nombre y contacto, sin `id` ni `user_id`
// (docs/serialization-audit.md, 4.3).
export interface Profile {
  name: string | null;
  phone: string | null;
  address: string | null;
}

// Campos editables del perfil; en PUT /profiles/me solo cambian los enviados y null vacía el campo.
export type ProfileFields = Profile;

// Datos públicos de la sesión que el intermediario devuelve al iniciarla (PR 7a). El token se queda
// en la cookie httpOnly; esto solo sirve a la telemetría. Fechas en segundos desde 1970.
export interface SessionInfo {
  user_id: string;
  issued_at: number | null;
  expires_at: number | null;
}

// Respuesta de POST /api/auth/login: la de la API sin `access_token`, que va en la cookie.
export interface SessionStarted {
  token_type: "bearer";
  session: SessionInfo;
}

// Respuesta de POST /api/auth/change-password (AUTH-03): los tokens anteriores dejan de valer y el
// nuevo ya está en la cookie.
export interface PasswordChanged {
  message: string;
  session: SessionInfo;
}

// Respuesta de GET /auth/me.
export interface CurrentUser {
  id: string;
  email: string;
  role: Role;
  // Local de la cuenta (1–14) o null (PR 5, D4): gerentes y usuarios solo registran órdenes de él.
  location_id: number | null;
  // Países que ve la cuenta (PR 10): admin, los dos; gerente, el de su local más los que le abrió un admin;
  // usuario, el de su local. Vacío sin local.
  countries: Country[];
  // Países que un admin le abrió además del de su local (solo gerentes).
  extra_countries: Country[];
  profile: Profile | null;
}

// Respuesta de POST /users: el id de la cuenta creada y una confirmación, sin reenviar el email
// (docs/serialization-audit.md, U1).
export interface RegisteredUser {
  id: string;
  message: string;
}

// Cuerpo de POST /users. No admite `role`: los registros nuevos siempre son `user`.
export interface RegisterInput extends Partial<ProfileFields> {
  email: string;
  password: string;
}
