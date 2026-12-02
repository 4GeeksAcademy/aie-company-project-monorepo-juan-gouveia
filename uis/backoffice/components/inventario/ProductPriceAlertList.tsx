import { formatDateTime } from "@/lib/format";
import { COUNTRY_DESCRIPTIONS, FIELD_LABELS } from "@/lib/inventory-labels";
import {
  alertCountText,
  alertSupplierName,
  formatVariance,
  type ProductPriceAlerts,
} from "@/lib/inventory-price-alerts";
import { locationName } from "@/lib/locations";
import { formatMoney } from "@/lib/weekly-report";
import type { PriceAlert } from "@/types/inventory";
import type { Location } from "@/types/locations";

interface ProductPriceAlertListProps {
  products: ProductPriceAlerts[];
  // Catálogo de locales, para el nombre de cada uno; sin él (cargando o con error), el número.
  locations: Location[];
}

// Subidas y bajadas se distinguen por el signo y por el color (D4): rojo las subidas, azul las bajadas.
function Variance({ value }: { value: number }) {
  const color = value > 0 ? "text-red-800" : "text-blue-800";
  return <span className={`font-semibold tabular-nums ${color}`}>{formatVariance(value)}</span>;
}

// Etiqueta de campo visible solo en las tarjetas (en lg la da la cabecera de columnas).
function CardLabel({ children }: { children: React.ReactNode }) {
  return <span className="font-semibold text-red-700 lg:hidden">{children}: </span>;
}

const PRODUCT_COLUMNS =
  "lg:grid lg:grid-cols-[minmax(0,1.6fr)_6rem_7rem_minmax(0,1.2fr)_minmax(0,1.4fr)_9rem] lg:items-start lg:gap-4";

const ALERT_COLUMNS =
  "lg:grid lg:grid-cols-[9rem_minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1.3fr)_6rem] lg:items-start lg:gap-4";

// Mayor subida y mayor bajada del periodo; con el filtro de subidas, solo hay subidas.
function Extremes({ product }: { product: ProductPriceAlerts }) {
  const { largestIncrease, largestDecrease } = product;
  return (
    <div className="text-sm text-black">
      {largestIncrease && (
        <p>
          <span className="text-gray-600">Mayor subida: </span>
          <Variance value={largestIncrease.variance_pct} />
        </p>
      )}
      {largestDecrease && (
        <p>
          <span className="text-gray-600">Mayor bajada: </span>
          <Variance value={largestDecrease.variance_pct} />
        </p>
      )}
    </div>
  );
}

// Las alertas de un producto, una a una: fecha, local, proveedor, coste, media de 90 días y variación.
function AlertRows({ product, locations }: { product: ProductPriceAlerts; locations: Location[] }) {
  const money = (value: number) => formatMoney(value, product.currency);
  return (
    <div className="border-t border-red-100 bg-red-50/40 px-4 py-3">
      <div
        aria-hidden="true"
        className={`hidden pb-2 text-xs font-semibold uppercase text-red-700 ${ALERT_COLUMNS}`}
      >
        <span>{FIELD_LABELS.created_at}</span>
        <span>{FIELD_LABELS.location_id}</span>
        <span>{FIELD_LABELS.supplier_name}</span>
        <span>{FIELD_LABELS.unit_cost}</span>
        <span>Media de 90 días</span>
        <span>Variación</span>
      </div>
      <ul className="divide-y divide-red-100">
        {product.alerts.map((alert: PriceAlert) => (
          <li key={alert.order_id} className={`flex flex-col gap-1 py-2 text-sm text-black ${ALERT_COLUMNS}`}>
            <p>
              <CardLabel>{FIELD_LABELS.created_at}</CardLabel>
              <time dateTime={alert.timestamp}>{formatDateTime(alert.timestamp)}</time>
            </p>
            <p>
              <CardLabel>{FIELD_LABELS.location_id}</CardLabel>
              {locationName(locations, alert.location_id)}
            </p>
            <p className="min-w-0 break-words">
              <CardLabel>{FIELD_LABELS.supplier_name}</CardLabel>
              {alertSupplierName(alert)}
            </p>
            <p className="tabular-nums">
              <CardLabel>{FIELD_LABELS.unit_cost}</CardLabel>
              {money(alert.unit_cost)} por {alert.unit}
            </p>
            <p className="tabular-nums">
              <CardLabel>Media de 90 días</CardLabel>
              {money(alert.historical_avg_unit_cost)}{" "}
              <span className="text-xs text-gray-600">
                ({alert.history_sample_size === 1 ? "1 entrada" : `${alert.history_sample_size} entradas`})
              </span>
            </p>
            <p>
              <CardLabel>Variación</CardLabel>
              <Variance value={alert.variance_pct} />
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

// Una fila por producto (D3): nombre y país, número de alertas, última variación, mayor subida o
// bajada, proveedores afectados y fecha de la última. Al abrirla, sus alertas una a una.
export default function ProductPriceAlertList({ products, locations }: ProductPriceAlertListProps) {
  return (
    <div className="rounded-lg border border-red-200 bg-white shadow-md">
      <div
        aria-hidden="true"
        className={`hidden border-b border-red-200 px-4 py-2 text-xs font-semibold uppercase text-red-700 ${PRODUCT_COLUMNS}`}
      >
        <span>Ingrediente</span>
        <span>Alertas</span>
        <span>Última variación</span>
        <span>Mayor variación</span>
        <span>Proveedores</span>
        <span>Última alerta</span>
      </div>

      <ul className="divide-y divide-red-100">
        {products.map((product) => {
          const latest = product.alerts[0];
          return (
            <li key={product.productId}>
              <details className="group">
                <summary
                  className={`flex cursor-pointer list-none flex-col gap-2 px-4 py-4 hover:bg-red-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-red-700 ${PRODUCT_COLUMNS}`}
                >
                  <div className="min-w-0">
                    <p className="font-semibold text-black">
                      <span aria-hidden="true" className="mr-1 inline-block text-red-700 transition-transform group-open:rotate-90">
                        ▸
                      </span>
                      {product.name}
                    </p>
                    <p className="break-all text-xs text-gray-600">
                      {product.sku ? `${product.sku} · ` : ""}
                      {COUNTRY_DESCRIPTIONS[product.country]}
                    </p>
                  </div>
                  <p className="text-sm text-black">
                    <CardLabel>Alertas</CardLabel>
                    {alertCountText(product.alerts.length)}
                  </p>
                  <p className="text-sm text-black">
                    <CardLabel>Última variación</CardLabel>
                    <Variance value={latest.variance_pct} />
                  </p>
                  <Extremes product={product} />
                  <p className="min-w-0 break-words text-sm text-black">
                    <CardLabel>Proveedores</CardLabel>
                    {product.suppliers.join(", ")}
                  </p>
                  <p className="text-sm text-black">
                    <CardLabel>Última alerta</CardLabel>
                    <time dateTime={latest.timestamp}>{formatDateTime(latest.timestamp)}</time>
                  </p>
                </summary>
                <AlertRows product={product} locations={locations} />
              </details>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
