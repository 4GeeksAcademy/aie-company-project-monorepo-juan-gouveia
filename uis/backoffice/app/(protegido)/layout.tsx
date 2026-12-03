import ProtectedShell from "@/components/auth/ProtectedShell";
import SessionProvider from "@/components/auth/SessionProvider";

// Vistas que requieren sesión: la portada y todas las herramientas (ticket AUTH-02).
// Toda página creada dentro de este grupo queda protegida. Sin cookie de sesión, proxy.ts redirige al
// login antes de llegar aquí; con cookie, SessionProvider comprueba con GET /auth/me que sigue valiendo.
export default function ProtegidoLayout({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider>
      <ProtectedShell>{children}</ProtectedShell>
    </SessionProvider>
  );
}
