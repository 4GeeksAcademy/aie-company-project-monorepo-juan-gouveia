# Brasaland backoffice

Internal application where Brasaland staff access their tools from a single place.

It addresses the needs in `CONTEXT.md` for modern internal systems. Its first tools support People and Culture recruiting and the review of business logic.

> _Spanish version: [README.es.md](./README.es.md)._

## Stack

Next.js 16 (App Router), React 19, TypeScript, and Tailwind CSS 4. It is an independent project: it shares no layout with `uis/website`.

## How to run it

Copy `.env.example` as `.env.local` and set the API URLs:

```bash
NEXT_PUBLIC_API_BASE_URL=<api-base-url>           # Tracker API
API_BASE_URL=http://localhost:8000/api/v1         # Brasaland API (services/brasaland-api)
NEXT_PUBLIC_TELEMETRY_ENDPOINT=http://localhost:8000/telemetry/events  # telemetry receiver
NEXT_PUBLIC_TELEMETRY_ENVIRONMENT=development     # environment of the events
```

Tools that use the Brasaland API need it to be running; see [`services/brasaland-api/README.md`](../../services/brasaland-api/README.md).

Then run:

```bash
npm install
npm run dev     # http://localhost:3001
npm run lint
npm run build
npm test                # Jest unit tests (__tests__/)
npm run test:coverage   # the same, with coverage (report in coverage/)
npm run telemetry:catalog  # regenerates lib/telemetry/catalog.ts after changing docs/telemetry/event-schemas.json
```

`npm install` links `@repo/brasa-core` from `packages/brasa-core`, so run it again after a fresh clone.

The Jest tests cover the authentication logic in `lib/auth/` (`__tests__/auth/`, ticket AUTH-088), the `lib/format.ts`, `toUserMessage` and `readJson` utilities (`__tests__/utils/`, ticket FE-019) and the inventory section (`__tests__/inventory/`, ticket BRD-0512): `lib/inventory.ts` calls with a mocked `fetch`, stock levels, form validation and the merged order history. The telemetry service has its own in `__tests__/telemetry/` (queue, sending, envelope, session, validation and catalog). The accounts screen and the role permissions (PR 7b) are tested in `__tests__/cuentas/` (status, filter, order and pending counter), `__tests__/navigation/tools.test.ts` (tools of each role and roles of each route) and `__tests__/auth/permissions.test.ts`, and the permissions by country (PR 10) in `__tests__/auth/countries.test.ts` and `__tests__/cuentas/accounts.test.ts`. Each folder runs on its own with `npm test -- __tests__/auth`, `__tests__/utils`, `__tests__/inventory` or `__tests__/telemetry`. What each file tests and its coverage are in [`services/brasaland-api/TESTING.md`](../../services/brasaland-api/TESTING.md#backoffice-tests-jest) and in its FE-019 section.

## Session

Every view requires a session except `/login`, `/register` (ticket AUTH-02), `/forgot-password` and `/reset-password` (ticket AUTH-03). The public website (`uis/website`) is not affected.

| Route | View |
|---|---|
| `/login` | Email and password (with a button to show it). Starts the session (the intermediary stores the token in the cookie) and returns to the `?next=` route (internal routes only), or to `/`. Shows a notice if the session expired (`?reason=expired`), the account is deactivated (`?reason=inactive`) or after a password reset (`?reset=success`). An account still waiting for approval gets the API's 403 `pending_approval` message: "Tu cuenta está pendiente de aprobación." (PR 7b). It has the "¿Olvidaste tu contraseña?" link |
| `/register` | Email, password (with a button to show it) and an optional profile (full name, phone and address). Calls `POST /users` and shows "Tu cuenta está creada y pendiente de aprobación. Te avisaremos por correo.", without logging in: the account waits until an admin approves it in `/cuentas` (PR 7b). API errors are shown next to each field |
| `/forgot-password` | Email. Calls `POST /auth/forgot-password` and always shows "Si esa dirección está registrada, recibirás un enlace en breve", without revealing whether the account exists. After sending, the form is disabled. If the request does not reach the API (no connection), it shows the error and lets the user retry |
| `/reset-password` | Opens the email link (`?token=`). It checks the link on load (`POST /auth/reset-password/validate`): if it is not valid, expired or already used, it shows the error and "Solicitar un nuevo enlace". If it works, it asks for the new password and its confirmation (they must match before calling the API), calls `POST /auth/reset-password` and returns to `/login?reset=success`. It does not send the URL with the token as `Referer` (`referrer: no-referrer`) |
| `/account/profile` | Requires a session. Shows the email and profile (from `GET /auth/me`) and lets the user edit full name, phone and address with `PUT /profiles/me`. Only changed fields are sent; an empty field is cleared. Saving updates the name in the header. It also shows the account's location (PR 5), read-only: only an admin assigns it. It links to `/account/change-password` |
| `/account/change-password` | Requires a session. Current password, new password and confirmation (they must match before calling the API). Calls `POST /auth/change-password`: on success the intermediary stores in the cookie the new token the API returns (earlier sessions stop working), clears the form and shows "Contraseña actualizada."; a wrong current password (400) is shown next to that field |

How it works:

- **Session in an `httpOnly` cookie (PR 7a):** the token never reaches the browser. `app/api/auth/login` and `app/api/auth/change-password` receive it from the API and store it in the `brasaland_session` cookie (`lib/bff/session.ts`): JavaScript cannot read it, it uses `SameSite=Lax`, `Secure` outside `localhost`, and it expires with the token. The intermediary turns it into `Authorization: Bearer <token>` on every forward and ignores any `Authorization` the browser sends. The browser only gets the token's public data (`user_id`, `issued_at`, `expires_at`), which `lib/auth/session.ts` keeps for telemetry; if the browser blocks `localStorage`, the session still works.
- **Cross-site writes (CSRF):** on top of `SameSite=Lax`, the intermediary rejects with 403 `cross_site_request` any `POST`, `PUT`, `PATCH` or `DELETE` whose `Origin` (or, without it, `Sec-Fetch-Site`) is not the backoffice's, without calling the API.
- **Protection:** without the cookie, `proxy.ts` redirects protected views to `/login?next=<route>` on the server (public views, `/api` and static files skip it). Protected views live in the `app/(protegido)/` route group, and any page created there is protected. Its layout uses `SessionProvider`, which checks the session with `GET /auth/me` and shows nothing until it has it. `useSession()` gives access to the user, `refresh` and `logout`.
- **Session end:** on a 401, or a 403 `inactive_user`, the shared client deletes the cookie (`POST /api/auth/logout`) and the session data, and redirects to the login with the reason. "Cerrar sesión" (in the header) does the same and goes to `/login`.
- **Several tabs:** they notify each other with `BroadcastChannel`. If the session is closed in another tab, this one redirects to the login; if it is started with another account, it reloads the user.

## Accounts and permissions by role

PR 7b (decisions D4–D6 in `memory-bank/progress.md`). The API applies every rule below; the backoffice only avoids offering what the API would reject with a 403.

- **Sign-up with approval:** a new account is born inactive and pending approval. Every active admin gets an email with a link to `/cuentas?estado=pendiente`, with no one-click actions. The person who signed up gets another email when an admin approves (with their role, location and the link to the login) or rejects the account.
- **`/cuentas`, admins only:** the list of accounts with name, email, role, location, status and sign-up date, pending ones first, filtered by status with `?estado=` (`pendiente`, `activa` or `desactivada`). Approving asks for the role and the location and activates the account; rejecting asks for confirmation and deletes it; editing changes role and location; deactivating and reactivating. An admin cannot deactivate themselves or change their own role. Code in `components/cuentas/`, `lib/cuentas/` and the `useAccounts` hook.
- **Pending counter:** admins see an accounts icon in the header with the number of pending accounts (`usePendingAccounts`), in case the email does not arrive or `RESEND_API_KEY` is missing. It is requested again on every navigation and after approving or rejecting.
- **Tools by role:** each tool in `lib/tools.ts` declares the roles that use it. The menu, the home page and the inventory tabs only show the account's tools (`sectionsForRole`), and a section left empty disappears. Opening a tool of another role by URL shows "Sin permiso" with the roles that can use it (`components/auth/NoPermission.tsx`, from `ProtectedShell` with `rolesForPath`), without loading the page or requesting its data:

| Tool | admin | manager | user |
|---|---|---|---|
| Weekly report, price alerts, Talent Pipeline Tracker | ✅ | ✅ | — |
| Inventory (orders of their own location, PR 5), incidents (analysis, manager, register) | ✅ | ✅ | ✅ |
| Supplier directory and rate history | ✅ | ✅ | ✅ |
| Suppliers: registration, rate, status and purchases | ✅ | ✅ | — |
| Function tests, technical telemetry, `/cuentas` | ✅ | — | — |

- **`/proveedores` for `user`:** read-only. No registration button, rate editor, status toggle or purchases (consolidated or per supplier), with a notice that explains it (`canManageSuppliers` in `lib/auth/permissions.ts`).

### Permissions by country (PR 10)

Brasaland operates in Colombia and Florida. The country of an account is the one of its location: an admin sees both; a manager, theirs and the other one if an admin opens it to them; a user, theirs. The API filters every list and answers 403 `country_not_allowed` ("Estás intentando ver información no correspondiente a tu región") to anything from another country; the backoffice stops offering it, using the countries from `GET /auth/me` (`countries`, in `lib/auth/countries.ts`):

- **`/cuentas`:** the location is required to approve and for any active account that is not an admin. A manager can get «Ver también los datos de…» the other country; the list shows it next to the location («+ Estados Unidos»).
- **Country filters** (price alerts and suppliers): they only appear to whoever sees both countries.
- **New supplier:** only offers the account's countries, and picks the only one if there is just one.
- **Incident manager:** the filters and the form only offer the branches of the account's countries; `central`, only to an admin.
- **Location selectors:** `GET /locations` already returns only the locations of the account's countries.

## Tools

| Route | Tool | Data |
|---|---|---|
| `/` | Home page with the tools grouped in the same sections as the menu (Reportes, Inventario, Proveedores, Incidencias and Herramientas), one card per tool, only with the tools of the account's role | `lib/tools.ts` |
| `/talento` | Talent Pipeline Tracker: candidates, status, stage, and notes. The candidate form is lazy loaded (`next/dynamic`) when opened | REST API |
| `/incidencias` | Incident analysis: uploads the Operations CSV, shows the summary and the invalid records with their reason, and downloads `results.csv` | Brasaland API, through the intermediary |
| `/gestor-incidencias` | Incident manager: summary (totals by status, category, origin and location, from `GET /incidents/summary`) and a list filtered by `status`, `origin` and `branch`, newest first. Each block has its own loading state and error with "Reintentar", so a summary failure does not break the list. An empty list and "no results for the filters" have their own message. Each incident changes status from the list (valid transitions only): the change shows at once and, if the API rejects it or fails, it goes back to the previous status and warns. Dates are shown in UTC, because the history was loaded as midnight UTC. The list asks the API for pages of 50 (`limit` and `offset`) and shows the total from `X-Total-Count`; "Mostrar más" requests the next page, with its own loading state and its own error with "Reintentar", and drops repeats by `id`. Changing a filter goes back to the first page; changing a status does not. With the status filter, an incident whose status changes stays on screen, does not change the count and does not make the next page skip any incident (`lib/gestor-incidencias/pages.ts`) | Brasaland API (`incidents` domain, Supabase), through the intermediary |
| `/gestor-incidencias/nueva` | Register an incident (centralized incident manager): title, description, category, origin and location, with large fields for tablets. It validates the required fields before sending; with `origin = branch` it highlights the location; the location drop-down shows the briefing names ("Medellín Centro"). While sending, the button is disabled with a loading indicator; API errors appear next to their field and, after success, the form is cleared and confirms. Every new incident starts as `open` | Brasaland API (`incidents` domain, Supabase), through the intermediary |
| `/proveedores` | Supplier directory: list of active and suspended suppliers, country and category filters, registration, rate updates and activating or suspending. The registration form is lazy loaded (`next/dynamic`) when opened. Each supplier expands its rate history (with who recorded each rate) and its purchases in the period; at the end, the consolidated purchases per supplier and currency for the last 30, 90 or 365 days, without conversion (PR 6). Registration, rate, status and purchases are for admins and managers; a `user` only consults the directory and the rate history (PR 7b) | Brasaland API (`suppliers` domain, Supabase), through the intermediary |
| `/inventario/ingredientes` | Inventory (Milestone 5) **per location** (PR 5, D8): managers and users see their own location's stock, fixed; an admin picks a location or "Todos los locales". In a location, each ingredient shows its stock there, its level against **that location's minimum** (out of stock, low or healthy) and the minimum, with where it comes from (the unit's or set for the location); the admin, or the manager of that location, changes it with "Cambiar" or goes back to the unit's (`PUT`/`DELETE /inventory/products/{id}/minimums/{location_id}`). Negative stock, from orders before the stock per location, shows with a notice. "Todos los locales" shows the briefing's total (`current_stock`) and, under "Por local", the stock of each location, with no level (there is no chain-wide minimum). An account without a location sees why it cannot record orders, and no order links. Each row opens the inbound or outbound form with that ingredient selected (`?ingredient_id=`). `/inventario` redirects here | Brasaland API (`inventory` domain, Supabase), through the intermediary |
| `/inventario/ordenes/entrada` | Record an inbound order: location (the 14 in the catalogue, with name and country; **fixed to the account's location** for managers and users, PR 5; without one, the form says so and does not submit), ingredient (only those from the location's country; by name, with SKU and unit), quantity, supplier (one of the active suppliers in the directory for the ingredient's country and category; if there are none, an alert links to the directory) and cost in the location's currency. Choosing a location in another country clears the ingredient and says so. Validates before sending; API errors appear next to their field or in an alert; on success it confirms and clears. **Price alert:** if the cost deviates more than 10 % from the 90-day average of the same supplier (at least 3 entries; `GET /inventory/orders?type=inbound&ingredient_id=X`), a notice appears under the cost while typing, without blocking the submission, and the success message repeats it. It is the same calculation (`computePriceVariance`) and the same number that the `ingredient_price_variance_detected` event carries | Same |
| `/inventario/ordenes/salida` | Record an outbound order: location (fixed to the account's location for managers and users, as in entries), ingredient (only those from the location's country), quantity and reason (`consumption` or `waste`). Shows **the stock of that location** and its minimum when both are chosen (an exit can only use its location's stock, PR 5), warns without blocking if the quantity exceeds it, and shows the insufficient-stock 400 next to the quantity | Same |
| `/inventario/ordenes` | Read-only order history: inbound and outbound orders together, newest first, with type, ingredient, quantity, supplier or reason, location (by name), date and user (`user_uuid`, with "Tú" on your own). Filters by type and ingredient (name or SKU, case- and accent-insensitive) applied by the API (`type` and `q`); the text is sent 300 ms after the last keystroke. It asks the API for pages of 50 (`limit` and `offset`) and shows the total from `X-Total-Count`, split into entries and exits (without a type filter, one more single-row request: `type=inbound&limit=1`; if it fails, the count has no split). "Mostrar más" requests the next page, with its own loading state and its own error with "Reintentar", and drops repeats by type and `id` | Same |
| `/inventario/alertas-precio` | Price alerts for Purchasing (admin and manager): the `ingredient_price_variance_detected` events, grouped by ingredient, with the most alerts first. Each row shows the ingredient and its country, the number of alerts, the latest variance, the largest rise and drop, the affected suppliers and the date of the latest alert; opening it lists each alert (date, location, supplier, unit cost, 90-day average with its entries, variance). Filters: period (7, 30 or 90 days; 30 by default), country and direction (rises by default, so the numbers match the weekly report KPI; drops or both). Rises are red with `+`, drops blue with `−`. It asks for the events of its own telemetry environment (`NEXT_PUBLIC_TELEMETRY_ENVIRONMENT`), so development tests do not mix with real data. Anyone who is not admin or manager sees "Solo los administradores y los gerentes pueden ver las alertas de precio." Grouping and formatting in `lib/inventory-price-alerts.ts` | `GET /inventory/price-alerts` from the API (`listPriceAlerts` in `lib/inventory.ts`) |
| `/funciones` | Manual tests for filters, search, reports, and validations | `@repo/brasa-core` sample data |
| `/telemetria` | Technical telemetry (technical report, admins only): the report period and one block per metric. `events_per_day`, with one bar per day stacked by level; `error_rate_by_type`, `api_latency_by_route` (with a bar for the mean) and `auth_failure_rate`, as tables. Two optional dates in UTC, both included (the end is sent as the next day, because the API treats it as exclusive) and "Últimos 7 días". Non-admins see "Solo los administradores pueden ver el reporte técnico." Bars built with Tailwind, no chart library. The report is an asynchronous task (#DEV-55): the view enqueues it and polls its state every 1 s (every 2 s after 10 s), showing "En cola" or "Calculando" meanwhile, the error if the task fails and, after 3 min, "El informe está tardando más de lo normal"; changing the dates or leaving the view cancels the polling | The API's `POST /telemetry/report` and `GET /tasks/{task_id}`, through `app/api/telemetry/report/route.ts` and `app/api/tasks/[taskId]/route.ts` |
| `/reporte-semanal` | Weekly cost and waste report per location ("Reporte Semanal de Costo y Merma por Local"; admin and manager), for leadership: the period in words with previous and next week; when the data was last updated and notices (older than 8 days, failed update, current week, week without activity); the per-country summary side by side (COP and USD, never added together); one section per KPI with its name and "what it measures" from the briefing and one bar per location, highest first; and the table of the 14 locations. Amounts in es-CO format with their currency, ratio as %. Anyone who is not admin or manager sees "Solo los administradores y los gerentes pueden ver el reporte semanal." The "Frecuencia de alertas de precio" section links to `/inventario/alertas-precio`, which shows which ingredients and suppliers. Tailwind bars, no chart library | `GET /reporting/weekly-location-performance` and `GET /reporting/pipeline-runs/latest` from the API, through `app/api/reporting/` (GET only) |
| `/cuentas` | Accounts (admins only, PR 7b; not in the menu: it opens from the accounts icon in the header): approve, reject, edit role and location, deactivate and reactivate. See [Accounts and permissions by role](#accounts-and-permissions-by-role) | `GET /users`, `PUT /users/{id}` and `DELETE /users/{id}` from the API, through the intermediary |

## Adding a tool

1. Create its route in `app/(protegido)/<tool>/`, so it requires a session. The group does not change the URL.
2. Put its own files in `components/<tool>/` and `lib/<tool>/`. Reusable pieces stay directly in `components/`.
3. Add an entry to `lib/tools.ts`, inside its section in `toolSections`, with the `roles` that use it (and, if it has routes outside its `href`, their prefixes in `routes`). The API must apply the same roles. The home page and navigation are generated from that list, filtered by the account's role: in the desktop header, a section with a single tool is a direct link and one with several is a dropdown (`components/NavDropdown.tsx`); in the mobile menu (`components/MobileNav.tsx`), every section shows its header with its tools below it.

Internal areas, including training, join this project as tools, not as separate applications. The role filter only affects the interface: real authorization lives in the API.

Calls to the Brasaland API go through `apiJson` or `apiFetch` in `lib/api-client.ts`, which add the token, turn errors into an `ApiError` (`status`, `code`, `message`, per-field `details`) and end the session on a 401.

## Telemetry

The backoffice captures usage events with its own service, `lib/telemetry/` ([telemetry plan](../../docs/telemetry/telemetry-plan.md), section 13). **All tracking goes through a single function**:

```ts
import { track } from "@/lib/telemetry";

track("page_viewed", { route: "/inventario/ordenes", navigation_type: "client" });
```

- **Callers only pass the type and the properties.** The service adds the envelope: `eventId` (UUID generated at capture time), the capture `timestamp`, `sessionId`, `userId`, the `schemaVersion` of that event's schema, `requestId`, `source: "browser"` and `environment`.
- **Allowlist.** `track()` checks every event against `lib/telemetry/catalog.ts`, generated from `docs/telemetry/event-schemas.json` (`npm run telemetry:catalog`). An unknown type, a missing required property or a key outside the allowlist drops the event, with a console warning in development.
- **Batched sending.** Events pile up in memory and go to `NEXT_PUBLIC_TELEMETRY_ENDPOINT` every 10 seconds or when 20 accumulate, whichever comes first. If sending fails, it retries 3 times (1, 2 and 4 s waits) and then drops the batch. When the tab is hidden or closed, whatever is pending goes out with `navigator.sendBeacon`. Without the variable, telemetry is disabled.
- **Session.** `sessionId` is created at login and kept in `sessionStorage` (one per tab). `userId` is the token's `sub` (the account UUID, never the email). Without a session, both are `null`.
- **Correlation.** `apiFetch` sends a new UUID in `X-Request-Id` with every call; the intermediary forwards it and the API writes it to its log. Events born from an API response carry that `requestId`, which the data layer sets with `withRequestId()` (`lib/telemetry/request-context.ts`).
- **Where it is instrumented.** Never in components, always in the data layer:
  - `lib/inventory.ts` emits the mandatory order metrics on the API's 201: `inbound_order_created`, `ingredient_price_variance_detected` (with the product's entries: `GET /inventory/orders?ingredient_id=X&type=inbound`, not the whole history), `outbound_order_created` or `stock_waste_registered` depending on the reason (waste carries its `unit_cost`: the quantity-weighted average cost of the product's entries, requested the same way), and `stock_threshold_triggered` 2.0.0 when the exit crosses its location's minimum (the location's stock before and after and its minimum come in the exit's 201, PR 5; `stock_after` is also the location's). The calculations live in `lib/telemetry/inventory-events.ts`;
  - `lib/api-client.ts` passes every call to `lib/telemetry/api-events.ts`: `api_latency_recorded` (always the slow and failed ones, 1 in 10 of the rest) and, on errors, `api_error_returned` (4xx), `api_connection_failed` (502, 504 or 500 from the intermediary), `order_validation_failed`, `direct_stock_edit_rejected` when the API rejects a direct stock change (the 405 from "Ajustar stock" or a 422 for `current_stock`), `session_expired` and `auth_token_rejected` (session 401s, one per token every 60 s) and `password_reset_link_rejected`;
  - `lib/proveedores/api.ts`, `lib/gestor-incidencias/api.ts` and `lib/incidencias/api.ts` emit `supplier_created`, `supplier_rate_updated`, `supplier_status_changed`, `incident_created`, `incident_status_changed`, `incident_transition_rejected` and `incident_report_analyzed` (calculations in `lib/telemetry/business-events.ts`); `lib/inventory.ts` also emits `outbound_order_rejected`;
  - the entry, exit, incident, supplier, login and registration forms use `useFormTelemetry` (`form_validation_failed` and `form_abandoned`, field names only), and the history, manager and directory use `useListFilterTelemetry` (`list_filter_applied`; in the history and the manager, with the API total). `list_page_extended` comes from `useOrders` and `useIncidents` when they request the next page (`pageExtendedProperties`, in `lib/telemetry/navigation.ts`);
  - `lib/auth/api.ts` and `SessionProvider` emit authentication: `login_failed` (`invalid_credentials`, `inactive_user` or `network_error`, never the email or password), `login_succeeded` (when the session is validated, with the role), `logout_completed`, `user_registered`, `password_reset_completed` and `password_changed`;
  - `components/telemetry/TelemetryRoot.tsx`, in the root layout, emits `page_viewed` on every view, `frontend_error_captured` for `window.onerror` and `unhandledrejection` (the `error.tsx` and `global-error.tsx` screens emit it through `useReportBoundaryError`) and collects Web Vitals with `useReportWebVitals`: LCP, CLS and INP go out in one `page_performance_recorded` per load, when the tab is hidden and before the `sendBeacon` (`lib/telemetry/lifecycle.ts`).
- **Receiver.** The URL points straight at the API (`http://localhost:8000/telemetry/events`), not through the intermediary: it is the browser's only call to another origin, and the API allows CORS just for it.

## Structure

- `app/`: root layout (no header) and two route groups:
  - `(protegido)/`: home page and one folder per tool, with the session guard;
  - `(publico)/`: `login/`, `register/`, `forgot-password/` and `reset-password/`, with a header without navigation.
- `proxy.ts`: the Next.js proxy (formerly `middleware`), which sends protected views without a session cookie to the login.
- `app/api/auth/`: the session's own routes: `login/` and `change-password/` store the token in the cookie and `logout/` deletes it.
- `app/api/[...path]/route.ts`: intermediary (BFF) to the Brasaland API. The forwarding lives in `lib/bff/proxy.ts`, shared with `app/api/telemetry/report/route.ts`, `app/api/tasks/[taskId]/route.ts` and `app/api/reporting/`: the telemetry technical report (`POST`), the task state and the two weekly report reads, which the API serves outside `/api/v1`, are forwarded to the origin of `API_BASE_URL` (`http://localhost:8000/telemetry/report`, `http://localhost:8000/tasks/...`, `http://localhost:8000/reporting/...`). Next.js picks that route before the catch-all.
  - It forwards `GET`, `POST`, `PUT`, `PATCH` and `DELETE` on `/api/<path>` to `API_BASE_URL/<path>`, with the `Content-Type`, `Accept` and `X-Request-Id` headers and the `Authorization` it builds from the session cookie, applying no business logic. Cookies are not forwarded to the API. From the response it copies `Content-Type`, `Content-Disposition`, `X-Request-Id`, `X-Cache` and `X-Total-Count` (the total of the paginated lists, read by `apiJsonWithTotal` in `lib/api-client.ts`).
  - The API URL stays on the server and CORS is not needed.
  - If the variable is missing it returns 500 (`api_not_configured`); if the API does not respond, 502 (`api_unavailable`); if it takes longer than 15 seconds, it cuts the request and returns 504 (`api_timeout`). In all three cases the user gets a generic message, and the server log records a `[BFF]` line with the method, the path (without query) and the cause; never headers or body.
- `components/`:
  - reusable base components, including `PasswordField`, with a button to show the password, `FileDropzone`, for any tool that receives files, and `TextAreaField`. `FormField`, `TextAreaField` and `LabeledSelect` accept `size="lg"` for touch forms;
  - `auth/` (`SessionProvider`, `ProtectedShell`, `AccountMenu`, `NoPermission` and the login, registration and password recovery forms), `account/` (profile and password change) and `cuentas/` (the accounts screen, PR 7b);
  - `talento/`, `funciones/`, `incidencias/`, `gestor-incidencias/`, `proveedores/`, `inventario/`, `reporte-semanal/` (the weekly report dashboard) and `telemetria/` (the technical report view; `telemetry/` is event capture).
- `hooks/`: custom hooks, including `useSession`, `useOrders` and `useIncidents` (lists paginated by the API), `usePriceAlerts` (the price alerts page) and `useDebouncedValue` (the history search box).
- `lib/`: `tools.ts` (tools, their roles, `sectionsForRole` and `rolesForPath`), `format.ts`, `api-client.ts`, `auth/` (including `permissions.ts`, the roles of each action), `telemetry/` (telemetry service; see [Telemetry](#telemetry)), `bff/proxy.ts` (proxy forwarding), `bff/session.ts` (session cookie and origin check), `telemetry-report.ts` (technical report client and formatting), `weekly-report.ts` (weekly report client, KPI names, formatting and notices), and one folder per tool. The inventory uses `lib/inventory*.ts` files: `inventory.ts` is its integration module, the only one that calls `/api/inventory/...`. `inventory-price-alerts.ts` holds the price alert texts, filters and grouping by ingredient, and `inventory-location.ts` which location each account works with, who changes minimums and their texts (PR 5).
- `scripts/generate-telemetry-catalog.mjs`: generates `lib/telemetry/catalog.ts` from `docs/telemetry/event-schemas.json`.
- `types/`: API types (`api.ts` for errors, `auth.ts` for users and profiles and `accounts.ts` for the `/cuentas` list).

## Known limitations

- **The role filter is only in the interface:** hiding a tool or a button does not protect anything by itself; the API answers 403 with the same roles. If a role changes while the session is open, the menu changes when `GET /auth/me` is requested again (on reload or when another tab starts a session).
- **No `login_failed` for pending accounts:** a login attempt by an account waiting for approval (403 `pending_approval`) emits no event, because the event schema has no reason for it and adding one would change the schema.
- **`proxy.ts` only checks that the cookie exists:** with an expired or revoked cookie, the view is delivered without its content, `GET /auth/me` returns 401 and the browser goes to the login. Real data protection lives in the API.
- **Logging out depends on the intermediary:** if `POST /api/auth/logout` does not get through, the cookie stays until the token expires.
- **New routes in Docker:** `next dev`, as it runs in the `uis` container, does not detect new folders under `app/` (the page or the intermediary route return 404). After adding one, run `docker compose restart uis`. Changes to existing files are detected.
- **`/funciones` is temporary:** it tests the rules in `@repo/brasa-core`, a transitional package. Once those rules move to the backend, it must be retired or call the API. Do not add business calculations to the frontends. Being a developer tool, an unexpected error shows a readable message plus the technical error (`detail`), instead of hiding it like the rest of the backoffice does.
- **`/incidencias` downloads the API's latest analysis:** it is kept in memory, so if the API restarts the file must be uploaded again, and if two people analyze at the same time, the most recent one is downloaded.
- **`/proveedores` writes to Supabase:** registrations and rate or status changes are saved in the tables of the API's migration 009, and every rate change goes into the history. `uv run --env-file .env seed` (in the API) restores the missing briefing suppliers. The interface does not offer deleting suppliers: the usual flow is to suspend them.
- **`/inventario` writes to the API's database:** with the API configured against Supabase, every inbound or outbound order changes the real stock and cannot be deleted (it is corrected with a compensating order). For testing, start the API with a temporary `DATABASE_URL` (for example, SQLite). The outbound stock refreshes when the ingredient is chosen and after each submission, not in real time: the API applies the rule with the stock at that moment.
- **Header height:** `FilterBar` depends on the fixed header height (57 px on mobile and 89 px from `md`). From `xl`, the header shows the menu by sections; below that it does not fit next to the account, so a hamburger menu (`components/MobileNav.tsx`) is used, whose panel overlays the page under the header without changing its height. "Mi perfil", "Cerrar sesión" and, for admins, the accounts icon are shown as icons only at every size; on desktop, a tooltip (`components/Tooltip.tsx`) shows the user's name (or email) and "Cerrar sesión" on hover or keyboard focus.
- **Shared API:** the tracker uses a shared playground API, so avoid test writes against it. That API is a third party and does not receive the session token.
- **After moving routes, `tsc` may fail on stale `.next` types:** delete `.next`, which is a generated artifact.
