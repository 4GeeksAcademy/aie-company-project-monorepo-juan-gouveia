# Propuesta de arquitectura del backend — Brasaland

> **Para:** Nicolás Park (CTO) y equipo Brasaland Digital
> **Estado:** borrador para revisión
> **Fecha:** 2026-10-28

---

## 1. Patrón arquitectónico

### 1.1 Recomendación

Propongo una **arquitectura en capas organizada por dominio de negocio**, con una excepción deliberada: las **integraciones con sistemas externos** (POS, tipo de cambio, proveedor de IA, correo) se aíslan detrás de interfaces propias, tomando de la arquitectura hexagonal solo la idea de puertos y adaptadores.

Descarto MVC y serverless como base, y descarto aplicar la arquitectura hexagonal a todo el sistema. Las secciones siguientes explican por qué, a partir de las características concretas de Brasaland.

### 1.2 Características de Brasaland que condicionan la decisión

| Característica | Qué le exige a la arquitectura |
|---|---|
| **Equipo pequeño construyendo desde casi cero.** No hay API interna, datos consolidados ni telemetría. | Una estructura que cualquiera entienda sin formación especial y que permita entregar endpoints útiles pronto. |
| **Las interfaces ya existen o existirán por separado:** el backoffice con sus herramientas internas, la web corporativa, la futura app de fidelización y los agentes de IA. | El backend no genera pantallas: expone una API JSON que consumen varios clientes distintos. |
| **Reglas que cambian según el país:** dos monedas (COP y USD), dos legislaciones laborales, dos zonas horarias y dos idiomas. | Un lugar único y comprobable para las reglas de negocio, fuera de los endpoints y de la base de datos. |
| **Muchos dominios con lógica mayoritariamente de registro y consulta:** candidatos, recetas, proveedores, locales y menús. | No imponer abstracciones pesadas donde la lógica es simple. |
| **Integraciones externas que van a cambiar:** un POS distinto en cada país, una tasa de cambio que hoy es fija (1 USD = 4000 COP) pero no lo será siempre, un proveedor de LLM para el asistente de dirección y el envío del informe semanal. | Poder sustituir o añadir una integración sin tocar las reglas de negocio. |
| **Procesos continuos y programados:** alertas cuando un local no registra ventas en horario de apertura, telemetría en tiempo real e informe automático cada lunes a las 7:00. | Soportar conexiones persistentes y tareas de fondo, no solo peticiones aisladas. |
| **Volumen modesto y previsible:** 14 locales y unas 115 personas. | Escalar no es el problema principal; la prioridad es la claridad y la consistencia de los datos. |

### 1.3 Evaluación de las alternativas

#### MVC (Modelo–Vista–Controlador)

MVC separa los datos (modelo), la presentación (vista) y la coordinación entre ambos (controlador). Nació para aplicaciones que generan la interfaz en el servidor.

- **En Brasaland, la vista no está en el backend.** Las pantallas viven en los proyectos Next.js; la API solo devuelve JSON. De MVC quedan el modelo y el controlador, y el patrón no indica dónde van las reglas de negocio.
- **En la práctica, las reglas acaban en los controladores o en los modelos del ORM.** Con reglas distintas por país, que se repetirían en ventas, compras, RRHH y dashboards, eso las dispersa por decenas de endpoints.
- **Lo útil de MVC ya está cubierto.** La separación entre presentación y lógica se consigue al tener frontend y backend como sistemas separados.

**Veredicto:** descartado como patrón del backend.

#### Arquitectura en capas

Organiza el código en niveles con responsabilidades distintas: **API** (endpoints y validación de entrada y salida), **servicios** (reglas de negocio) y **datos** (acceso a la base de datos). Cada capa solo usa la inmediatamente inferior.

A favor, en el contexto de Brasaland:

- **Encaja con FastAPI sin esfuerzo.** Los routers y los esquemas Pydantic forman la capa API; las dependencias de FastAPI conectan con los servicios.
- **Da un único lugar a las reglas por país.** La conversión de moneda, la hora local de cada restaurante o las reglas laborales viven en la capa de servicios y las reutilizan todos los endpoints y clientes.
- **Las reglas se pueden probar sin levantar la API.** Eso importa cuando un error de cálculo en el ticket promedio o en una conversión llega directamente al dashboard de dirección.
- **Es el patrón más conocido.** Reduce el tiempo de incorporación de cualquier miembro del equipo.

En contra, y cómo se mitiga:

- **Si las capas se aplican a todo el proyecto a la vez** (una carpeta con todos los endpoints, otra con todos los servicios), los dominios se mezclan y cuesta saber qué pertenece a qué. Por eso propongo aplicarlas **dentro de cada dominio**; la organización de módulos se detalla en la sección 2.
- **En los dominios simples, alguna capa solo pasa datos** de un nivel a otro sin añadir lógica. Es un coste pequeño que se acepta a cambio de una estructura uniforme.
- **La capa de servicios tiende a acoplarse a lo que está debajo.** Para las integraciones externas eso es un problema; de ahí la excepción del apartado 1.4.

**Veredicto:** elegido como patrón base.

#### Serverless

La lógica se despliega como funciones independientes que un proveedor cloud ejecuta bajo demanda.

A favor:

- Ningún servidor que mantener y, con poco tráfico, pago por uso.
- Encaja con tareas aisladas como generar y enviar el informe del lunes.

En contra:

- **No encaja con el tiempo real.** La telemetría, el dashboard en vivo y la vigilancia de locales sin ventas necesitan procesos continuos y conexiones persistentes, justo lo que peor resuelve este modelo.
- **Ata al proveedor cloud antes de tiempo.** Todavía no hay infraestructura ni hosting decididos.
- **Complica la base de datos relacional** con arranques en frío y conexiones abiertas desde muchas funciones.
- **Fragmenta la lógica** en funciones sueltas, más difíciles de seguir, depurar y probar en local para un equipo pequeño.
- **Es un modelo de despliegue, no de organización del código.** Aunque se adoptara, seguiría haciendo falta decidir cómo se estructuran las reglas de negocio.

**Veredicto:** descartado como base. Se puede reconsiderar para tareas programadas concretas cuando exista infraestructura.

#### Arquitectura hexagonal (puertos y adaptadores)

Coloca las reglas de negocio en un núcleo que no conoce la base de datos, ni HTTP, ni ningún proveedor. Se comunica con el exterior mediante interfaces propias (puertos) y sus implementaciones (adaptadores).

A favor:

- **Brasaland tiene un caso de manual:** dos POS distintos, uno por país, cuyas ventas deben llegar al sistema con el mismo formato. Con un adaptador por POS, las reglas de ventas no saben de qué terminal vienen los datos.
- **Lo mismo vale para el resto de integraciones.** La tasa de cambio, el LLM del asistente y el envío de correo se pueden cambiar de proveedor sin tocar el núcleo.

En contra:

- **Aplicada a todo el sistema**, cada dominio necesita interfaces, adaptadores y conversiones entre los modelos del núcleo y los de la base de datos. En dominios como candidatos, recetas o proveedores, de lógica mayoritariamente simple, eso multiplica los archivos sin aportar valor.
- **Exige experiencia en el patrón** y ralentiza las primeras entregas, justo cuando el objetivo es que la API central empiece a dar servicio.

**Veredicto:** no como arquitectura global. Sí se aplica su idea en los puntos de integración externa.

### 1.4 Decisión

**Arquitectura en capas dentro de cada dominio, con adaptadores para las integraciones externas.**

```
   Clientes: backoffice, web, app de fidelización, agentes de IA
                                   │  HTTP / JSON
  ┌────────────────────────────────▼──────────────────────────────┐
  │ API        endpoints y esquemas de entrada y salida            │
  ├───────────────────────────────────────────────────────────────┤
  │ Servicios  reglas de negocio (país, moneda, hora local, roles) │──▶ Interfaces propias
  ├───────────────────────────────────────────────────────────────┤        │
  │ Datos      modelos y consultas a la base de datos              │        ▼
  └────────────────────────────────┬──────────────────────────────┘    Adaptadores:
                                   ▼                                   POS Colombia · POS Florida
                             Base de datos                             tipo de cambio · LLM · correo
```

Reglas que se derivan de esta decisión:

1. **Los endpoints no contienen reglas de negocio.** Validan la entrada y la salida y delegan en un servicio.
2. **Las reglas de negocio, incluidas las que dependen del país, viven solo en la capa de servicios.**
3. **Solo la capa de datos accede a la base de datos.**
4. **Las dependencias apuntan siempre hacia abajo:** un servicio nunca importa un endpoint, y los datos nunca llaman a un servicio.
5. **Toda integración externa se usa a través de una interfaz definida por nosotros.** Un servicio no importa el SDK de un POS, de un banco ni de un proveedor de IA.

### 1.5 Consecuencias

**Lo que ganamos:**

- Un patrón que el equipo puede adoptar desde el primer endpoint, sin formación previa.
- Las reglas sensibles para el negocio (dinero, horarios, legislación) quedan en un solo sitio y se pueden probar.
- Cambiar de POS, pasar a una tasa de cambio variable o cambiar de proveedor de IA afecta a un adaptador, no a los dominios.
- Al estar organizado por dominios, un módulo que llegue a necesitar escalar por separado (por ejemplo, la ingesta de telemetría) se puede extraer después sin rehacer el resto.

**Lo que aceptamos:**

- Algo de código repetitivo en los dominios simples.
- **La separación depende de la disciplina del equipo.** FastAPI no impide saltarse capas, así que las reglas del apartado 1.4 tienen que vigilarse activamente (ver 6.4).

**Cuándo revisaríamos esta decisión:**

- Si un dominio concreto (previsiblemente ventas o inventario) acumula lógica compleja, se puede aplicar la arquitectura hexagonal completa solo a ese dominio.
- Si un proceso necesita escalar o desplegarse por separado, se extrae como servicio o worker independiente.

---

## 2. Estructura de carpetas y módulos

### 2.1 Criterio de separación

El backend se organiza en **dos niveles**, cada uno con un criterio distinto:

1. **Primer nivel: por dominio de negocio.** Cada carpeta representa una parte del negocio de Brasaland (recetas, ventas, inventario, fidelización…), no un tipo de archivo.
2. **Segundo nivel: por responsabilidad.** Dentro de cada dominio se aplican las capas de la sección 1: endpoints, reglas de negocio y acceso a datos.

**Por qué el dominio va primero.** Un cambio real en Brasaland casi siempre afecta a una sola área del negocio. Si Jake Morrison pide que las recetas tengan versiones, el cambio debe quedar dentro de `recipes/`, no repartido entre una carpeta de endpoints, otra de servicios y otra de modelos compartidas por todo el sistema. Organizar por dominio también:

- Permite repartir el trabajo del equipo por áreas sin pisarse.
- Hace visible quién es dueño de cada dato.
- Deja cada dominio listo para extraerse como servicio independiente si algún día lo necesita (sección 1.5).

**Qué convierte algo en un dominio.** Una parte del sistema merece su propio módulo cuando cumple la mayoría de estas condiciones:

- Tiene **vocabulario propio**: "merma", "stock mínimo" y "pedido" pertenecen a inventario; "puntos" y "canje", a fidelización.
- Tiene **datos propios** de los que es la única fuente de verdad.
- Tiene **reglas propias** que cambian por motivos distintos a las de otros módulos.
- Tiene un **responsable de negocio** identificable en la empresa.

Si algo no cumple estas condiciones, no es un dominio: es código compartido (`core/`) o una integración externa (`integrations/`).

### 2.2 Ubicación en el monorepo

El backend es un único servicio en `services/brasaland-api/`, siguiendo la convención del monorepo de una carpeta por servicio dentro de `services/`. Los frontends (`uis/`) y los agentes de IA (`agents/`) son clientes de esta API; cómo se relacionan con ella se describe en la sección 5.

En el backend, los nombres de carpetas, archivos y código van en **inglés**. La documentación y los comentarios siguen en español. Las rutas de los frontends pueden ir en español, porque las ve el usuario.

### 2.3 Estructura propuesta

```
services/brasaland-api/
├── app/
│   ├── main.py                 # Crea la aplicación y registra los routers de cada dominio
│   │
│   ├── core/                   # Código transversal, sin reglas de ningún dominio
│   │   ├── config.py           # Configuración por entorno
│   │   ├── database.py         # Conexión y sesión de base de datos
│   │   ├── security.py         # Autenticación y comprobación de permisos
│   │   ├── errors.py           # Formato único de errores de la API
│   │   ├── pagination.py       # Formato único de listados paginados
│   │   ├── money.py            # Importes con moneda (COP / USD)
│   │   └── timezones.py        # Hora local de cada país y conversión desde UTC
│   │
│   ├── domains/
│   │   ├── auth/               # Inicio de sesión (JWT), usuario actual y permisos (implementado)
│   │   ├── users/              # Cuentas: solo credenciales y rol (implementado; TinyDB, ver 2.7)
│   │   ├── profiles/           # Nombre visible y contacto de cada cuenta, uno a uno (implementado)
│   │   ├── locations/          # Locales: país, ciudad, moneda, zona horaria, horario
│   │   ├── menu/               # Productos que se venden y sus precios por país
│   │   ├── recipes/            # Recetas, versiones, traducciones y publicación a locales
│   │   ├── training/           # Itinerarios de incorporación y progreso por estación
│   │   ├── sales/              # Ventas normalizadas desde los POS de cada país
│   │   ├── inventory/          # Stock por local, mermas y pedidos de ingredientes
│   │   ├── procurement/        # Proveedores, historial de precios y compras (implementado en parte: compras consolidadas, ver 2.7)
│   │   ├── customers/          # CRM: clientes, historial y preferencias
│   │   ├── loyalty/            # Brasa Points: acumulación, saldo y canjes
│   │   ├── people/             # Empleados, ausencias, vacaciones y alta administrativa
│   │   ├── recruitment/        # Candidatos y notas (API del tracker del backoffice)
│   │   ├── telemetry/          # Eventos en tiempo real de los locales
│   │   ├── incidents/          # Incidentes operativos: validación y análisis de reportes (implementado)
│   │   ├── suppliers/          # Directorio de proveedores e historial de tarifas (implementado; Supabase desde el PR 6, ver 2.7)
│   │   └── reporting/          # Métricas y dashboards (solo lectura)
│   │
│   ├── integrations/           # Adaptadores a sistemas externos (sección 1.4)
│   │   ├── pos/                # Interfaz común + un adaptador por POS (Colombia, Florida)
│   │   ├── exchange_rates/     # Interfaz + adaptador de tasa fija (luego, tasa variable)
│   │   ├── llm/                # Interfaz + adaptador del proveedor de IA
│   │   └── email/              # Interfaz + adaptador de envío de correo
│   │
│   └── jobs/                   # Tareas programadas y de fondo, en un proceso aparte
│       ├── no_sales_alert.py   # Aviso cuando un local abierto no registra ventas
│       ├── loyalty_accrual.py  # Acumulación de Brasa Points a partir de las ventas nuevas
│       └── weekly_report.py    # Informe ejecutivo de los lunes
│
├── migrations/                 # Historial único de cambios del esquema de base de datos
├── tests/                      # Replica la estructura de app/ (tests/domains/recipes/…)
├── pyproject.toml              # Dependencias y configuración de herramientas
├── .gitignore                  # Excluye .env, entornos virtuales y cachés de Python
├── .env.example                # Variables de entorno necesarias, sin valores reales
├── Dockerfile
└── README.md                   # Cómo instalar, ejecutar y probar el servicio
```

Este árbol es el **mapa de destino**, no lo que se crea el primer día. Cada dominio se añade cuando se empieza a trabajar en él (ver 2.7).

### 2.4 Estructura interna de un dominio

Todos los dominios siguen la misma plantilla. Cada archivo pertenece a una única capa de la sección 1:

```
domains/recipes/
├── router.py        # Capa API:       endpoints del dominio
├── schemas.py       # Capa API:       formatos de entrada y salida (lo que ve el cliente)
├── service.py       # Capa servicios: reglas de negocio del dominio
├── repository.py    # Capa datos:     consultas a la base de datos
├── models.py        # Capa datos:     tablas del dominio
├── dependencies.py  # Piezas reutilizables por los endpoints (p. ej. "la receta existe")
└── exceptions.py    # Errores propios del dominio ("receta no publicada")
```

- **`schemas.py` y `models.py` se separan a propósito.** Lo que la API expone no tiene por qué coincidir con cómo se guarda. Por ejemplo, un empleado tiene datos internos que no deben salir en todas las respuestas, y el cliente no debe poder fijar campos como el identificador o la fecha de creación.
- **Si un dominio no necesita un archivo, no se crea.** `reporting/`, por ejemplo, no tiene tablas propias.
- **Una plantilla única** hace que quien conoce un dominio sepa moverse por cualquier otro.

### 2.5 Cómo se relacionan los dominios

Un único backend con una única base de datos hace muy fácil que los dominios se enreden: basta con importar el modelo de otro módulo y escribir en su tabla. Para evitarlo:

1. **Cada tabla tiene un solo dominio dueño**, y solo ese dominio escribe en ella.
2. **Un dominio solo usa otro a través de su `service.py`.** Nunca importa sus modelos ni su repositorio. Por ejemplo, si `inventory` necesita los productos vendidos ayer, se los pide a `sales.service`; no consulta la tabla de ventas.
3. **Las referencias entre dominios se hacen por identificador.** Una venta guarda el `location_id`, no una copia de los datos del local. Lo mismo ocurre con los ingredientes, que usan tres dominios: su dueño es `inventory` (es lo que se almacena y se pide), y `recipes` y `procurement` los referencian por identificador.
4. **Sin dependencias circulares.** Los dominios base (`auth`, con `users` y `profiles`; `locations`, `menu`) no dependen de nadie. Los operativos dependen de ellos. Entre los operativos, `loyalty` depende de `customers`, nunca al revés: una cuenta de puntos pertenece a un cliente (3.6).

   ```
   auth · locations · menu                        ← dominios base
          ▲
   recipes · training · sales · inventory · procurement
   customers · loyalty · people · recruitment · telemetry · incidents · suppliers
          ▲
   reporting                                      ← solo lee
   ```

5. **`reporting` es la única excepción a la regla 2, y es explícita.** Los dashboards de dirección y operaciones necesitan cruzar ventas, locales, inventario y personas. `reporting` puede **leer** datos de varios dominios mediante consultas de solo lectura, pero **nunca escribe**. Así se evita que cada dominio acabe con su propio endpoint de "métricas" y cálculos divergentes de, por ejemplo, el ticket promedio.

### 2.6 Qué va fuera de los dominios

| Carpeta | Qué contiene | Por qué no es un dominio |
|---|---|---|
| `core/` | Configuración, base de datos, seguridad, errores, paginación, dinero y zonas horarias. | Lo usan todos los dominios y no tiene reglas de una sola área del negocio. `money.py` y `timezones.py` están aquí porque **COP/USD y la hora local afectan a casi todos los dominios**: centralizarlos evita que cada uno resuelva la conversión a su manera. |
| `integrations/` | Una interfaz y sus adaptadores por cada sistema externo. | Son sistemas de terceros. Los dominios usan la interfaz y nunca el SDK del proveedor (sección 1.4). |
| `jobs/` | Procesos programados y de fondo. | Reutilizan los servicios de los dominios, pero se ejecutan como **un proceso aparte del que atiende la API**. Así una tarea lenta (generar el informe semanal) no afecta a los tiempos de respuesta de los endpoints. |
| `migrations/` | Cambios del esquema de base de datos. | Hay una sola base de datos y un solo historial; partirlo por dominio complicaría el orden de los cambios. |

### 2.7 Orden de creación de los módulos

Propuesta inicial, sujeta a las prioridades del sprint:

1. **`core/`, `auth/` y `locations/`.** Todos los demás dominios los necesitan.
2. **`recruitment/`.** Ya existe un frontend que lo consumirá, tras la adaptación descrita en 3.5, así que permite validar la estructura de punta a punta desde el primer sprint.
3. **`customers/` y `loyalty/`, empezando por el alta pública (3.6).** La web ya tiene el formulario de registro, y el alta no depende de ventas ni de los POS. Requiere la lectura pública de `locations/`. La acumulación de puntos se añade cuando exista `sales/`.
4. **Las otras dos áreas prioritarias del proyecto:**
   - Operaciones: `menu/`, `sales/` e `inventory/`.
   - Formación: `recipes/` y `training/`.
5. **El resto** (`procurement/`, `people/`, `telemetry/`, `reporting/`) según las prioridades de negocio.

**Primer dominio implementado: `incidents/`.** Se adelantó al orden anterior porque Operaciones necesitaba validar y resumir el CSV de incidentes que hasta ahora llevaba en una hoja de cálculo. No depende de base de datos, autenticación ni otros dominios, así que sirvió para validar la estructura de punta a punta. Mientras no exista `locations/`, valida los códigos de local (`COL-01`, `FLA-01`…) contra una lista fija; cuando exista, deberá consultarlos a `locations.service`. Su último análisis se guarda en memoria hasta que haya base de datos.

**Segundo dominio implementado: `suppliers/`.** Compras necesitaba sustituir la hoja de cálculo del directorio de proveedores, que circulaba por correo en varias versiones. Por indicación del CTO, guarda los datos en **TinyDB**, un archivo JSON sin servidor, hasta que se decida el motor de base de datos (sección 7). Su `database.py` y su `repository.py` eran lo único que conocía TinyDB, así que la migración a Supabase del PR 6 no tocó los endpoints. Arranca con los 15 proveedores del briefing (seeder idempotente) y no depende de otros dominios.

Cubre la parte de directorio que esta propuesta asignaba a `procurement/`: alta, consulta, tarifa vigente y estado. El PR 6 abordó el historial de precios y las compras: `suppliers/` pasó a ser la base de `procurement/` (sexto bloque, más abajo).

**Tercer bloque implementado: autenticación (`auth/`, `users/` y `profiles/`).** Ninguna ruta que exponga o modifique datos sensibles debe responder sin una sesión válida. Se resolvió así:

- **Tokens:** la API emite tokens JWT firmados (`POST /auth/login`) y es *stateless*: no guarda sesiones ni usa cookies.
- **Dependencia `get_current_user`:** valida el token en cada petición. Se declara al registrar el router de cada dominio, como recomienda 3.1. Hoy protege todas las rutas salvo el inicio de sesión, el registro y `/health`.
- **Usuarios y perfiles:** `users/` guarda solo credenciales y rol (`admin`, `manager` o `user`), y `profiles/` el nombre y el contacto.
- **Almacenamiento:** por indicación del CTO, ambos viven en **TinyDB** también después de introducir PostgreSQL, en un archivo propio. Los demás dominios guardan solo el identificador de la cuenta, con el nombre `user_uuid` (regla 3 de 2.5).
- **Frontend (ticket AUTH-02):** el backoffice tiene `/login`, `/register` y `/account/profile`, y protege el resto de vistas con un guard en el cliente. El token vivía en `localStorage`, como pedía el ticket; desde el PR 7a vive en una cookie `httpOnly` del intermediario y no llega al navegador (5.2). El website público no cambia.
- **Cuentas y permisos (PR 5 y PR 7b):** cada cuenta tiene un local (1–14), que limita las órdenes del inventario de gerentes y usuarios. El registro sigue siendo público, pero la cuenta nace inactiva hasta que un admin la aprueba en la pantalla `/cuentas` del backoffice. Cada herramienta declara los roles que la usan: la API los aplica en cada router (`require_admin`, `require_manager_or_admin`) y el backoffice solo muestra a cada cuenta sus herramientas.
- **Permisos por país (PR 10):** el país de una cuenta es el de su local. Un admin ve los dos países; un gerente, el suyo y los que le abra un admin; un usuario, el suyo. La API filtra cada dominio con `get_visible_countries` y responde 403 `country_not_allowed` a un recurso de otro país; las incidencias de `central` son solo de los admins.

**Cuarto bloque implementado: gestor de incidencias centralizado (dentro de `incidents/`).** Cualquier sede, la central o el equipo de atención al cliente registra incidencias desde el backoffice, y Operaciones las sigue desde un panel. Se resolvió así:

- **Mismo dominio:** el modelo (`models.py`), su repositorio (`incident_repository.py`) y sus rutas (`manager_router.py`, bajo `/api/v1/incidents`) conviven con el analizador del CSV, que no cambia.
- **Datos:** tabla `incidents` en el mismo archivo TinyDB que los proveedores hasta el PR 6; desde entonces, en Supabase (sexto bloque).
- **Ciclo de vida:** `open → in_progress | discarded` e `in_progress → resolved | discarded`. La API rechaza cualquier otra transición con 400.
- **Histórico:** `scripts/seed_incidents.py` carga el CSV del analizador una sola vez (idempotente), con las transformaciones del briefing.
- **Errores:** desde este bloque, cualquier excepción no controlada de la API responde 500 con un mensaje genérico; el detalle solo va al log.
- **Pendiente:** cuando exista `locations/`, `branch` deberá validarse contra sus locales en vez de una lista fija, y el filtro de "quejas de cliente abiertas más de 48 horas" que pide Operaciones (el modelo ya tiene lo necesario).

**Quinto bloque implementado: inventario (`inventory/`, Hito 5).** Operaciones necesitaba una única fuente de verdad del stock de ingredientes de los 14 locales, que hasta ahora se llevaba por WhatsApp y hojas de cálculo. Es el primer dominio en una base de datos de servidor. Se resolvió así:

- **Base de datos:** por decisión del tech lead, los datos de negocio del inventario viven en **Supabase** (PostgreSQL) y se modelan con **SQLModel**; la autenticación sigue en TinyDB. La API mantiene las dos conexiones a la vez. `core/database.py` tiene el motor SQLModel y una sesión por petición (`get_db`), como preveía 2.6.
- **Capas:** `models.py` (tablas ORM) y `schemas.py` (entrada y salida) son clases distintas; `service.py` tiene las reglas y `router.py` solo traduce HTTP. Al ser el primer dominio con ORM, las consultas viven en `service.py`, sin `repository.py` aparte.
- **Stock calculado:** no es una columna. Es siempre la suma de las entradas menos la suma de las salidas de cada ingrediente, calculada por la base de datos. Solo cambia registrando órdenes, y una salida que dejaría el stock en negativo se rechaza antes de escribir.
- **Trazabilidad:** cada orden guarda el `user_uuid` del usuario autenticado (regla 3 de 2.5), sin tabla de usuarios en Supabase.
- **Pendiente:** las migraciones de esquema (hoy `create_all` solo crea tablas nuevas), el stock por local cuando exista `locations/` y la relación con `procurement/` (las entradas vienen de proveedores; resuelta en el PR 6).

**Sexto bloque implementado: proveedores e incidencias en Supabase, y compras (PR 6).** Los dos dominios de negocio que seguían en TinyDB pasaron a Supabase, y Compras ganó el historial de precios y la visibilidad consolidada que pedía `CONTEXT.md`. Se resolvió así:

- **Datos:** tablas `suppliers`, `supplier_rate_history`, `incidents` e `incident_seed_log`, creadas solo por la migración 009, con RLS. `uv run copy-tinydb` copió los datos de TinyDB conservando sus IDs. Usuarios y perfiles siguen en TinyDB por directiva.
- **`suppliers/`** es dueño del directorio y del historial de tarifas (una fila en el alta y en cada cambio, con quién la registró). Expone a otros dominios un `service.py` de solo lectura: el ID de un proveedor por su nombre y los nombres por ID.
- **`inventory/`** guarda en cada entrada el `supplier_id` que le da `suppliers.service` (FK que puede ir vacía; `supplier_name` se mantiene) y rellena las anteriores él mismo, porque es el dueño de la tabla (regla 1 de 2.5). Expone `spend_by_supplier`: las entradas de un período agrupadas por proveedor y país.
- **`procurement/`** empieza con las compras consolidadas (`GET /purchases`, nombrada por recurso como pide 3.1). No tiene tablas: combina `inventory.service` y `suppliers.service` (regla 2). Las dependencias van `procurement → inventory → suppliers`, sin ciclos (regla 4); `tests/core/test_domain_boundaries.py` lo comprueba.
- **Pendiente:** los pedidos de compra (`POST /purchases`), la integración del directorio en `procurement/` si llega a necesitarse, y la conversión de moneda para comparar mercados.

**Excepción a "el backend es la fuente de verdad": `packages/shared`.** Las reglas del CSV de incidentes (validación y análisis) viven en un paquete Python del monorepo, `packages/shared` (`brasaland_shared`), porque la consigna del gestor exige que el script y la API compartan esa lógica desde `packages/shared/`. No contradice la decisión de 6.2, que va contra duplicar reglas en dos lenguajes: aquí hay una sola implementación, en Python, que la API instala como dependencia local y los scripts importan sin instalar nada. `packages/brasa-core` sigue siendo transitorio.

---

## 3. Organización de rutas y routers

### 3.1 Criterio de agrupación

- **Un router por dominio.** Cada dominio de la sección 2 declara sus rutas en su propio `router.py`. `main.py` solo registra esos routers; no define rutas de negocio.
- **Las URLs se nombran por recurso, no por dominio.** El cliente piensa en "proveedores" o "pedidos de ingredientes", no en "procurement". Por eso un dominio puede exponer más de un recurso: `procurement` publica `/suppliers` y `/purchases`.
- **La agrupación por dominio se refleja en las etiquetas (tags) de la documentación.** Cada router usa una etiqueta con el nombre de su dominio, con dos efectos:
  - La documentación automática de la API aparece agrupada por área del negocio.
  - El cliente TypeScript que los frontends generen a partir de la API tendrá un servicio por dominio (`RecipesService`, `SalesService`…), en lugar de tipos escritos a mano.
- **Una sola versión para toda la API.** Todas las rutas de negocio cuelgan de `/api/v1`. Se crea una versión nueva solo ante cambios incompatibles, y nunca por dominio: los frontends no deberían combinar versiones distintas de la misma API.
- **Requisitos comunes en el router, no en cada ruta.** Lo que se aplica a todo un dominio se declara una vez en su router: autenticación obligatoria, roles permitidos o errores habituales. Por ejemplo, todo `/employees` exige un rol de RRHH.

### 3.2 Convenciones de rutas

| Convención | Regla | Motivo |
|---|---|---|
| **Nombres** | Sustantivos en plural y en inglés, con guiones (`/ingredient-orders`). Los campos JSON van en `snake_case`. | Coherencia con el código (sección 2.2) y con el frontend actual, que ya usa `snake_case`. |
| **Anidación** | Como máximo un nivel, y solo cuando el recurso hijo no existe sin el padre: `/candidates/{id}/notes`, `/recipes/{id}/versions`. | Evita URLs largas y frágiles, y deja claro qué pertenece a qué. |
| **Métodos** | `GET` para consultar, `POST` para crear, `PATCH` para modificar parcialmente y `DELETE` para borrar. No se usa `PUT`, salvo en `/users/{id}` y en los perfiles (`/profiles/me` y `/profiles/{user_id}`), donde lo pidió el ticket de autenticación; allí actualiza solo los campos enviados. | Hoy el tracker debe hacer un `PATCH` extra porque el `PUT` de la API que consume reinicia `status` y `stage` (ver 3.5). |
| **Acciones de negocio** | Una operación que hace algo más que cambiar un campo se expone como un `POST` explícito: `POST /recipes/{id}/versions/{version}/publish`. | Publicar una receta la envía a los 14 locales. Debe ser una acción visible y auditable, no un `PATCH` de un campo `published`. |
| **Listados** | Los mismos parámetros en todos los dominios: `page`, `limit`, `q` (búsqueda) y filtros con nombre del campo (`status`, `location_id`, `from`, `to`). Siempre la misma respuesta: `{ data, meta: { total, page, limit } }`. | Hoy el tracker recibe dos formatos distintos de lista. Un formato único permite un único componente de tabla o paginación en los frontends. |
| **Errores** | El mismo formato en todos los dominios, con un código legible por máquina además del mensaje. | El frontend puede mostrar el error correcto sin interpretar textos. |
| **Valores cerrados** | Los estados y categorías se publican como valores cerrados en la documentación de la API (p. ej. los estados posibles de un candidato). | Hoy el tracker deduce los valores válidos de descripciones de texto. |
| **País y local** | Cada local tiene un `id` UUID, que es el que usan las referencias (`location_id`), y un `code` único y legible (`MED-01`). El país es un código ISO 3166-1 alfa-2 (`CO`, `US`); cada frontend muestra el nombre según el idioma. Se filtra con parámetros (`country`, `location_id`). Además, los permisos del usuario restringen automáticamente lo que ve: un supervisor de Medellín solo recibe sus locales aunque no filtre. | La operación es bicountry; la seguridad no puede depender de que el cliente envíe el filtro correcto. |
| **Dinero** | Todo importe va acompañado de su moneda. Los endpoints de informes aceptan `currency=COP\|USD` para devolver los totales convertidos. | Dirección necesita ver la cadena completa en una sola moneda (p. ej. "cuánto vendimos esta semana en Florida"). |
| **Fechas** | Se intercambian en formato ISO 8601 y en UTC. El servidor aplica la zona horaria de cada local cuando el filtro es "un día" de ese local. | Colombia y Florida tienen husos distintos, y Florida cambia de hora en verano. |

### 3.3 Mapa de rutas por dominio

Todas las rutas van precedidas de `/api/v1`. El mapa muestra los recursos principales y no pretende ser exhaustivo; cada dominio lo completa cuando se implemente.

| Dominio (tag) | Rutas | Principales clientes |
|---|---|---|
| **auth**, **users**, **profiles** (implementados) | `POST /auth/login` (inicio de sesión, devuelve un JWT) · `GET /auth/me` (usuario actual, rol y perfil) · `POST /users` (registro público; la cuenta espera la aprobación de un admin) · `GET /users` (solo admin) · `GET, PUT, DELETE /users/{id}` (la propia cuenta o un admin) · `GET, PUT /profiles/me` · `GET, PUT /profiles/{user_id}` (leer: el dueño o un admin; modificar: solo el dueño). Cada cuenta tiene rol y local; los permisos por rol están en cada router (PR 7b), y los de país, en cada dominio según el local de la cuenta (PR 10). | Todos los frontends |
| **locations** | `GET, POST /locations` · `GET, PATCH /locations/{id}` (código, país, ciudad, moneda, zona horaria, horario de apertura). La lectura es pública porque la web muestra las sedes y el registro las ofrece como favoritas (3.6). | Todos |
| **menu** | `GET, POST /menu-items` · `GET, PATCH /menu-items/{id}` (precios y disponibilidad por país) | Web, app de fidelización, backoffice |
| **recipes** | `GET, POST /recipes` (búsqueda por nombre o ingrediente, idioma) · `GET, PATCH /recipes/{id}` · `GET, POST /recipes/{id}/versions` · `POST /recipes/{id}/versions/{version}/publish`. La consulta de una receta acepta `servings` y `units` para ajustar porciones y unidades de medida. | Backoffice (formación) |
| **training** | `GET, POST /training-paths` · `GET, PATCH /training-paths/{id}` (itinerarios de incorporación) · `GET, POST /enrollments` (asignación de un empleado a un itinerario) · `GET, POST /enrollments/{id}/progress` (horas y tareas por estación) | Backoffice (formación) |
| **sales** | `GET /sales` (por local y rango de fechas) · `GET /sales/{id}` · `POST /sales/imports` (carga de ventas desde un POS) | Backoffice, `reporting`, jobs |
| **inventory** | `GET /ingredients` · `GET /stock` (por local) · `POST /stock/adjustments` · `GET, POST /waste-records` · `GET, POST /ingredient-orders` · `GET, PATCH /ingredient-orders/{id}` · `GET /ingredient-orders/suggestions` (pedido sugerido según ventas históricas y stock) | Backoffice (operaciones) |
| **procurement** | `GET, POST /suppliers` · `GET, PATCH /suppliers/{id}` · `GET, POST /suppliers/{id}/prices` (historial de precios) · `GET, POST /purchases` | Backoffice (compras) |
| **customers** | `GET, POST /customers` · `GET, PATCH /customers/{id}` · `GET /customers/{id}/orders` (historial) | Backoffice (marketing), app de fidelización |
| **loyalty** | `POST /loyalty/enrollments` (alta pública, ver 3.6) · `POST /loyalty/enrollments/verify` (confirmación del correo) · `GET /loyalty/accounts/{customer_id}` (saldo de Brasa Points) · `GET /loyalty/accounts/{customer_id}/transactions` · `POST /loyalty/redemptions` (canje). La acumulación de puntos no tiene endpoint público: la genera el sistema a partir de las ventas. | Web (alta), app de fidelización |
| **people** | `GET, POST /employees` · `GET, PATCH /employees/{id}` · `GET, POST /absences` · `PATCH /absences/{id}` (aprobación o rechazo de vacaciones y ausencias) | Backoffice (RRHH) |
| **recruitment** | `GET, POST /candidates` · `GET, PATCH /candidates/{id}` · `GET, POST /candidates/{id}/notes` · `DELETE /candidates/{id}/notes/{note_id}` | Backoffice (Talent Pipeline Tracker) |
| **incidents** | `POST /incidents/analyze` (sube el CSV de incidentes y devuelve el resumen: válidos, inválidos con su motivo, categorías, estados y satisfacción) · `GET /incidents/results/export` (descarga el último análisis como CSV) | Backoffice (operaciones) |
| **suppliers** | `GET, POST /suppliers` (filtros `country` y `category`, combinables) · `GET, DELETE /suppliers/{id}` (`DELETE` solo para corregir datos; lo habitual es suspender) · `PATCH /suppliers/{id}/rate` (registra el timestamp del cambio) · `PATCH /suppliers/{id}/status` (`active` / `suspended`) · `GET /suppliers/{id}/rate-history` (historial de tarifas; sigue el vocabulario del briefing, `rate`, en lugar del `/prices` previsto para `procurement`). En Supabase desde el PR 6; ver 2.7 sobre su relación con `procurement`, que publica `GET /purchases` (compras consolidadas). | Backoffice (compras) |
| **telemetry** | `POST /telemetry/events` (eventos enviados por los locales) · `GET /telemetry/stream` (flujo en tiempo real para el dashboard; tecnología pendiente, ver sección 7) | Locales, dashboard operativo |
| **reporting** | `GET /reports/sales` (por país, local y periodo, en `currency`) · `GET /reports/locations/ranking` (p. ej. ticket promedio por local) · `GET /reports/hr` (rotación, absentismo, cobertura por país) · `GET /reports/executive-summary` | Dashboards, asistente de IA de dirección |

### 3.4 Rutas fuera de los dominios

| Ruta | Para qué | Condiciones |
|---|---|---|
| `GET /health` | Comprobar que el servicio y la base de datos responden. | Fuera de `/api/v1` y sin autenticación, para que la usen la infraestructura y los monitores. |
| `/docs` y `/openapi.json` | Documentación interactiva y contrato de la API, generados automáticamente. | Disponibles en desarrollo y pruebas; en producción, ocultos o protegidos. El contrato es la base para generar el cliente de los frontends. |

`integrations/` y `jobs/` **no exponen rutas propias**. Los jobs llaman directamente a los servicios de los dominios. Las integraciones entran por el dominio al que alimentan; por ejemplo, las ventas de un POS llegan por `POST /sales/imports`, y el adaptador de cada POS las traduce al formato común. Si algún POS solo puede enviar datos mediante avisos automáticos (webhooks), se añadirá una ruta específica dentro de `sales`, sin crear un dominio nuevo.

### 3.5 Transición del talent-pipeline-tracker

El tracker es el único frontend que ya consume una API, y sus tipos documentan los problemas del contrato actual (`uis/backoffice/types/record.ts`). La nueva API debe resolverlos, no reproducirlos:

| Situación actual | Decisión en la nueva API |
|---|---|
| El recurso se llama `records`, un nombre genérico. | `/candidates`, con el vocabulario del dominio. |
| `status` y `stage` llegan como texto libre; el front deduce los valores válidos. | Valores cerrados publicados en el contrato. |
| `GET /records` responde `{ total, page, limit, data }` y `GET /records/{id}/notes` responde `{ data, meta: { total } }`. | Formato único de listados en toda la API (3.2). |
| `POST` y `PUT` ignoran `status` y `stage`, y el front los corrige con un `PATCH` adicional. | La creación acepta el estado inicial y las modificaciones se hacen con `PATCH`, sin `PUT`. |
| Tipos escritos a mano a partir de pruebas contra la API. | Cliente generado desde el contrato de la API. |

**Consecuencia:** el tracker tendrá que adaptarse, cambiando la URL base, las rutas y los tipos. El cambio se concentra en `lib/talento/api.ts`, `lib/talento/labels.ts` y `types/record.ts`, y alcanza a los componentes del tracker que usan esos tipos. Propongo hacerlo en el mismo sprint en que se implemente `recruitment/`, en lugar de mantener rutas `/records` por compatibilidad: arrastrar el contrato antiguo dejaría a la nueva API con las mismas inconsistencias desde el primer día.

### 3.6 Alta pública en Brasa Points

El formulario de registro de la web lo completa una persona sin sesión, así que su ruta no puede exigir autenticación. Esta es la única escritura pública de la API.

**Flujo.** `POST /loyalty/enrollments` recibe el formulario. `loyalty` pide a `customers`, a través de su servicio, que cree el cliente con sus datos y preferencias, y abre una cuenta de puntos pendiente de confirmar. La cuenta se activa cuando la persona confirma su correo con `POST /loyalty/enrollments/verify`.

**Solo registro.** El alta no crea credenciales: el cliente no inicia sesión ni consulta sus puntos en línea. Esa capacidad se añadirá cuando exista la app de fidelización (sección 7).

**Protecciones obligatorias:**

- **Límite de peticiones** para frenar los registros automatizados.
- **Respuesta neutra:** la API contesta igual si el correo ya existe o no, para que el alta no revele quién es cliente.
- **Registro del consentimiento:** se guarda qué aceptó cada persona (términos y ofertas por correo) y cuándo.
- **Validación en el backend:** las comprobaciones del formulario solo mejoran la experiencia; la decisión final es del servicio.

**Rutas públicas separadas.** La sección 3.1 declara la autenticación en el router de cada dominio. Para que esa protección siga aplicándose por defecto, las rutas públicas (`/loyalty/enrollments` y la lectura de `/locations`) se declaran en un router público aparte dentro de su dominio.

### 3.7 Regla de acumulación de Brasa Points

> **Pendiente de confirmar con Marketing.** `CONTEXT.md` no define esta regla: es un supuesto de trabajo, no un hecho del negocio.

| País | Regla |
|---|---|
| Colombia | 1 punto por cada 10.000 COP |
| Estados Unidos | 1 punto por cada 2 USD |

- **Base del cálculo:** el total pagado en cada venta, en la moneda del país del local.
- **Redondeo:** solo puntos enteros por venta; la fracción se descarta y no se acumula para la siguiente compra.
- **Configuración:** la regla se guarda por país en `loyalty`, de modo que cambiarla no exija tocar el código. No depende de `exchange_rates`.

A la tasa fija de 1 USD = 4000 COP, un cliente en Estados Unidos acumula 1,25 veces más puntos por el mismo valor consumido. Marketing debe tenerlo en cuenta al fijar el valor de los canjes.

---

## 4. Influencia de las convenciones estándar de FastAPI

Las secciones 2 y 3 no parten de cero: se apoyan en cómo se estructuran habitualmente los proyectos FastAPI. Esta sección explica qué tomamos de esas convenciones, qué adaptamos a Brasaland y por qué, sin repetir el detalle que ya está en las secciones anteriores.

Fuentes consultadas: la documentación oficial de FastAPI, la plantilla oficial *Full Stack FastAPI Template* y la guía comunitaria *FastAPI Best Practices*. Los enlaces están en la sección 8.

### 4.1 Estructura de carpetas

| Convención | Qué adoptamos | Qué cambiamos y por qué |
|---|---|---|
| **Documentación oficial ("Bigger Applications"):** un `main.py` pequeño que registra routers, con las rutas agrupadas en una carpeta `routers/` y las dependencias compartidas en un archivo común. | `main.py` solo registra routers y no contiene rutas de negocio (3.1). | No agrupamos por tipo de archivo. La guía oficial muestra una aplicación con dos o tres áreas; con 14 dominios, una carpeta `routers/` y otra `models/` con decenas de archivos mezclarían áreas del negocio sin relación entre sí (2.1). |
| **Guía comunitaria:** un paquete por dominio con sus propios archivos de rutas, esquemas, modelos, servicio, dependencias y excepciones, más el código transversal en la raíz (configuración, base de datos, paginación, errores). | La plantilla interna de cada dominio (2.4) y la carpeta `core/` (2.6) siguen esta convención casi sin cambios. | Añadimos un archivo `repository.py`, que separa las consultas a la base de datos de las reglas de negocio, como exige la capa de datos de la sección 1. Añadimos también `integrations/` y `jobs/`, que la guía no contempla: Brasaland tiene POS por país, tareas programadas y proveedores externos que no encajan en ningún dominio. |
| **Plantilla oficial *Full Stack*:** backend y frontend en carpetas separadas, cada uno con su README, sus dependencias y su configuración de Docker. | El backend vive en `services/brasaland-api/`, separado de los frontends de `uis/` (2.2), con `pyproject.toml`, `Dockerfile`, `.env.example` y `README.md` propios (2.3). | En la plantilla, la API sirve el frontend desde el mismo dominio. En Brasaland, frontends y API son sistemas separados en orígenes distintos, así que las llamadas que salen del navegador exigen que la API autorice ese origen (CORS, ver 5.4). |

### 4.2 Routers

La documentación oficial propone dividir la aplicación en routers, cada uno con un **prefijo**, unas **etiquetas** y unas **dependencias comunes**, y registrarlos todos desde `main.py`. De ahí salen tres decisiones de la sección 3:

- **Un router por dominio,** registrado bajo `/api/v1`. FastAPI permite añadir el prefijo de versión al registrar el router, sin repetirlo en cada ruta.
- **Requisitos comunes declarados en el router.** La autenticación y los roles se definen una vez por dominio. FastAPI ejecuta las dependencias del router antes que las de cada ruta, lo que garantiza que ninguna ruta del dominio quede desprotegida por olvido.
- **Etiquetas por dominio.** Según la documentación oficial, las etiquetas no solo agrupan la documentación: los generadores de clientes TypeScript crean un servicio por etiqueta. Ese es el motivo para elegir la etiqueta por dominio y no por recurso.

### 4.3 Modelos y esquemas

La documentación oficial recomienda **no usar un único modelo** para la tabla, la entrada y la salida. Propone varios modelos derivados de una base común:

- uno para la tabla,
- uno para lo que se devuelve al cliente,
- uno para crear,
- uno para modificar, con todos los campos opcionales.

Su argumento es concreto: con un único modelo, el cliente podría fijar campos que le corresponden al servidor (el identificador) y la API expondría campos internos.

Esta recomendación es la base de dos decisiones ya documentadas:

- **La separación entre `schemas.py` y `models.py` en cada dominio (2.4).** Es especialmente relevante en `people/`, `customers/` y `auth/`, que guardan datos personales o credenciales que no deben aparecer en todas las respuestas.
- **El uso de `PATCH` con campos opcionales para modificar (3.2).** Solo se actualiza lo que el cliente envía.

La librería concreta para definir tablas y esquemas está pendiente (sección 7). El patrón de modelos separados se aplica con cualquiera de las opciones.

### 4.4 Configuración

La documentación oficial recomienda definir la configuración como una **clase tipada que lee variables de entorno**. Se valida al arrancar y se entrega a las rutas como una dependencia, lo que permite sustituirla en las pruebas. Adoptamos ese enfoque con estas reglas:

- **Toda la configuración entra por variables de entorno:** cadena de conexión a la base de datos, orígenes permitidos para los frontends, credenciales de POS, del proveedor de IA y del correo, y entorno (desarrollo, pruebas o producción).
- **El servicio no arranca si falta una variable obligatoria o tiene un formato inválido.** Es preferible fallar al desplegar que descubrir el error en mitad de un cierre de caja.
- **El repositorio contiene `.env.example`**, con los nombres de las variables y sin valores reales. El `.env` con valores reales nunca se sube al repositorio.
- **Una configuración general en `core/config.py`.** Solo las integraciones que tengan credenciales propias (cada POS, el proveedor de IA, el correo) definen su propia sección de configuración, junto a su adaptador. La guía comunitaria sugiere dividir la configuración por módulo. La adoptamos solo para las integraciones, porque son las únicas partes con credenciales y valores propios. Para los dominios sería fragmentar sin necesidad.
- **La documentación interactiva de la API depende del entorno.** Visible en desarrollo y pruebas, oculta o protegida en producción (3.4).

La investigación también cubrió temas que no afectan a la estructura, como la base de datos, la autenticación o las tareas en segundo plano. Se recogen como decisiones pendientes en la sección 7.

---

## 5. Frontend y backend como sistemas separados

Brasaland tendrá varios clientes de una misma API:

- el backoffice, que reúne las herramientas internas de cada área (talento, formación, RRHH, operaciones, compras y marketing),
- la web corporativa,
- la app de fidelización,
- los agentes de IA.

Esta sección define cómo se relacionan con el backend. Algunas piezas ya aparecen en secciones anteriores; aquí se reúnen y se completan.

### 5.1 Un solo repositorio, sistemas independientes

**Decisión: mantener el monorepo actual.** Frontends y backend viven en el mismo repositorio, pero se construyen, se configuran y se despliegan por separado.

"Separados" se refiere a los **sistemas**, no a los repositorios. Es fácil confundirlo. Lo que hace independientes al frontend y al backend no es dónde está guardado el código, sino tres reglas:

1. **No comparten código.** El backend no importa nada de `uis/`, y los frontends no importan nada de `services/`.
2. **Se comunican solo por HTTP**, a través del contrato de la API (5.2).
3. **Cada uno tiene su propia configuración, dependencias y despliegue.**

Por qué el monorepo encaja con Brasaland:

- **Un cambio de contrato y su adaptación en el frontend pueden ir juntos.** La transición del tracker a `/candidates` (3.5) se revisa y se integra en un solo cambio, en lugar de coordinar dos repositorios.
- **Un equipo pequeño mantiene un solo lugar** para el contexto del negocio, la documentación y las reglas de trabajo, que hoy viven en la raíz del repositorio.
- **Ya es la estructura del proyecto,** y el repositorio separa por carpetas los frontends (`uis/`), los servicios (`services/`) y los agentes (`agents/`).

Por qué no repositorios separados:

- Aportan permisos y ciclos de publicación independientes por equipo, algo que Brasaland no necesita con un único equipo de tecnología.
- Su coste sería sincronizar versiones del contrato entre repositorios en cada cambio.

**Lo que hay que cuidar:**

- El repositorio mezcla dos ecosistemas (Node.js y Python) y no tiene herramientas comunes en la raíz. Las comprobaciones automáticas (pruebas, linter, construcción) deben ejecutarse **solo en el proyecto que cambió**, para que tocar el tracker no obligue a probar el backend y viceversa.
- **Excepción temporal:** mientras exista `packages/brasa-core` (6.2), un cambio en ese paquete también debe comprobar `uis/backoffice`, que depende de él.
- La regla 1 no la impone ninguna herramienta. Se vigila en las revisiones de código.

### 5.2 Comunicación a través del contrato de la API

- **La única fuente de verdad es el contrato que publica el backend** (`/openapi.json`, sección 3.4). FastAPI lo genera automáticamente a partir de las rutas y los esquemas; nadie lo escribe a mano.
- **Cada frontend genera su cliente TypeScript a partir de ese contrato** y lo guarda en su propia carpeta. Hoy el tracker define sus tipos a mano y los ha tenido que deducir probando la API (3.5). Con un cliente generado, si el backend cambia un campo, el frontend deja de compilar en lugar de fallar en producción.
- **Flujo de un cambio en la API:**
  1. Se modifica el backend.
  2. Se regenera el cliente en los frontends afectados.
  3. Se corrigen los errores de tipo que aparezcan.
  4. Todo se integra en el mismo cambio, gracias al monorepo.
- **Los agentes de IA son clientes como cualquier otro.** Llaman a la API por HTTP con sus propias credenciales y permisos; nunca acceden directamente a la base de datos (2.2).
- **Desde dónde sale cada llamada depende del cliente:**
  - **Web, lecturas.** Las páginas piden sedes y menú desde el servidor de Next.js, para que el contenido llegue en el HTML.
  - **Web, alta de Brasa Points.** El formulario llama a `POST /loyalty/enrollments` directamente desde el navegador (3.6). Así el límite de peticiones ve la IP real del visitante.
  - **Backoffice.** Usa el servidor de Next.js como intermediario (patrón *Backend for Frontend*): una única ruta genérica (`app/api/[...path]/route.ts`) reenvía las peticiones a la API. El ticket AUTH-02 pidió guardar el token en `localStorage`; el PR 7a lo llevó a lo que preveía esta sección: el intermediario guarda el token en una cookie `httpOnly` (`SameSite=Lax`, `Secure` fuera de `localhost`) al iniciar sesión y lo añade en `Authorization: Bearer` en cada reenvío, así que un script inyectado no puede leerlo. Rechaza las escrituras que no vienen del propio backoffice (comprobación de `Origin`). Sin cookie, el proxy de Next.js (`proxy.ts`) manda las vistas protegidas al login desde el servidor; con cookie, un guard en el cliente comprueba la sesión con la API. La API no cambia: sigue sin sesiones ni cookies y recibe el token en la cabecera.
    - **Cambio respecto a la versión anterior de esta propuesta:** antes la sesión vivía en una cookie inaccesible desde JavaScript, el token nunca llegaba al navegador y `proxy.ts` redirigía al login.
    - **Coste:** un script inyectado en la página podría leer el token.
    - **Alternativa:** si la seguridad lo exige más adelante, volver a la cookie solo cambia el intermediario y el guard; las vistas y la API no se tocan.
- **El intermediario no contiene lógica.** Solo reenvía peticiones, con su token. No valida el token, no aplica reglas de negocio ni decide permisos: eso sigue en la API.
- **La autorización vive siempre en el backend.** Que un frontend oculte un botón no protege nada: cada ruta de la API comprueba los permisos por sí misma (3.1, 3.2), sea quien sea el cliente.
- **Un solo backoffice, con herramientas según los permisos.** Las áreas internas no son aplicaciones separadas, sino herramientas de `uis/backoffice`. `GET /auth/me` devuelve los permisos del usuario, y cada entrada de `lib/tools.ts` declara el permiso que necesita para aparecer en la portada y la navegación. Es solo un filtro de interfaz: la API rechaza igualmente cualquier petición sin permiso, aunque alguien escriba la URL de una herramienta a mano.

### 5.3 Variables de entorno en cada lado

La configuración del backend se describe en 4.4. En los frontends hay una diferencia importante con Next.js:

- **Las variables con prefijo `NEXT_PUBLIC_` se incrustan en el código que se descarga en el navegador** al construir la aplicación. Cualquier usuario puede leerlas.
- **Regla:** en un frontend, solo son variables públicas las que sería aceptable publicar en una página web, como la URL base de la API que usa el formulario de la web (`NEXT_PUBLIC_API_BASE_URL`). Claves, tokens y credenciales de proveedores nunca van en un frontend; pertenecen al backend.
- **Consecuencia:** como el valor queda fijado al construir, cada entorno (desarrollo, pruebas, producción) necesita su propia construcción de la web apuntando a su API.
- **El backoffice no necesita variables públicas para la API.** Sus llamadas salen del servidor de Next.js (5.2), así que la URL de la API es una variable de servidor, sin el prefijo `NEXT_PUBLIC_`.

**Cada proyecto tiene su propio archivo de entorno y su propio `.env.example`.** No hay un `.env` compartido en la raíz: mezclaría la configuración de sistemas que se despliegan por separado y facilitaría exponer en un frontend un secreto del backend.

**Hay un punto de coordinación obligatorio entre ambos lados:** la URL de la API que conoce la web y la lista de orígenes que autoriza el backend (5.4) deben coincidir en cada entorno. Si no coinciden, el navegador bloquea las peticiones aunque los dos sistemas funcionen correctamente por separado.

### 5.4 CORS

Un navegador solo permite que una página llame a una API de otro origen si esa API lo autoriza expresamente. El origen es la combinación de protocolo, dominio y puerto.

En Brasaland, los frontends y la API son siempre orígenes distintos:

- en desarrollo, porque se ejecutan en puertos distintos;
- en producción, porque se publican en dominios distintos.

Solo la web llama a la API desde el navegador, y únicamente para el alta de Brasa Points (5.2). El resto del tráfico sale de servidores de Next.js y no pasa por CORS. Por tanto, CORS es necesario desde que exista esa ruta, con una lista muy corta. Política propuesta:

- **Lista explícita de orígenes permitidos**, distinta por entorno y leída de una variable de entorno del backend. Hoy solo incluye la web; el backoffice no está en la lista porque usa un intermediario (5.2).
- **Nunca el comodín `*`.** Además de abrir la API a cualquier web, deja de funcionar en cuanto las peticiones llevan credenciales, como la cabecera de autenticación que usarán todas las rutas protegidas.
- **Solo los métodos y cabeceras que el navegador necesita:** hoy, `POST` y la cabecera de tipo de contenido para el alta.

Dos aclaraciones para el equipo, porque son fuente habitual de confusión:

- **CORS no es un mecanismo de seguridad de la API.** Solo lo aplican los navegadores. Un script, un agente de IA, un POS o una app móvil nativa pueden llamar a la API sin pasar por CORS. Lo que protege la API es la autenticación y la autorización.
- **Un error de CORS casi nunca es un error del frontend.** Normalmente significa que el origen no está en la lista del backend para ese entorno (5.3).

### 5.5 Despliegue independiente

Frontend y backend se despliegan por separado, así que durante un tiempo convivirán una versión nueva de uno con la anterior del otro. Para que eso no rompa nada:

- **Los cambios de la API se despliegan primero y son compatibles con lo anterior.** Por ejemplo, un campo nuevo se añade sin retirar el antiguo. Después se despliegan los frontends que lo usan, y solo entonces se retira lo obsoleto.
- **Un cambio que no se pueda hacer de forma compatible requiere una nueva versión de la API** (`/api/v2`, sección 3.1). Mientras tanto, la versión anterior sigue disponible hasta que todos los clientes hayan migrado.

La transición del tracker (3.5) es la excepción. Como hoy consume otra API y no la nuestra, se cambia de una vez en el sprint en que se implementa `recruitment/`.

**Construcción del backoffice.** Mientras exista `packages/brasa-core`, el backoffice no puede construirse solo con su carpeta: la construcción usa la raíz del repositorio como contexto. Si se empaqueta con la salida `standalone` de Next.js, también necesita `outputFileTracingRoot`. Esta excepción, junto con la de 5.1, desaparece al eliminar el paquete (6.2), y con ella la dependencia `file:`, `transpilePackages` y `turbopack.root`.

---

## 6. Riesgos y puntos de atención

La estructura propuesta solo funciona si se aplica con constancia: FastAPI no impide saltarse ninguna de sus reglas (1.5). Esta sección recoge qué podría salir mal, empezando por lo que ocurriría si el equipo no la sigue.

### 6.1 Qué puede salir mal si no se sigue la estructura

#### Reglas de negocio escritas en los endpoints

- **Qué pasaría.** Cada endpoint resuelve a su manera la conversión COP/USD, la hora local o el cálculo del ticket promedio. El dashboard ejecutivo, el informe del lunes y el ranking de locales acaban mostrando **cifras distintas para la misma pregunta**, por ejemplo "cuánto vendimos esta semana en Florida". La dirección deja de confiar en los datos, que es justo el problema que este proyecto debe resolver.
- **Señal de alerta.** Un `router.py` que hace cálculos, importa la base de datos o contiene condiciones del tipo "si el país es Colombia…".
- **Cómo evitarlo.** Las reglas 1 y 2 de la sección 1.4. Dinero y zonas horarias solo a través de `core/` (2.6), y métricas compartidas solo en `reporting` (2.5).

#### Un dominio que escribe en las tablas de otro

- **Qué pasaría.** Por comodidad, `inventory` descuenta stock consultando directamente la tabla de ventas, y `loyalty` suma puntos escribiendo junto a cada venta. Cuando `sales` cambie su esquema (por ejemplo, para admitir el formato del POS de Florida), **inventario y fidelización fallarán sin que nadie lo haya previsto**. Además, el monolito dejaría de poder dividirse: ningún módulo podría extraerse sin arrastrar a los demás (1.5).
- **Señal de alerta.** Un dominio que importa `models.py` o `repository.py` de otro dominio.
- **Cómo evitarlo.** Las reglas de 2.5: cada tabla tiene un único dueño y un dominio solo usa otro a través de su `service.py`.

#### Integraciones externas usadas sin su adaptador

- **Qué pasaría.** `sales` llama directamente a la librería del POS colombiano. Cuando se integre el de Florida, o cuando cualquiera de los dos cambie de proveedor, **habrá que reescribir las reglas de ventas** en lugar de añadir un adaptador. Además, las pruebas de ventas pasarían a depender de un POS real. Lo mismo ocurre con la tasa de cambio, que hoy es fija y algún día será variable.
- **Señal de alerta.** Una librería de un proveedor importada fuera de `integrations/`.
- **Cómo evitarlo.** La regla 5 de la sección 1.4.

#### Tipos del frontend escritos a mano o sin regenerar

- **Qué pasaría.** Se repiten los problemas que hoy tiene el tracker (3.5): valores deducidos a ojo, envoltorios de respuesta inesperados y llamadas extra para corregir lo que la API ignora. Un cambio del backend **rompe el frontend en producción en lugar de en la compilación**.
- **Cómo evitarlo.** Clientes generados desde el contrato y regenerados en el mismo cambio que modifica la API (5.2).

#### "Arreglar" un error de configuración abriendo la puerta

- **Qué pasaría.** Ante un error de CORS, alguien configura el comodín `*` para "que funcione". O, para no pasar por el backend, coloca una clave de un proveedor en una variable `NEXT_PUBLIC_`. En el primer caso la API acepta peticiones de cualquier web. En el segundo, **la clave queda publicada en el navegador** de cualquier usuario.
- **Cómo evitarlo.** Las políticas de 5.3 y 5.4. Un error de CORS se resuelve añadiendo el origen correcto a la lista del entorno.

#### Procesos pesados dentro de la API

- **Qué pasaría.** El informe semanal o la comprobación de locales sin ventas se ejecutan en el mismo proceso que atiende a los usuarios. **Cada lunes a las 7:00 el backoffice va lento** justo cuando la dirección consulta los datos de la semana.
- **Cómo evitarlo.** Este trabajo va en `jobs/`, en un proceso aparte (2.6).

#### Fechas guardadas en hora local

- **Qué pasaría.** "Ventas de hoy" se calcula mal en los locales de Florida durante el horario de verano. La alerta de "local sin ventas en horario de apertura" **salta cuando el local aún está cerrado**, o no salta cuando debería. Una alerta que falla unas cuantas veces deja de tomarse en serio.
- **Cómo evitarlo.** Fechas en UTC y conversión con la zona horaria de cada local, siempre a través de `core/timezones.py` (3.2).

### 6.2 Riesgos del proyecto

| Riesgo | Por qué importa | Respuesta propuesta |
|---|---|---|
| **Reglas de negocio duplicadas en TypeScript y en Python.** El paquete `packages/brasa-core` ya implementa validaciones y cálculos (margen, ticket promedio, métricas por país), y la herramienta `/funciones` del backoffice los usa. | Si el backend las reimplementa y alguien sigue usando las de `brasa-core`, habrá dos versiones de la misma regla que divergen con el tiempo. | El backend pasa a ser la fuente de verdad de las reglas de negocio. `brasa-core` es transitorio: queda como referencia para portar la lógica y no se amplía con reglas ni consumidores nuevos. Cuando se complete la migración, `/funciones` se retira o pasa a usar la API, y el paquete se elimina. Las reglas que deben compartir la API y los scripts de `scripts/` (hoy, las del CSV de incidentes) van en el paquete Python `packages/shared`, que la API instala: siguen existiendo una sola vez y en Python (ver el cuarto bloque de 2.7). |
| **No sabemos cómo funcionan los POS.** Solo sabemos que hay uno distinto en cada país y que no están integrados. | Determina si las ventas llegan por carga periódica, por avisos automáticos (webhooks) o por exportación de archivos. Eso afecta a `sales` y a la puntualidad de las alertas. | Averiguarlo antes de empezar `sales/`. La interfaz común (`integrations/pos/`) permite avanzar con un adaptador de prueba mientras tanto. |
| **Base de datos, autenticación e infraestructura sin decidir.** | La estructura no depende de ellas, pero el primer endpoint real sí. | Cerrar las decisiones de la sección 7 antes del primer sprint de desarrollo. |
| **Construir los 14 dominios antes de tiempo.** | El árbol de 2.3 es un mapa de destino. Crear carpetas vacías o modelos especulativos para todos los dominios ralentiza al equipo y fija fronteras antes de conocer bien el negocio. | Crear cada dominio cuando se empiece a trabajar en él (2.7). |
| **La excepción de `reporting` se convierte en una puerta trasera.** | Si `reporting` empieza a escribir datos, o si otros dominios copian su forma de leer tablas ajenas, la regla de 2.5 deja de existir en la práctica. | `reporting` solo hace consultas de solo lectura, y la excepción no se extiende a ningún otro dominio sin una decisión explícita. |
| **Personal de cocina en el backoffice.** La formación forma parte del backoffice. | Quien se forma necesita una cuenta y un permiso propios, normalmente desde el móvil y en un área con alta rotación. Además, el mismo backoffice contiene herramientas de RRHH y compras. | Crear y retirar esas cuentas debe ser sencillo, y los permisos deben limitarlas a formación (5.2). La interfaz móvil de formación se diseña desde el principio para ese uso. |
| **Abuso del alta pública.** | Es la única escritura sin autenticación, así que cualquiera puede llamarla: registros falsos en masa o comprobación de qué correos son clientes. | Las protecciones de 3.6 forman parte del alcance de la ruta, no son una mejora posterior. |
| **Brasa Points depende de las ventas.** | Si `sales` llama directamente a `loyalty` al registrar cada venta, aparece una dependencia entre dominios operativos que no está en 2.5, y un fallo en fidelización podría bloquear el registro de ventas. | La acumulación de puntos la procesa un job a partir de las ventas nuevas, sin que `sales` conozca a `loyalty`. |
| **Pedidos en línea fuera del mapa.** `CONTEXT.md` menciona una app de fidelización **y de pedidos**. | La propuesta no incluye un dominio de pedidos digitales. Si entra en el alcance, generará ventas que hoy solo llegan desde los POS. | Tratarlo como un dominio nuevo (`orders/`) cuando se priorice, sin mezclarlo con `sales`. |
| **Un monorepo sin herramientas comunes.** | Sin comprobaciones separadas por proyecto, cada cambio obliga a probarlo todo o, peor, a no probar nada. | Comprobaciones automáticas por carpeta (5.1). |

### 6.3 Términos que pueden causar confusión

Varias palabras significan cosas distintas según quién las use. Conviene fijarlas desde el principio para no acabar con endpoints duplicados:

| Término | Significados posibles | Dónde va cada uno |
|---|---|---|
| **Onboarding** | Alta administrativa (contrato, documentación, legislación del país) frente a itinerario de formación (horas por estación, tareas progresivas). | `people/` y `training/` respectivamente. |
| **Usuario / empleado** | Una cuenta para acceder a la plataforma frente a una persona contratada por Brasaland. No todo empleado tendrá cuenta, y puede haber cuentas que no sean de empleados. | `auth/` y `people/`. |
| **Producto / receta** | Lo que se vende, con su precio por país, frente a cómo se prepara, con ingredientes, pasos y versiones. | `menu/` y `recipes/`. |
| **Ventas / telemetría** | Transacciones con dinero, normalizadas desde los POS, frente a eventos operativos en tiempo real (local abierto, terminal conectado…). | `sales/` y `telemetry/`. |
| **Records / candidatos** | El nombre del recurso en la API que consume hoy el tracker frente al vocabulario del dominio. | `/candidates` (3.5). |
| **Sistemas separados / repositorios separados** | Frontend y backend independientes frente a código en repositorios distintos. | Sistemas separados en un mismo repositorio (5.1). |

### 6.4 Cómo se mantiene la estructura en el tiempo

- **Revisión de código con una lista corta de comprobaciones,** derivada de 6.1:
  - ¿Hay reglas de negocio en un router o en el intermediario de Next.js?
  - ¿Algún dominio importa modelos o repositorios de otro?
  - ¿Hay librerías de proveedores fuera de `integrations/`?
  - ¿Se regeneró el cliente del frontend?
  - ¿Hay secretos en variables públicas?
- **Comprobación automática de imports entre capas y dominios,** cuando el número de dominios lo justifique. Detecta en la integración continua lo que una revisión puede pasar por alto.
- **La plantilla de dominio (2.4) como punto de partida obligatorio** para cada módulo nuevo.
- **Las reglas, también para los asistentes de IA.** Este repositorio ya define instrucciones para agentes de IA (`AGENTS.md` y `.agents/rules/`). Si las reglas de esta propuesta no se trasladan ahí, el código generado con asistencia de IA puede ignorarlas tanto como un miembro nuevo del equipo.

---

## 7. Decisiones técnicas pendientes

Esta propuesta define la estructura del backend, pero deja abiertas varias decisiones técnicas que no la condicionan. Todas deben cerrarse antes del primer sprint de desarrollo (6.2):

| Decisión | Qué condiciona | Dónde se menciona |
|---|---|---|
| **Motor de base de datos, librería para tablas y esquemas, y herramienta de migraciones.** *Resuelto para el inventario (Hito 5):* PostgreSQL en Supabase con SQLModel, en `core/database.py` (2.7). *Resuelto para `suppliers/` e `incidents/` en el PR 6:* las mismas tablas en Supabase, creadas por migraciones SQL numeradas (`migrations/`) que se aplican a mano en el SQL Editor. *Pendiente:* una herramienta de migraciones. Usuarios y perfiles se quedan en TinyDB por directiva. | `core/database.py`, los `models.py` de cada dominio y `migrations/`. | 2.3, 4.3 |
| **Estrategia de autenticación.** *Resuelto en la API:* el personal inicia sesión con email y contraseña y recibe un JWT; la API es stateless, sin sesiones ni cookies (2.7). *Resuelto en el backoffice (AUTH-02 y PR 7a):* el token vive en una cookie `httpOnly` del intermediario, que lo añade en cada reenvío (5.2); en AUTH-02 vivía en `localStorage`. *Contraseñas (AUTH-03):* restablecimiento por correo (Resend) y cambio con sesión; ambos cierran las sesiones anteriores con `password_changed_at`, sin guardar las sesiones en el servidor. *Permisos (PR 5 y PR 7b):* un rol y un local por cuenta, y cada router exige los roles de su herramienta; el registro necesita la aprobación de un admin. *Pendiente:* los permisos por país; y cómo se identificarán los clientes cuando exista la app de fidelización (3.6). | `auth/`, `core/security.py` y el intermediario del backoffice. | 2.7, 3.3, 5.2, 5.4 |
| **Tecnología para el flujo en tiempo real** | `GET /telemetry/stream` y el dashboard operativo. | 3.3 |
| **Ejecución de tareas programadas y de fondo** | Cómo se lanzan y se reintentan los procesos de `jobs/`. | 2.6 |
| **Criterio para usar funciones asíncronas** | Rendimiento de las rutas y de los adaptadores de POS e IA, cuyas llamadas externas no deben bloquear la API. | 4 |
| **Herramientas de pruebas y de formato de código** | La estructura de `tests/` y las comprobaciones automáticas por proyecto. | 2.3, 5.1 |
| **Infraestructura y hosting** | Los orígenes de CORS por entorno, el despliegue independiente y las comprobaciones automáticas. | 5.3, 5.4, 5.5 |

---

## 8. Fuentes

- FastAPI — Bigger Applications: https://fastapi.tiangolo.com/tutorial/bigger-applications/
- FastAPI — SQL Databases (modelos múltiples): https://fastapi.tiangolo.com/tutorial/sql-databases/
- FastAPI — Settings and Environment Variables: https://fastapi.tiangolo.com/advanced/settings/
- FastAPI — Generating Clients: https://fastapi.tiangolo.com/advanced/generate-clients/
- FastAPI — CORS: https://fastapi.tiangolo.com/tutorial/cors/
- Full Stack FastAPI Template: https://github.com/fastapi/full-stack-fastapi-template
- FastAPI Best Practices (zhanymkanov): https://github.com/zhanymkanov/fastapi-best-practices
- Next.js — Backend for Frontend: https://nextjs.org/docs/app/guides/backend-for-frontend
