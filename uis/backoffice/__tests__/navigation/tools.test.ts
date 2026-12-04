import { rolesForPath, sectionsForRole, toolSections, tools } from "@/lib/tools";

describe("toolSections", () => {
  it("sigue el orden del menú: Reportes, Inventario, Proveedores, Incidencias y Herramientas", () => {
    expect(toolSections.map((section) => section.name)).toEqual([
      "Reportes",
      "Inventario",
      "Proveedores",
      "Incidencias",
      "Herramientas",
    ]);
  });

  it("agrupa las herramientas de cada sección", () => {
    const byName = Object.fromEntries(toolSections.map((section) => [section.name, section.tools.map((tool) => tool.href)]));
    expect(byName.Incidencias).toEqual(["/incidencias", "/gestor-incidencias", "/gestor-incidencias/nueva"]);
    expect(byName.Herramientas).toEqual(["/talento", "/funciones", "/telemetria"]);
    expect(byName.Reportes).toEqual(["/reporte-semanal"]);
    expect(byName.Inventario).toEqual(["/inventario/ingredientes", "/inventario/alertas-precio"]);
  });

  it("no tiene secciones vacías", () => {
    for (const section of toolSections) expect(section.tools.length).toBeGreaterThan(0);
  });
});

describe("tools", () => {
  it("reúne las 10 herramientas, sin rutas repetidas", () => {
    expect(tools).toHaveLength(10);
    expect(new Set(tools.map((tool) => tool.href)).size).toBe(10);
  });
});

// Permisos por rol (PR 7b, D6): la matriz del plan, tal cual.
describe("sectionsForRole", () => {
  const hrefs = (role: Parameters<typeof sectionsForRole>[0]) =>
    sectionsForRole(role).flatMap((section) => section.tools.map((tool) => tool.href));

  it("al admin le muestra todas las herramientas", () => {
    expect(hrefs("admin")).toEqual(tools.map((tool) => tool.href));
  });

  it("al gerente le quita las pruebas de funciones y la telemetría", () => {
    expect(hrefs("manager")).toEqual([
      "/reporte-semanal",
      "/inventario/ingredientes",
      "/inventario/alertas-precio",
      "/proveedores",
      "/incidencias",
      "/gestor-incidencias",
      "/gestor-incidencias/nueva",
      "/talento",
    ]);
  });

  it("al usuario le deja inventario, proveedores e incidencias, y quita las secciones vacías", () => {
    expect(sectionsForRole("user").map((section) => section.name)).toEqual([
      "Inventario",
      "Proveedores",
      "Incidencias",
    ]);
    expect(hrefs("user")).toEqual([
      "/inventario/ingredientes",
      "/proveedores",
      "/incidencias",
      "/gestor-incidencias",
      "/gestor-incidencias/nueva",
    ]);
  });

  it("sin usuario no muestra nada", () => {
    expect(sectionsForRole(null)).toEqual([]);
  });
});

describe("rolesForPath", () => {
  it.each([
    ["/reporte-semanal", ["admin", "manager"]],
    ["/inventario", ["admin", "manager", "user"]],
    ["/inventario/ordenes/entrada", ["admin", "manager", "user"]],
    ["/inventario/alertas-precio", ["admin", "manager"]],
    ["/proveedores", ["admin", "manager", "user"]],
    ["/gestor-incidencias/nueva", ["admin", "manager", "user"]],
    ["/talento/candidates/42", ["admin", "manager"]],
    ["/funciones", ["admin"]],
    ["/telemetria", ["admin"]],
    ["/cuentas", ["admin"]],
  ])("%s es de %j", (pathname, roles) => {
    expect(rolesForPath(pathname)).toEqual(roles);
  });

  it.each(["/", "/account/profile", "/account/change-password"])("%s es de cualquier cuenta", (pathname) => {
    expect(rolesForPath(pathname)).toBeNull();
  });

  it("no confunde un prefijo de texto con una subruta", () => {
    expect(rolesForPath("/funciones-extra")).toBeNull();
  });
});
