// Proveedor de la API de Brasaland (services/brasaland-api, dominio suppliers).
// Los valores son exactamente los del briefing del directorio de proveedores.

export type Country = "Colombia" | "USA";

export type Currency = "COP" | "USD";

export type SupplierStatus = "active" | "suspended";

export type Category =
  | "carne"
  | "verduras_y_hortalizas"
  | "salsas_y_condimentos"
  | "bebidas"
  | "packaging"
  | "productos_limpieza"
  | "lacteos"
  | "carbon_y_combustible";

export interface Supplier {
  id: number;
  name: string;
  country: Country;
  categories: Category[];
  rate_per_unit: number;
  currency: Currency;
  status: SupplierStatus;
  contact_email: string | null;
  notes: string | null;
  // Timestamp (UTC) de la última actualización de tarifa; lo genera la API.
  updated_at: string;
}

// Cuerpo de POST /suppliers: sin `id` ni `updated_at`, que genera el sistema.
export type SupplierInput = Omit<Supplier, "id" | "updated_at">;

export interface SupplierFilters {
  country: Country | "";
  category: Category | "";
}

// Una tarifa del historial (GET /suppliers/{id}/rate-history, PR 6): la del alta o la de un cambio.
export interface RateChange {
  rate_per_unit: number;
  currency: Currency;
  recorded_at: string;
  // UUID de quien la registró; null en el seed y en la copia desde TinyDB.
  recorded_by: string | null;
  // Nombre del perfil de quien la registró; null si no hay autor o su perfil no tiene nombre.
  recorded_by_name: string | null;
}

// Compras de un proveedor en una moneda (GET /suppliers/purchases, PR 6).
export interface PurchaseLine {
  // null: entradas cuyo proveedor no está en el directorio (se muestra el nombre registrado).
  supplier_id: number | null;
  supplier_name: string;
  currency: Currency;
  entries: number;
  // Entradas sin coste por unidad (anteriores a B5): no suman gasto.
  entries_without_cost: number;
  spend: number;
  last_entry_at: string;
}

export interface PurchasesSummary {
  // Días (UTC) del período, los dos incluidos.
  start: string;
  end: string;
  // Gasto por moneda, sin conversión entre COP y USD.
  totals: Record<Currency, number>;
  suppliers: PurchaseLine[];
}
