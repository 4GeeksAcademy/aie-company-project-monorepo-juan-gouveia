import { canManageSuppliers, hasRole, noPermissionMessage } from "@/lib/auth/permissions";

describe("hasRole", () => {
  it("acepta un rol de la lista y rechaza el resto", () => {
    expect(hasRole("manager", ["admin", "manager"])).toBe(true);
    expect(hasRole("user", ["admin", "manager"])).toBe(false);
  });

  it("sin usuario no hay permiso", () => {
    expect(hasRole(null, ["admin", "manager", "user"])).toBe(false);
    expect(hasRole(undefined, ["admin"])).toBe(false);
  });
});

describe("canManageSuppliers", () => {
  it("es de admin y gerente, no de usuario (PR 7b, D6)", () => {
    expect(canManageSuppliers("admin")).toBe(true);
    expect(canManageSuppliers("manager")).toBe(true);
    expect(canManageSuppliers("user")).toBe(false);
    expect(canManageSuppliers(null)).toBe(false);
  });
});

describe("noPermissionMessage", () => {
  it("nombra a los roles que pueden usar la herramienta", () => {
    expect(noPermissionMessage(["admin"])).toBe("Solo los administradores pueden usar esta herramienta.");
    expect(noPermissionMessage(["manager", "admin"])).toBe(
      "Solo los administradores y los gerentes pueden usar esta herramienta.",
    );
  });
});
