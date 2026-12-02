import Button from "@/components/Button";

interface ShowMoreButtonProps {
  visible: number;
  total: number;
  nextCount: number;
  onShowMore: () => void;
  // Mientras llega la página siguiente de la API (gestor de incidencias).
  loading?: boolean;
}

// Pie de las listas que piden la página siguiente a la API (historial de órdenes y gestor de
// incidencias): cuántas filas se ven y el botón para añadir las siguientes. El recuento se anuncia a los lectores de
// pantalla al cambiar, y el foco se queda en el botón, así que se puede seguir pulsando sin volver a
// buscarlo. Durante la carga no se deshabilita (perdería el foco): se marca `aria-disabled` y se
// ignoran los clics.
export default function ShowMoreButton({ visible, total, nextCount, onShowMore, loading = false }: ShowMoreButtonProps) {
  return (
    <div className="flex flex-col items-center gap-2 sm:flex-row sm:justify-between">
      <p className="text-sm text-gray-700" aria-live="polite">
        Mostrando {visible} de {total}.
      </p>
      {nextCount > 0 && (
        <Button
          variant="secondary"
          size="md"
          onClick={loading ? undefined : onShowMore}
          aria-disabled={loading || undefined}
          aria-busy={loading || undefined}
          className={loading ? "cursor-wait opacity-70" : ""}
        >
          {loading ? "Cargando..." : `Mostrar ${nextCount} más`}
        </Button>
      )}
    </div>
  );
}
