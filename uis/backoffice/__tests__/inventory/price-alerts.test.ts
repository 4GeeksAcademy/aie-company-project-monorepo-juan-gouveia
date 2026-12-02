// Alertas de precio a la vista (lib/inventory-price-alerts.ts): textos del aviso del formulario de
// entradas, en vivo y en el mensaje de éxito.
import { priceVarianceAdvice, priceVarianceText } from "@/lib/inventory-price-alerts";
import type { PriceVariance } from "@/lib/telemetry/inventory-events";

const UP: PriceVariance = { averageUnitCost: 38200, variancePct: 15.18, sampleSize: 3, exceedsThreshold: true };
const DOWN: PriceVariance = { averageUnitCost: 7.4, variancePct: -21.47, sampleSize: 1, exceedsThreshold: true };
const BEEF = { supplierName: " Carnes del Valle S.A. ", currency: "COP" as const, unit: "kg" };
const LIMES = { supplierName: "Sunshine Produce", currency: "USD" as const, unit: "kg" };

// Intl usa espacios de no separación entre la cifra y el símbolo: se normalizan para comparar.
const plain = (text: string) => text.replace(/ | /g, " ");

describe("priceVarianceText", () => {
  test("una subida, con la media en la moneda del local y las entradas comparadas", () => {
    expect(plain(priceVarianceText(UP, BEEF))).toBe(
      "Este coste está un 15,2 % por encima de la media de los últimos 90 días de Carnes del Valle S.A. ($ 38.200 por kg, 3 entradas)."
    );
  });

  test("una bajada, en dólares y con una sola entrada", () => {
    expect(plain(priceVarianceText(DOWN, LIMES))).toBe(
      "Este coste está un 21,5 % por debajo de la media de los últimos 90 días de Sunshine Produce (US$ 7,40 por kg, 1 entrada)."
    );
  });

  test("en el mensaje de éxito habla del coste registrado", () => {
    expect(priceVarianceText(UP, BEEF, true)).toMatch(/^El coste registrado está un 15,2 % por encima/);
  });
});

describe("priceVarianceAdvice", () => {
  test("antes de guardar pide revisar el coste, porque la entrada no se puede corregir", () => {
    expect(priceVarianceAdvice(UP)).toMatch(/Revisa que el coste esté bien escrito/);
  });

  test("después de guardar dice que Compras lo verá, con el sentido de la alerta", () => {
    expect(priceVarianceAdvice(UP, true)).toBe("Queda como alerta de precio para Compras.");
    expect(priceVarianceAdvice(DOWN, true)).toBe("Queda como alerta de bajada para Compras.");
  });
});
