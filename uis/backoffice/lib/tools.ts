import { ADMINS_AND_MANAGERS, ADMINS_ONLY, ALL_ROLES, hasRole } from "@/lib/auth/permissions";
import type { Role } from "@/types/auth";

export interface Tool {
  href: string;
  name: string;
  description: string;
  // Roles que la usan (PR 7b, D6). El menú y la portada solo la muestran a ellos, y quien entre por
  // URL con otro rol ve "sin permiso" (ProtectedShell). La API aplica la misma regla.
  roles: readonly Role[];
  // Otras rutas de la herramienta además de `href` y sus subrutas (prefijos).
  routes?: string[];
}

// Sección del menú y de la portada. Con una sola herramienta, la cabecera muestra un enlace directo
// con el nombre de la sección; con varias, un desplegable.
export interface ToolSection {
  name: string;
  tools: Tool[];
}

// La portada y la navegación se generan desde este registro, en este orden (de izquierda a derecha
// en la cabecera, de arriba abajo en la portada). Cada herramienta nueva necesita su carpeta en app/
// y una entrada aquí, dentro de su sección y con los roles que la usan.
export const toolSections: ToolSection[] = [
  {
    name: "Reportes",
    tools: [
      {
        href: "/reporte-semanal",
        roles: ADMINS_AND_MANAGERS,
        name: "Reporte semanal de costo y merma",
        description:
          "Costo de compra, costo de merma, ratio de merma, quiebres de stock y alertas de precio de cada local, semana a semana. Para administradores y gerentes.",
      },
    ],
  },
  {
    name: "Inventario",
    tools: [
      {
        href: "/inventario/ingredientes",
        roles: ALL_ROLES,
        // Las órdenes y la ruta /inventario, que redirige a los ingredientes.
        routes: ["/inventario"],
        name: "Inventario",
        description: "Stock actual de cada ingrediente, registro de entradas y salidas, e historial de órdenes.",
      },
      {
        href: "/inventario/alertas-precio",
        roles: ADMINS_AND_MANAGERS,
        name: "Alertas de precio",
        description:
          "Ingredientes cuyo coste se desvió más de un 10 % de la media de 90 días de su proveedor, con cada alerta. Para administradores y gerentes.",
      },
    ],
  },
  {
    name: "Proveedores",
    tools: [
      {
        href: "/proveedores",
        roles: ALL_ROLES,
        name: "Directorio de proveedores",
        description: "Proveedores activos y suspendidos de Colombia y USA, con sus categorías y tarifas vigentes.",
      },
    ],
  },
  {
    name: "Incidencias",
    tools: [
      {
        href: "/incidencias",
        roles: ALL_ROLES,
        name: "Análisis de incidencias",
        description: "Valida el CSV de incidentes de Operaciones, resume sus métricas y exporta los resultados.",
      },
      {
        href: "/gestor-incidencias",
        roles: ALL_ROLES,
        name: "Gestor de incidencias",
        description: "Resumen por estado, categoría, origen y sede, y listado con filtros para hacer seguimiento y cambiar estados.",
      },
      {
        href: "/gestor-incidencias/nueva",
        roles: ALL_ROLES,
        name: "Registrar incidencia",
        description: "Registra una incidencia operativa, de cliente o interna en cualquier sede, con su categoría y su origen.",
      },
    ],
  },
  {
    name: "Herramientas",
    tools: [
      {
        href: "/talento",
        roles: ADMINS_AND_MANAGERS,
        name: "Talent Pipeline Tracker",
        description: "Seguimiento de candidatos del proceso de selección de Brasaland.",
      },
      {
        href: "/funciones",
        roles: ADMINS_ONLY,
        name: "Pruebas de funciones",
        description: "Pruebas manuales de filtros, búsquedas, reportes y validaciones de negocio.",
      },
      {
        href: "/telemetria",
        roles: ADMINS_ONLY,
        name: "Telemetría técnica",
        description: "Volumen de eventos, fallos, latencia de la API y fallos de login por día. Solo administradores.",
      },
    ],
  },
];

// Todas las herramientas en una lista, en el mismo orden.
export const tools: Tool[] = toolSections.flatMap((section) => section.tools);

// Las secciones que ve un rol: solo sus herramientas y sin secciones vacías.
export function sectionsForRole(role: Role | null | undefined): ToolSection[] {
  return toolSections
    .map((section) => ({ ...section, tools: section.tools.filter((tool) => hasRole(role, tool.roles)) }))
    .filter((section) => section.tools.length > 0);
}

// Vistas protegidas con roles que no están en el menú (se llega desde la cabecera).
const otherRestrictedRoutes: { route: string; roles: readonly Role[] }[] = [{ route: "/cuentas", roles: ADMINS_ONLY }];

function matches(pathname: string, route: string): boolean {
  return pathname === route || pathname.startsWith(`${route}/`);
}

// Roles que pueden abrir una ruta, según la herramienta a la que pertenece; null si no pertenece a
// ninguna (portada, Mi perfil): cualquier cuenta. Gana la ruta más larga, así /inventario/alertas-precio
// no hereda los roles de /inventario.
export function rolesForPath(pathname: string): readonly Role[] | null {
  const candidates = [
    ...tools.flatMap((tool) => [tool.href, ...(tool.routes ?? [])].map((route) => ({ route, roles: tool.roles }))),
    ...otherRestrictedRoutes,
  ];
  let best: { route: string; roles: readonly Role[] } | null = null;
  for (const candidate of candidates) {
    if (matches(pathname, candidate.route) && (!best || candidate.route.length > best.route.length)) best = candidate;
  }
  return best?.roles ?? null;
}
