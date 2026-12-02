-- Mínimos de stock por local (brecha B3 del plan de telemetría; PR 5, decisión D3).
--
-- El mínimo de un ingrediente en un local es el de su unidad (40 kg, 25 litros, 100 unidades, definidos
-- en la API: app/domains/inventory/thresholds.py), salvo que el gerente del local o un administrador lo
-- cambie. Esta tabla guarda solo esos cambios: una fila por ingrediente y local. Sin fila, vale el de la
-- unidad, así que la tabla nace vacía y un ingrediente nuevo tiene mínimo desde el primer día.
--
-- Solo la crea esta migración: el modelo de la API tiene un registro propio, fuera del `create_all` de
-- `init_db`, para que la tabla nunca exista sin RLS. Sin ella, la lista de ingredientes y las salidas
-- responden 503 (`stock_thresholds_unavailable`) y el log pide ejecutar este script: hay que aplicarlo
-- antes de desplegar la API del PR 5.
--
-- Cómo: Supabase → SQL Editor → pegar y ejecutar. Es idempotente y no toca ninguna otra tabla. La
-- comprobación del final debe dar una fila con rls_enabled = true y ningún permiso para anon ni
-- authenticated.
--
-- La regla "un local solo trabaja con los ingredientes de su país" la comprueba la API, como en las
-- órdenes (422 `location_country_mismatch`).

CREATE TABLE IF NOT EXISTS stock_thresholds (
    ingredient_id integer NOT NULL REFERENCES ingredients (id),
    location_id integer NOT NULL REFERENCES locations (id),
    min_quantity double precision NOT NULL CHECK (min_quantity > 0),
    updated_at timestamp with time zone NOT NULL DEFAULT now(),
    updated_by varchar(36) NOT NULL,
    PRIMARY KEY (ingredient_id, location_id)
);

COMMENT ON TABLE stock_thresholds IS 'Mínimos de stock configurados por ingrediente y local; sin fila, rige el de la unidad.';
COMMENT ON COLUMN stock_thresholds.min_quantity IS 'Mínimo en la unidad del ingrediente (kg, litro o unidad); siempre mayor que 0.';
COMMENT ON COLUMN stock_thresholds.updated_at IS 'Último cambio del mínimo, en UTC.';
COMMENT ON COLUMN stock_thresholds.updated_by IS 'UUID (TinyDB) del usuario que lo cambió por última vez.';

-- Cerrada a la API REST de Supabase, como las demás tablas de la API (migraciones 002, 003 y 004).
ALTER TABLE stock_thresholds ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON stock_thresholds FROM anon, authenticated;

-- Comprobación: una fila con rls_enabled = true, y la segunda consulta sin filas.
SELECT relname AS table_name, relrowsecurity AS rls_enabled
FROM pg_class
WHERE relname = 'stock_thresholds' AND relkind = 'r';

SELECT grantee, privilege_type
FROM information_schema.role_table_grants
WHERE table_name = 'stock_thresholds' AND grantee IN ('anon', 'authenticated');
