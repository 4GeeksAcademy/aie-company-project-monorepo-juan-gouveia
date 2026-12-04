import type { CurrentUser } from "@/types/auth";
import type { Branch } from "@/types/incident-manager";
import type { Country } from "@/types/inventory";
import type { Country as SupplierCountry } from "@/types/supplier";

// Permisos por país del backoffice (PR 10). La API filtra y responde 403 `country_not_allowed`; aquí solo
// se dejan de ofrecer los países, sedes y proveedores que la cuenta no ve. Los países visibles los da
// GET /auth/me (`countries`): admin, los dos; gerente, el de su local más los que le abrió un admin;
// usuario, el de su local.

export const COUNTRIES: readonly Country[] = ["CO", "US"];

// El directorio de proveedores guarda los valores de su briefing ("Colombia" / "USA").
export const SUPPLIER_COUNTRY_CODES: Record<SupplierCountry, Country> = { Colombia: "CO", USA: "US" };

// País de cada sede del gestor de incidencias (briefing, tabla de sedes). `central` no tiene país: solo la
// ven y la registran los admins (D1).
export const BRANCH_COUNTRY: Record<Exclude<Branch, "central">, Country> = {
  medellin_centro: "CO",
  medellin_laureles: "CO",
  medellin_envigado: "CO",
  medellin_bello: "CO",
  medellin_itagui: "CO",
  bogota_chapinero: "CO",
  bogota_usaquen: "CO",
  cali_granada: "CO",
  barranquilla_norte: "CO",
  miami_doral: "US",
  miami_hialeah: "US",
  miami_kendall: "US",
  orlando_international: "US",
  fort_lauderdale: "US",
};

type CountryUser = Pick<CurrentUser, "role" | "countries"> | null | undefined;

export function visibleCountries(user: CountryUser): Country[] {
  return user?.countries ?? [];
}

// true si la cuenta ve más de un país: solo entonces tiene sentido un filtro de país.
export function seesSeveralCountries(user: CountryUser): boolean {
  return visibleCountries(user).length > 1;
}

function pick<K extends string>(options: Record<K, string>, keep: (key: K) => boolean): Record<K, string> {
  return Object.fromEntries((Object.keys(options) as K[]).filter(keep).map((key) => [key, options[key]])) as Record<
    K,
    string
  >;
}

// Opciones de un desplegable de país ("CO" / "US"), solo con los que ve la cuenta.
export function countryOptionsFor(options: Record<Country, string>, user: CountryUser): Record<Country, string> {
  const countries = visibleCountries(user);
  return pick(options, (country) => countries.includes(country));
}

// Opciones de un desplegable de país del directorio de proveedores ("Colombia" / "USA").
export function supplierCountryOptionsFor(
  options: Record<SupplierCountry, string>,
  user: CountryUser,
): Record<SupplierCountry, string> {
  const countries = visibleCountries(user);
  return pick(options, (country) => countries.includes(SUPPLIER_COUNTRY_CODES[country]));
}

// Opciones de un desplegable de sede: un admin, todas (también central); el resto, las de sus países.
export function branchOptionsFor(options: Record<Branch, string>, user: CountryUser): Record<Branch, string> {
  if (user?.role === "admin") return options;
  const countries = visibleCountries(user);
  return pick(options, (branch) => branch !== "central" && countries.includes(BRANCH_COUNTRY[branch]));
}

// Los países que un admin puede abrir a un gerente: los que no son el de su local.
export function otherCountries(country: Country): Country[] {
  return COUNTRIES.filter((code) => code !== country);
}
