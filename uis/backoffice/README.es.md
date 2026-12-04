# Backoffice de Brasaland

Aplicación interna desde la que el personal de Brasaland accede a sus herramientas en un solo lugar.

Responde a la necesidad de sistemas internos modernos descrita en `CONTEXT.md`. Sus primeras herramientas apoyan la selección de Personas y Cultura y la revisión de la lógica de negocio.

> _Versión en inglés: [README.md](./README.md)._

## Stack

Next.js 16 (App Router), React 19, TypeScript y Tailwind CSS 4. Es un proyecto independiente: no comparte layout con `uis/website`.

## Cómo ejecutarlo

Copia `.env.example` como `.env.local` e indica las URL de las API:

```bash
NEXT_PUBLIC_API_BASE_URL=<url-base-de-la-api>     # API del tracker
API_BASE_URL=http://localhost:8000/api/v1         # API de Brasaland (services/brasaland-api)
NEXT_PUBLIC_TELEMETRY_ENDPOINT=http://localhost:8000/telemetry/events  # receptor de telemetría
NEXT_PUBLIC_TELEMETRY_ENVIRONMENT=development     # entorno de los eventos
```

Las herramientas que usan la API de Brasaland necesitan que esté arrancada; las instrucciones están en [`services/brasaland-api/README.es.md`](../../services/brasaland-api/README.es.md).

Después ejecuta:

```bash
npm install
npm run dev     # http://localhost:3001
npm run lint
npm run build
npm test                # pruebas unitarias con Jest (__tests__/)
npm run test:coverage   # lo mismo, con cobertura (informe en coverage/)
npm run telemetry:catalog  # regenera lib/telemetry/catalog.ts tras cambiar docs/telemetry/event-schemas.json
```

`npm install` enlaza `@repo/brasa-core` desde `packages/brasa-core`, así que hay que ejecutarlo después de clonar el repositorio.

Las pruebas de Jest cubren la lógica de autenticación de `lib/auth/` (`__tests__/auth/`, ticket AUTH-088), las utilidades `lib/format.ts`, `toUserMessage` y `readJson` (`__tests__/utils/`, ticket FE-019) y la sección de inventario (`__tests__/inventory/`, ticket BRD-0512): llamadas de `lib/inventory.ts` con `fetch` simulado, niveles de stock, validación de los formularios y unión del historial. El servicio de telemetría tiene las suyas en `__tests__/telemetry/` (cola, envío, envelope, sesión, validación y catálogo). La pantalla de cuentas y los permisos por rol (PR 7b) se prueban en `__tests__/cuentas/` (estado, filtro, orden y contador de pendientes), `__tests__/navigation/tools.test.ts` (herramientas de cada rol y roles de cada ruta) y `__tests__/auth/permissions.test.ts`, y los permisos por país (PR 10), en `__tests__/auth/countries.test.ts` y `__tests__/cuentas/accounts.test.ts`. Cada carpeta se ejecuta sola con `npm test -- __tests__/auth`, `__tests__/utils`, `__tests__/inventory` o `__tests__/telemetry`. Qué prueba cada archivo y su cobertura están en [`services/brasaland-api/TESTING.es.md`](../../services/brasaland-api/TESTING.es.md#pruebas-del-backoffice-jest) y en su sección de FE-019.

## Sesión

Todas las vistas exigen sesión salvo `/login`, `/register` (ticket AUTH-02), `/forgot-password` y `/reset-password` (ticket AUTH-03). El website público (`uis/website`) no se ve afectado.

| Ruta | Vista |
|---|---|
| `/login` | Email y contraseña (con botón para mostrarla). Inicia la sesión (el intermediario guarda el token en la cookie) y vuelve a la ruta de `?next=` (solo rutas internas), o a `/`. Muestra un aviso si la sesión caducó (`?reason=expired`), si la cuenta está desactivada (`?reason=inactive`) o tras restablecer la contraseña (`?reset=success`). Una cuenta que aún espera aprobación recibe el mensaje del 403 `pending_approval` de la API: "Tu cuenta está pendiente de aprobación." (PR 7b). Tiene el enlace "¿Olvidaste tu contraseña?" |
| `/register` | Email, contraseña (con botón para mostrarla) y perfil opcional (nombre y apellido, teléfono y dirección). Llama a `POST /users` y muestra "Tu cuenta está creada y pendiente de aprobación. Te avisaremos por correo.", sin iniciar sesión: la cuenta espera a que un admin la apruebe en `/cuentas` (PR 7b). Los errores de la API se muestran junto a cada campo |
| `/forgot-password` | Email. Llama a `POST /auth/forgot-password` y muestra siempre "Si esa dirección está registrada, recibirás un enlace en breve", sin revelar si la cuenta existe. Tras el envío, el formulario queda desactivado. Si la petición no llega a la API (sin conexión), muestra el error y deja reintentar |
| `/reset-password` | Abre el enlace del correo (`?token=`). Comprueba el enlace al abrirse (`POST /auth/reset-password/validate`): si no es válido, caducó o ya se usó, muestra el error y "Solicitar un nuevo enlace". Si sirve, pide la contraseña nueva y su confirmación (deben coincidir antes de llamar a la API), llama a `POST /auth/reset-password` y vuelve a `/login?reset=success`. No envía la URL con el token como `Referer` (`referrer: no-referrer`) |
| `/account/profile` | Requiere sesión. Muestra el email y el perfil (de `GET /auth/me`) y permite editar nombre y apellido, teléfono y dirección con `PUT /profiles/me`. Solo envía los campos cambiados; un campo vacío se borra. Al guardar se actualiza el nombre de la cabecera. También muestra el local de la cuenta (PR 5), de solo lectura: solo un admin lo asigna. Enlaza a `/account/change-password` |
| `/account/change-password` | Requiere sesión. Contraseña actual, nueva y confirmación (deben coincidir antes de llamar a la API). Llama a `POST /auth/change-password`: con éxito, el intermediario guarda en la cookie el token nuevo que devuelve la API (las sesiones anteriores dejan de valer), vacía el formulario y muestra "Contraseña actualizada."; una contraseña actual incorrecta (400) se muestra junto a ese campo |

Cómo funciona:

- **Sesión en una cookie `httpOnly` (PR 7a):** el token no llega al navegador. `app/api/auth/login` y `app/api/auth/change-password` lo reciben de la API y lo guardan en la cookie `brasaland_session` (`lib/bff/session.ts`): JavaScript no puede leerla, va con `SameSite=Lax`, con `Secure` fuera de `localhost`, y caduca con el token. El intermediario la convierte en `Authorization: Bearer <token>` en cada reenvío e ignora el `Authorization` que envíe el navegador. Al navegador solo le llegan los datos públicos del token (`user_id`, `issued_at`, `expires_at`), que `lib/auth/session.ts` guarda para la telemetría; si el navegador bloquea `localStorage`, la sesión funciona igual.
- **Escrituras de otros sitios (CSRF):** además de `SameSite=Lax`, el intermediario rechaza con 403 `cross_site_request` todo `POST`, `PUT`, `PATCH` o `DELETE` cuyo `Origin` (o, sin él, `Sec-Fetch-Site`) no sea el del backoffice, sin llamar a la API.
- **Protección:** sin la cookie, `proxy.ts` redirige las vistas protegidas a `/login?next=<ruta>` desde el servidor (no pasan por él las vistas públicas, `/api` ni los archivos estáticos). Las vistas protegidas viven en el grupo de rutas `app/(protegido)/`, y toda página creada ahí queda protegida. Su layout usa `SessionProvider`, que comprueba la sesión con `GET /auth/me` y no muestra nada hasta tenerla. `useSession()` da acceso al usuario, a `refresh` y a `logout`.
- **Fin de sesión:** ante un 401, o un 403 `inactive_user`, el cliente común borra la cookie (`POST /api/auth/logout`) y los datos de la sesión, y redirige al login con el motivo. "Cerrar sesión" (en la cabecera) hace lo mismo y lleva a `/login`.
- **Varias pestañas:** se avisan con `BroadcastChannel`. Si se cierra la sesión en otra pestaña, esta redirige al login; si se inicia con otra cuenta, recarga el usuario.

## Cuentas y permisos por rol

PR 7b (decisiones D4–D6 en `memory-bank/progress.md`). La API aplica todas las reglas de abajo; el backoffice solo evita ofrecer lo que la API rechazaría con un 403.

- **Registro con aprobación:** una cuenta nueva nace inactiva y pendiente de aprobación. Cada admin activo recibe un correo con el enlace a `/cuentas?estado=pendiente`, sin acciones de un clic. Quien se registró recibe otro cuando un admin aprueba la cuenta (con su rol, su local y el enlace al login) o la rechaza.
- **`/cuentas`, solo admins:** la lista de cuentas con nombre, email, rol, local, estado y fecha de alta, las pendientes primero, filtrada por estado con `?estado=` (`pendiente`, `activa` o `desactivada`). Aprobar pide el rol y el local y activa la cuenta; rechazar pide confirmación y la borra; editar cambia rol y local; desactivar y reactivar. Un admin no puede desactivarse ni cambiar su propio rol. Código en `components/cuentas/`, `lib/cuentas/` y el hook `useAccounts`.
- **Contador de pendientes:** los admins ven en la cabecera un icono de cuentas con el número de pendientes (`usePendingAccounts`), por si el correo no llega o falta `RESEND_API_KEY`. Se vuelve a pedir al navegar y tras aprobar o rechazar.
- **Herramientas por rol:** cada herramienta de `lib/tools.ts` declara los roles que la usan. El menú, la portada y las pestañas del inventario solo muestran las de la cuenta (`sectionsForRole`), y una sección que queda vacía desaparece. Abrir por URL una herramienta de otro rol muestra "Sin permiso" con los roles que pueden usarla (`components/auth/NoPermission.tsx`, desde `ProtectedShell` con `rolesForPath`), sin cargar la página ni pedir sus datos:

| Herramienta | admin | manager | user |
|---|---|---|---|
| Reporte semanal, alertas de precio, Talent Pipeline Tracker | ✅ | ✅ | — |
| Inventario (órdenes de su local, PR 5), incidencias (análisis, gestor, registro) | ✅ | ✅ | ✅ |
| Directorio de proveedores e historial de tarifas | ✅ | ✅ | ✅ |
| Proveedores: alta, tarifa, estado y compras | ✅ | ✅ | — |
| Pruebas de funciones, telemetría técnica, `/cuentas` | ✅ | — | — |

- **`/proveedores` para `user`:** solo consulta. Sin botón de alta, editor de tarifa, cambio de estado ni compras (consolidadas o por proveedor), con un aviso que lo explica (`canManageSuppliers` en `lib/auth/permissions.ts`).

### Permisos por país (PR 10)

Brasaland opera en Colombia y Florida. El país de una cuenta es el de su local: un admin ve los dos; un gerente, el suyo y el otro si un admin se lo abre; un usuario, el suyo. La API filtra cada lista y responde 403 `country_not_allowed` ("Estás intentando ver información no correspondiente a tu región") a lo que es de otro país; el backoffice deja de ofrecerlo con los países de `GET /auth/me` (`countries`, en `lib/auth/countries.ts`):

- **`/cuentas`:** el local es obligatorio al aprobar y para cualquier cuenta activa que no es de admin. A un gerente se le puede marcar «Ver también los datos de…» el otro país; la lista lo muestra junto al local («+ Estados Unidos»).
- **Filtros de país** (alertas de precio y proveedores): solo aparecen a quien ve los dos países.
- **Alta de proveedor:** solo ofrece los países de la cuenta, y elige el único si solo hay uno.
- **Gestor de incidencias:** los filtros y el formulario solo ofrecen las sedes de los países de la cuenta; `central`, solo a un admin.
- **Selectores de local:** `GET /locations` ya devuelve solo los locales de los países de la cuenta.

## Herramientas

| Ruta | Herramienta | Datos |
|---|---|---|
| `/` | Portada con las herramientas agrupadas en las mismas secciones que el menú (Reportes, Inventario, Proveedores, Incidencias y Herramientas), una tarjeta por herramienta, solo con las herramientas del rol de la cuenta | `lib/tools.ts` |
| `/talento` | Talent Pipeline Tracker: candidatos, status, stage y notas. El formulario de candidato se carga de forma diferida (`next/dynamic`) al abrirlo | API REST |
| `/incidencias` | Análisis de incidencias: sube el CSV de Operaciones, muestra el resumen y los registros inválidos con su motivo, y descarga `results.csv` | API de Brasaland, a través del intermediario |
| `/gestor-incidencias` | Gestor de incidencias: resumen (totales por estado, categoría, origen y sede, de `GET /incidents/summary`) y listado con filtros por `status`, `origin` y `branch`, de la más reciente a la más antigua. Cada bloque tiene su propia carga y su error con "Reintentar", así que un fallo del resumen no rompe el listado. Lista vacía y "sin resultados con los filtros" tienen su mensaje. Cada incidencia cambia de estado desde el listado (solo las transiciones válidas): el cambio se ve al momento y, si la API lo rechaza o falla, vuelve al estado anterior y avisa. Las fechas se muestran en UTC, porque el histórico se cargó como medianoche UTC. El listado pide a la API páginas de 50 (`limit` y `offset`) y muestra el total de `X-Total-Count`; "Mostrar más" pide la página siguiente, con su propia carga y su error con "Reintentar", y descarta las repetidas por `id`. Al cambiar un filtro vuelve a la primera página; al cambiar un estado, no. Con el filtro de estado, una incidencia que cambia de estado sigue en pantalla, no cambia el recuento y no hace saltar ninguna de la página siguiente (`lib/gestor-incidencias/pages.ts`) | API de Brasaland (dominio `incidents`, Supabase), a través del intermediario |
| `/gestor-incidencias/nueva` | Registrar incidencia (gestor de incidencias centralizado): título, descripción, categoría, origen y sede, con campos grandes para tablet. Valida los obligatorios antes de enviar; con `origin = branch` resalta la sede; el desplegable de sedes muestra los nombres del briefing ("Medellín Centro"). Durante el envío, el botón queda deshabilitado con un indicador de carga; los errores de la API aparecen junto a su campo y, tras el éxito, el formulario se limpia y confirma. Toda incidencia nueva empieza en `open` | API de Brasaland (dominio `incidents`, Supabase), a través del intermediario |
| `/proveedores` | Directorio de proveedores: listado de activos y suspendidos, filtros por país y categoría, alta, actualización de tarifa y activar o suspender. El formulario de alta se carga de forma diferida (`next/dynamic`) al abrirlo. Cada proveedor despliega su historial de tarifas (con quién registró cada una) y sus compras del período; al final, las compras consolidadas por proveedor y moneda de los últimos 30, 90 o 365 días, sin conversión (PR 6). El alta, la tarifa, el estado y las compras son de admins y gerentes; un `user` solo consulta el directorio y el historial de tarifas (PR 7b) | API de Brasaland (dominio `suppliers`, Supabase), a través del intermediario |
| `/inventario/ingredientes` | Inventario (Hito 5) **por local** (PR 5, D8): gerentes y usuarios ven fijo el stock de su local; el admin elige un local o "Todos los locales". En un local, cada ingrediente muestra su stock allí, su nivel frente al **mínimo de ese local** (sin stock, bajo o saludable) y ese mínimo, con su origen (el de su unidad o fijado para el local); el admin, o el gerente de ese local, lo cambia con "Cambiar" o vuelve al de la unidad (`PUT`/`DELETE /inventory/products/{id}/minimums/{location_id}`). El stock negativo, de órdenes anteriores al stock por local, sale con un aviso. "Todos los locales" muestra el total del briefing (`current_stock`) y, en "Por local", el stock de cada local, sin nivel (no hay un mínimo de toda la cadena). Una cuenta sin local ve por qué no puede registrar órdenes, y sin los enlaces de órdenes. Cada fila abre la entrada o la salida con el ingrediente elegido (`?ingredient_id=`). `/inventario` redirige aquí | API de Brasaland (dominio `inventory`, Supabase), a través del intermediario |
| `/inventario/ordenes/entrada` | Registrar entrada: local (los 14 del catálogo, con su nombre y su país; **fijo en el local de la cuenta** para gerentes y usuarios, PR 5; sin local, el formulario lo dice y no envía), ingrediente (solo los del país del local; por nombre, con SKU y unidad), cantidad, proveedor (de los activos del directorio con el país y la categoría del ingrediente; si no hay ninguno, un aviso enlaza al directorio) y coste en la moneda del local. Elegir un local de otro país quita el ingrediente y lo avisa. Valida antes de enviar; los errores de la API aparecen junto a su campo o en un aviso; tras el éxito confirma y se limpia. **Alerta de precio:** si el coste se desvía más del 10 % de la media de los últimos 90 días del mismo proveedor (al menos 3 entradas; `GET /inventory/orders?type=inbound&ingredient_id=X`), aparece un aviso bajo el coste mientras se escribe, sin bloquear el envío, y se repite en el mensaje de éxito. Es el mismo cálculo (`computePriceVariance`) y el mismo número que lleva el evento `ingredient_price_variance_detected` | Ídem |
| `/inventario/ordenes/salida` | Registrar salida: local (fijo en el de la cuenta para gerentes y usuarios, como en las entradas), ingrediente (solo los del país del local), cantidad y motivo (`consumption` o `waste`). Muestra **el stock de ese local** y su mínimo al elegir los dos (una salida solo puede usar el stock de su local, PR 5), avisa sin bloquear si la cantidad lo supera y muestra el 400 de stock insuficiente junto a la cantidad | Ídem |
| `/inventario/ordenes` | Historial de órdenes, solo lectura: entradas y salidas juntas, de la más reciente a la más antigua, con tipo, ingrediente, cantidad, proveedor o motivo, local (por su nombre), fecha y usuario (`user_uuid`, con "Tú" en las propias). Filtros por tipo e ingrediente (nombre o SKU, sin distinguir mayúsculas ni tildes) que aplica la API (`type` y `q`); el texto se envía 300 ms después de la última pulsación. Pide a la API páginas de 50 (`limit` y `offset`) y muestra el total de `X-Total-Count`, con el desglose de entradas y salidas (sin filtro de tipo, una petición más de una sola fila: `type=inbound&limit=1`; si falla, el recuento sale sin desglose). "Mostrar más" pide la página siguiente, con su propia carga y su error con "Reintentar", y descarta las repetidas por tipo e `id` | Ídem |
| `/inventario/alertas-precio` | Alertas de precio para Compras (admin y manager): los eventos `ingredient_price_variance_detected`, agrupados por ingrediente, primero los que más alertas tienen. Cada fila muestra el ingrediente y su país, el número de alertas, la última variación, la mayor subida y la mayor bajada, los proveedores afectados y la fecha de la última alerta; al abrirla, cada alerta (fecha, local, proveedor, coste unitario, media de 90 días con sus entradas y variación). Filtros: periodo (7, 30 o 90 días; 30 por defecto), país y sentido (subidas por defecto, para que los números cuadren con el KPI del reporte semanal; bajadas o las dos). Las subidas van en rojo con `+` y las bajadas en azul con `−`. Pide los eventos de su propio entorno de telemetría (`NEXT_PUBLIC_TELEMETRY_ENVIRONMENT`), así que las pruebas de desarrollo no se mezclan con los datos reales. Quien no es admin ni manager ve "Solo los administradores y los gerentes pueden ver las alertas de precio." La agrupación y el formato están en `lib/inventory-price-alerts.ts` | `GET /inventory/price-alerts` de la API (`listPriceAlerts` en `lib/inventory.ts`) |
| `/funciones` | Pruebas manuales de filtros, búsquedas, reportes y validaciones | Datos de ejemplo de `@repo/brasa-core` |
| `/telemetria` | Telemetría técnica (reporte técnico, solo administradores): el período del reporte y un bloque por métrica. `events_per_day`, con una barra por día apilada por nivel; `error_rate_by_type`, `api_latency_by_route` (con una barra de la media) y `auth_failure_rate`, en tablas. Dos fechas opcionales en UTC, las dos incluidas (el fin se envía como el día siguiente, porque la API lo toma como exclusivo) y "Últimos 7 días". Quien no es admin ve "Solo los administradores pueden ver el reporte técnico." Barras con Tailwind, sin librería de gráficos. El reporte es una tarea asíncrona (#DEV-55): la vista lo encola y consulta su estado cada 1 s (cada 2 s pasados 10 s), con "En cola" o "Calculando" mientras tanto, el error si la tarea falla y, a los 3 min, "El informe está tardando más de lo normal"; cambiar las fechas o salir de la vista cancela el sondeo | `POST /telemetry/report` y `GET /tasks/{task_id}` de la API, a través de `app/api/telemetry/report/route.ts` y `app/api/tasks/[taskId]/route.ts` |
| `/reporte-semanal` | Reporte Semanal de Costo y Merma por Local (admin y manager), para la dirección: el período ("Semana del lunes 16 al domingo 22 de noviembre de 2026") con semana anterior y siguiente; cuándo se actualizaron los datos y avisos (más de 8 días, actualización fallida, semana en curso, semana sin actividad); el resumen por país lado a lado (COP y USD, sin sumar); una sección por KPI con su nombre y "Qué mide" del briefing y una barra por local, de mayor a menor; y la tabla de los 14 locales. Importes en formato es-CO con su moneda, ratio en %. Quien no es admin ni manager ve "Solo los administradores y los gerentes pueden ver el reporte semanal." La sección "Frecuencia de alertas de precio" enlaza con `/inventario/alertas-precio`, que dice qué ingredientes y proveedores. Barras con Tailwind, sin librería de gráficos | `GET /reporting/weekly-location-performance` y `GET /reporting/pipeline-runs/latest` de la API, a través de `app/api/reporting/` (solo GET) |
| `/cuentas` | Cuentas (solo admins, PR 7b; no está en el menú: se abre desde el icono de cuentas de la cabecera): aprobar, rechazar, editar rol y local, desactivar y reactivar. Ver [Cuentas y permisos por rol](#cuentas-y-permisos-por-rol) | `GET /users`, `PUT /users/{id}` y `DELETE /users/{id}` de la API, a través del intermediario |

## Añadir una herramienta

1. Crea su ruta en `app/(protegido)/<herramienta>/`, para que exija sesión. El grupo no cambia la URL.
2. Pon sus archivos propios en `components/<herramienta>/` y `lib/<herramienta>/`. Las piezas reutilizables van directamente en `components/`.
3. Añade una entrada en `lib/tools.ts`, dentro de su sección de `toolSections`, con los `roles` que la usan (y, si tiene rutas fuera de su `href`, sus prefijos en `routes`). La API debe aplicar los mismos roles. La portada y la navegación se generan desde esa lista, filtrada por el rol de la cuenta: en la cabecera de escritorio, una sección con una sola herramienta es un enlace directo y una con varias, un desplegable (`components/NavDropdown.tsx`); en el menú móvil (`components/MobileNav.tsx`), cada sección muestra su cabecera con sus herramientas debajo.

Las áreas internas, incluida la formación, se incorporan aquí como herramientas, no como aplicaciones aparte. El filtro por rol solo afecta a la interfaz: la autorización real está en la API.

Las llamadas a la API de Brasaland se hacen con `apiJson` o `apiFetch` de `lib/api-client.ts`, que añaden el token, convierten los errores en `ApiError` (`status`, `code`, `message`, `details` por campo) y cierran la sesión ante un 401.

## Telemetría

El backoffice captura eventos de uso con un servicio propio, `lib/telemetry/` ([plan de telemetría](../../docs/telemetry/telemetry-plan.md), sección 13). **Todo el tracking pasa por una única función**:

```ts
import { track } from "@/lib/telemetry";

track("page_viewed", { route: "/inventario/ordenes", navigation_type: "client" });
```

- **Quien llama solo pasa el tipo y las propiedades.** El servicio añade el envelope: `eventId` (UUID generado al capturar), `timestamp` de la captura, `sessionId`, `userId`, `schemaVersion` del esquema de ese evento, `requestId`, `source: "browser"` y `environment`.
- **Allowlist.** `track()` comprueba cada evento contra `lib/telemetry/catalog.ts`, que se genera desde `docs/telemetry/event-schemas.json` (`npm run telemetry:catalog`). Un tipo desconocido, una propiedad obligatoria ausente o una clave fuera del allowlist hacen que el evento se descarte, con un aviso en la consola en desarrollo.
- **Envío por lotes.** Los eventos se acumulan en memoria y salen a `NEXT_PUBLIC_TELEMETRY_ENDPOINT` cada 10 segundos o al llegar a 20, lo que ocurra primero. Si el envío falla, se reintenta 3 veces (esperas de 1, 2 y 4 s) y después el lote se descarta. Al ocultar o cerrar la pestaña, lo pendiente sale con `navigator.sendBeacon`. Sin la variable, la telemetría está desactivada.
- **Sesión.** `sessionId` se crea al iniciar sesión y se guarda en `sessionStorage` (uno por pestaña). `userId` es el `sub` del token (el UUID de la cuenta, nunca el email). Sin sesión, los dos son `null`.
- **Correlación.** `apiFetch` envía un UUID nuevo en `X-Request-Id` en cada llamada; el intermediario lo reenvía y la API lo escribe en su log. Los eventos que nacen de una respuesta de la API llevan ese `requestId`, que la capa de datos fija con `withRequestId()` (`lib/telemetry/request-context.ts`).
- **Dónde se instrumenta.** Nunca en los componentes, sino en la capa de datos:
  - `lib/inventory.ts` emite las métricas obligatorias de las órdenes al recibir el 201: `inbound_order_created`, `ingredient_price_variance_detected` (con las entradas del producto: `GET /inventory/orders?ingredient_id=X&type=inbound`, no el historial entero), `outbound_order_created` o `stock_waste_registered` según el motivo (la merma, con su `unit_cost`: coste medio ponderado de las entradas del producto, pedidas igual), y `stock_threshold_triggered` 2.0.0 cuando la salida cruza el mínimo de su local (el stock del local antes y después y su mínimo vienen en el 201 de la salida, PR 5; `stock_after` también es el del local). Los cálculos están en `lib/telemetry/inventory-events.ts`;
  - `lib/api-client.ts` pasa cada llamada a `lib/telemetry/api-events.ts`: `api_latency_recorded` (siempre las lentas y las de error, 1 de cada 10 del resto) y, en los errores, `api_error_returned` (4xx), `api_connection_failed` (502, 504 o 500 del intermediario), `order_validation_failed`, `direct_stock_edit_rejected` cuando la API rechaza un cambio directo del stock (el 405 de "Ajustar stock" o un 422 por `current_stock`), `session_expired` y `auth_token_rejected` (401 de sesión, uno por token cada 60 s) y `password_reset_link_rejected`;
  - `lib/proveedores/api.ts`, `lib/gestor-incidencias/api.ts` y `lib/incidencias/api.ts` emiten `supplier_created`, `supplier_rate_updated`, `supplier_status_changed`, `incident_created`, `incident_status_changed`, `incident_transition_rejected` e `incident_report_analyzed` (cálculos en `lib/telemetry/business-events.ts`); `lib/inventory.ts` emite también `outbound_order_rejected`;
  - los formularios de entrada, salida, incidencia, proveedor, login y registro usan `useFormTelemetry` (`form_validation_failed` y `form_abandoned`, solo con nombres de campo), y el historial, el gestor y el directorio, `useListFilterTelemetry` (`list_filter_applied`; en el historial y el gestor, con el total de la API). `list_page_extended` sale de `useOrders` y `useIncidents` al pedir la página siguiente (`pageExtendedProperties`, en `lib/telemetry/navigation.ts`);
  - `lib/auth/api.ts` y `SessionProvider` emiten la autenticación: `login_failed` (`invalid_credentials`, `inactive_user` o `network_error`, nunca el email ni la contraseña), `login_succeeded` (al validar la sesión, con el rol), `logout_completed`, `user_registered`, `password_reset_completed` y `password_changed`;
  - `components/telemetry/TelemetryRoot.tsx`, en el layout raíz, emite `page_viewed` en cada vista, `frontend_error_captured` para `window.onerror` y `unhandledrejection` (las pantallas `error.tsx` y `global-error.tsx` lo emiten con `useReportBoundaryError`) y recoge Web Vitals con `useReportWebVitals`: LCP, CLS e INP salen en un `page_performance_recorded` por carga, al ocultar la pestaña y antes del `sendBeacon` (`lib/telemetry/lifecycle.ts`).
- **Receptor.** La URL apunta directamente a la API (`http://localhost:8000/telemetry/events`), sin pasar por el intermediario: es la única llamada del navegador a otro origen, y la API admite CORS solo para ella.

## Estructura

- `app/`: layout raíz (sin cabecera) y dos grupos de rutas:
  - `(protegido)/`: portada y una carpeta por herramienta, con el guard de sesión;
  - `(publico)/`: `login/`, `register/`, `forgot-password/` y `reset-password/`, con una cabecera sin navegación.
- `proxy.ts`: el proxy de Next.js (antes `middleware`), que manda al login las vistas protegidas sin cookie de sesión.
- `app/api/auth/`: las rutas propias de la sesión: `login/` y `change-password/` guardan el token en la cookie y `logout/` la borra.
- `app/api/[...path]/route.ts`: intermediario (BFF) hacia la API de Brasaland. El reenvío está en `lib/bff/proxy.ts`, que comparte con `app/api/telemetry/report/route.ts`, `app/api/tasks/[taskId]/route.ts` y `app/api/reporting/`: el reporte técnico de telemetría (`POST`), el estado de las tareas y las dos lecturas del reporte semanal, que la API sirve fuera de `/api/v1`, se reenvían al origen de `API_BASE_URL` (`http://localhost:8000/telemetry/report`, `http://localhost:8000/tasks/...`, `http://localhost:8000/reporting/...`). Next.js elige esa ruta antes que el catch-all.
  - Reenvía `GET`, `POST`, `PUT`, `PATCH` y `DELETE` de `/api/<ruta>` a `API_BASE_URL/<ruta>`, con las cabeceras `Content-Type`, `Accept` y `X-Request-Id` y el `Authorization` que construye con la cookie de sesión, sin aplicar lógica de negocio. Las cookies no se reenvían a la API. De la respuesta copia `Content-Type`, `Content-Disposition`, `X-Request-Id`, `X-Cache` y `X-Total-Count` (el total de los listados paginados, que `apiJsonWithTotal` de `lib/api-client.ts` lee).
  - La URL de la API se queda en el servidor y no hace falta CORS.
  - Si falta la variable responde 500 (`api_not_configured`); si la API no responde, 502 (`api_unavailable`); si tarda más de 15 segundos, corta la petición y responde 504 (`api_timeout`). En los tres casos el usuario recibe un mensaje genérico, y el log del servidor registra una línea `[BFF]` con el método, la ruta (sin query) y la causa; nunca cabeceras ni cuerpo.
- `components/`:
  - componentes base reutilizables, entre ellos `PasswordField`, con botón para mostrar la contraseña, `FileDropzone`, para cualquier herramienta que reciba archivos, y `TextAreaField`. `FormField`, `TextAreaField` y `LabeledSelect` admiten `size="lg"` para formularios táctiles;
  - `auth/` (`SessionProvider`, `ProtectedShell`, `AccountMenu`, `NoPermission` y los formularios de login, registro y recuperación de contraseña), `account/` (perfil y cambio de contraseña) y `cuentas/` (la pantalla de cuentas, PR 7b);
  - `talento/`, `funciones/`, `incidencias/`, `gestor-incidencias/`, `proveedores/`, `inventario/`, `reporte-semanal/` (el dashboard del reporte semanal) y `telemetria/` (la vista del reporte técnico; `telemetry/` es la captura de eventos).
- `hooks/`: hooks personalizados, entre ellos `useSession`, `useOrders` y `useIncidents` (listas paginadas por la API), `usePriceAlerts` (la página de alertas de precio) y `useDebouncedValue` (el buscador del historial).
- `lib/`: `tools.ts` (herramientas, sus roles, `sectionsForRole` y `rolesForPath`), `format.ts`, `api-client.ts`, `auth/` (con `permissions.ts`, los roles de cada acción), `telemetry/` (servicio de telemetría; ver [Telemetría](#telemetría)), `bff/proxy.ts` (reenvío del intermediario), `bff/session.ts` (cookie de sesión y comprobación de origen), `telemetry-report.ts` (cliente y formato del reporte técnico), `weekly-report.ts` (cliente, nombres de los KPIs, formato y avisos del reporte semanal) y una carpeta por herramienta. El inventario usa archivos `lib/inventory*.ts`: `inventory.ts` es su módulo de integración, el único que llama a `/api/inventory/...`. `inventory-price-alerts.ts` reúne los textos, los filtros y la agrupación por ingrediente de las alertas de precio, e `inventory-location.ts`, con qué local trabaja cada cuenta, quién cambia los mínimos y sus textos (PR 5).
- `scripts/generate-telemetry-catalog.mjs`: genera `lib/telemetry/catalog.ts` desde `docs/telemetry/event-schemas.json`.
- `types/`: tipos de la API (`api.ts` para los errores, `auth.ts` para usuarios y perfiles y `accounts.ts` para la lista de `/cuentas`).

## Limitaciones conocidas

- **El filtro por rol solo está en la interfaz:** ocultar una herramienta o un botón no protege nada por sí solo; la API responde 403 con los mismos roles. Si el rol cambia con la sesión abierta, el menú cambia cuando se vuelve a pedir `GET /auth/me` (al recargar o cuando otra pestaña inicia sesión).
- **Sin `login_failed` para las cuentas pendientes:** un intento de login de una cuenta que espera aprobación (403 `pending_approval`) no emite evento, porque el esquema no tiene ese motivo y añadirlo cambiaría el esquema.
- **`proxy.ts` solo mira si hay cookie:** con una cookie caducada o revocada, la vista se entrega sin su contenido, `GET /auth/me` responde 401 y el navegador va al login. La protección real de los datos está en la API.
- **Cerrar sesión depende del intermediario:** si `POST /api/auth/logout` no llega, la cookie sigue hasta que caduca el token.
- **Rutas nuevas en Docker:** `next dev`, como corre en el contenedor `uis`, no detecta las carpetas nuevas de `app/` (la página o la ruta del intermediario responden 404). Tras añadir una, `docker compose restart uis`. Los cambios en archivos existentes sí se detectan.
- **`/funciones` es temporal:** prueba las reglas de `@repo/brasa-core`, un paquete transitorio. Cuando esas reglas pasen al backend, debe retirarse o llamar a la API. No añadas cálculos de negocio a los frontends.
- **`/incidencias` descarga el último análisis de la API:** se guarda en memoria, así que si la API se reinicia hay que volver a subir el archivo, y si dos personas analizan a la vez, se descarga el más reciente.
- **`/proveedores` escribe en Supabase:** las altas y los cambios de tarifa o estado se guardan en las tablas de la migración 009 de la API, y cada cambio de tarifa queda en el historial. `uv run --env-file .env seed` (en la API) restaura los proveedores del briefing que falten. La interfaz no ofrece borrar proveedores: el flujo habitual es suspenderlos.
- **`/inventario` escribe en la base de la API:** con la API configurada contra Supabase, cada entrada o salida cambia el stock real y no se puede borrar (se corrige con una orden compensatoria). Para probar, arranca la API con una `DATABASE_URL` temporal (por ejemplo, SQLite). El stock de la salida se refresca al elegir el ingrediente y tras cada envío, no en tiempo real: la API aplica la regla con el stock del momento.
- **Altura de la cabecera:** `FilterBar` depende de su altura fija (57 px en móvil y 89 px desde `md`). Desde `xl`, la cabecera muestra el menú por secciones; por debajo no cabe junto a la cuenta, así que se usa un menú hamburguesa (`components/MobileNav.tsx`) cuyo panel se superpone a la página bajo la cabecera, sin cambiar su altura. "Mi perfil", "Cerrar sesión" y, para los admins, el icono de cuentas se muestran solo como iconos en todos los tamaños; en escritorio, un tooltip (`components/Tooltip.tsx`) muestra el nombre del usuario (o su email) y "Cerrar sesión" al pasar el ratón o llegar con el teclado.
- **API compartida:** el tracker usa una API de playground compartida, así que evita escrituras de prueba. Esa API es de terceros y no recibe el token de sesión.
- **Tras mover rutas, `tsc` puede fallar con tipos antiguos de `.next`:** se arregla borrando `.next`, que es un artefacto generado.
