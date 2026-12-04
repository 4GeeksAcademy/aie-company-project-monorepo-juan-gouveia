// Pruebas unitarias de la lógica TypeScript del backoffice (AUTH-088, decisión T-8, y FE-019).
// En .js y no en .ts: un jest.config.ts exigiría instalar ts-node solo para leer la configuración.

// Zona horaria fija: lib/format.ts formatea en la hora local, así que sin esto las fechas esperadas
// cambiarían según el equipo. Los procesos de Jest heredan la variable.
process.env.TZ = "UTC";

/** @type {import('jest').Config} */
module.exports = {
  // Por defecto, sin navegador. Las pruebas que usan localStorage o window lo piden en su
  // cabecera con `@jest-environment jsdom`.
  testEnvironment: "node",
  roots: ["<rootDir>/__tests__"],
  testMatch: ["**/*.test.ts"],
  transform: {
    "^.+\\.ts$": [
      "ts-jest",
      {
        // Jest ejecuta CommonJS; el resto de opciones sale de tsconfig.json.
        tsconfig: { module: "commonjs", moduleResolution: "node", jsx: "react-jsx" },
      },
    ],
  },
  // Mismo alias que tsconfig.json ("@/*" → raíz del proyecto).
  moduleNameMapper: { "^@/(.*)$": "<rootDir>/$1" },
  // Lógica de autenticación cubierta por AUTH-088, utilidades cubiertas por FE-019 y la capa de
  // integración y las reglas del inventario (Hito 5, fase frontend).
  collectCoverageFrom: [
    "lib/inventory.ts",
    "lib/inventory-labels.ts",
    "lib/inventory-stock-level.ts",
    "lib/inventory-validation.ts",
    "lib/auth/validation.ts",
    "lib/auth/navigation.ts",
    "lib/auth/session.ts",
    "lib/auth/jwt.ts",
    "lib/auth/api-errors.ts",
    // Permisos por rol (PR 7b).
    "lib/auth/permissions.ts",
    // Permisos por país (PR 10).
    "lib/auth/countries.ts",
    "lib/tools.ts",
    "lib/api-client.ts",
    "lib/format.ts",
    // Sesión en cookie del intermediario (PR 7a).
    "lib/bff/**/*.ts",
    // Pantalla /cuentas (PR 7b).
    "lib/cuentas/**/*.ts",
    "lib/error-message.ts",
    // Servicio de telemetría (captura de eventos). El catálogo es generado: lo comprueba catalog.test.ts.
    "lib/telemetry/**/*.ts",
    "!lib/telemetry/catalog.ts",
  ],
  coverageDirectory: "coverage",
};
