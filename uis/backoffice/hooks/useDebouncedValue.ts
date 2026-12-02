import { useEffect, useState } from "react";

// Devuelve `value` cuando lleva `delayMs` sin cambiar. Lo usa el historial de órdenes para no pedir
// una página a la API en cada pulsación del buscador: el campo responde al momento y la petición
// sale cuando se deja de escribir.
export function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);

  return debounced;
}
