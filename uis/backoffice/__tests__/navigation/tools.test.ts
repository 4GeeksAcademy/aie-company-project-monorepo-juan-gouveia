import { toolSections, tools } from "@/lib/tools";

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
