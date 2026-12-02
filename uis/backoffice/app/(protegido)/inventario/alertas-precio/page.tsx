import type { Metadata } from "next";
import PriceAlertsPanel from "@/components/inventario/PriceAlertsPanel";

export const metadata: Metadata = {
  title: "Inventario: alertas de precio",
  description: "Ingredientes cuyo coste se desvió más de un 10 % de la media de 90 días de su proveedor.",
};

export default function PriceAlertsPage() {
  return (
    <>
      <h1 className="mb-2 text-xl font-semibold text-red-700 md:text-2xl lg:text-3xl">Alertas de precio</h1>
      <p className="mb-6 text-sm text-black md:text-base">
        Entradas cuyo coste unitario se desvió más de un 10 % de la media de los 90 días anteriores, del mismo
        ingrediente y proveedor (con al menos 3 entradas para comparar). Por defecto, solo las subidas de los últimos
        30 días: son las que cuenta el reporte semanal. Los importes van en la moneda de cada local, sin convertir. Hay
        alertas desde el 19 de noviembre de 2026, cuando empezó a guardarse la telemetría.
      </p>
      <PriceAlertsPanel />
    </>
  );
}
