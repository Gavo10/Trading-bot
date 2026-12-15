export function RefreshButton({ label, isLoading, onClick }: { label: string; isLoading: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      className={isLoading ? "icon-button spinning" : "icon-button"}
      title="Actualizar ahora"
      aria-label={label}
      disabled={isLoading}
      onClick={onClick}
    >
      ↻
    </button>
  );
}
