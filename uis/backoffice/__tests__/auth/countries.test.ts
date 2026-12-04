// Permisos por país del backoffice (PR 10): qué países, sedes y proveedores se ofrecen a cada cuenta.
import {
  BRANCH_COUNTRY,
  branchOptionsFor,
  countryOptionsFor,
  otherCountries,
  seesSeveralCountries,
  supplierCountryOptionsFor,
  visibleCountries,
} from "@/lib/auth/countries";
import { BRANCH_LABELS } from "@/lib/gestor-incidencias/labels";
import { COUNTRY_DESCRIPTIONS } from "@/lib/inventory-labels";
import { COUNTRY_OPTIONS } from "@/lib/proveedores/labels";
import type { Branch } from "@/types/incident-manager";

const admin = { role: "admin" as const, countries: ["CO" as const, "US" as const] };
const coManager = { role: "manager" as const, countries: ["CO" as const] };
const bothManager = { role: "manager" as const, countries: ["CO" as const, "US" as const] };
const usUser = { role: "user" as const, countries: ["US" as const] };

describe("visibleCountries y seesSeveralCountries", () => {
  it("leen los países de GET /auth/me", () => {
    expect(visibleCountries(coManager)).toEqual(["CO"]);
    expect(seesSeveralCountries(admin)).toBe(true);
    expect(seesSeveralCountries(bothManager)).toBe(true);
    expect(seesSeveralCountries(usUser)).toBe(false);
  });

  it("sin usuario, ninguno", () => {
    expect(visibleCountries(null)).toEqual([]);
    expect(seesSeveralCountries(undefined)).toBe(false);
  });
});

describe("opciones de país", () => {
  it("de inventario: solo los países visibles", () => {
    expect(countryOptionsFor(COUNTRY_DESCRIPTIONS, usUser)).toEqual({ US: "Estados Unidos" });
    expect(countryOptionsFor(COUNTRY_DESCRIPTIONS, admin)).toEqual(COUNTRY_DESCRIPTIONS);
  });

  it("del directorio de proveedores: traduce Colombia y USA", () => {
    expect(supplierCountryOptionsFor(COUNTRY_OPTIONS, coManager)).toEqual({ Colombia: "Colombia" });
    expect(supplierCountryOptionsFor(COUNTRY_OPTIONS, usUser)).toEqual({ USA: "USA" });
  });
});

describe("branchOptionsFor", () => {
  it("al admin le ofrece todas las sedes, también central", () => {
    expect(branchOptionsFor(BRANCH_LABELS, admin)).toEqual(BRANCH_LABELS);
  });

  it("al resto, las sedes de sus países y nunca central", () => {
    const colombia = Object.keys(branchOptionsFor(BRANCH_LABELS, coManager));
    expect(colombia).toHaveLength(9);
    expect(colombia).not.toContain("central");
    expect(colombia.every((branch) => BRANCH_COUNTRY[branch as Exclude<Branch, "central">] === "CO")).toBe(true);
    expect(Object.keys(branchOptionsFor(BRANCH_LABELS, bothManager))).toHaveLength(14);
  });

  it("cada sede salvo central tiene país", () => {
    const branches = Object.keys(BRANCH_LABELS).filter((branch) => branch !== "central");
    expect(Object.keys(BRANCH_COUNTRY).sort()).toEqual(branches.sort());
  });
});

describe("otherCountries", () => {
  it("es el país que no es el del local", () => {
    expect(otherCountries("CO")).toEqual(["US"]);
    expect(otherCountries("US")).toEqual(["CO"]);
  });
});
