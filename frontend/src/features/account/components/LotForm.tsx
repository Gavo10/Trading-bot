import { useLotForm } from "../hooks/useLotForm";

export function LotForm() {
  const { lot, symbol, value, isDirty, isSaving, hint, edit, save } = useLotForm();
  const usage = isDirty ? "Cambios sin guardar" : `Se usará en las operaciones de ${symbol ?? "este símbolo"}`;
  return (
    <form
      className="kpi"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (isDirty && !isSaving) save();
      }}
    >
      <label className="kpi-label" htmlFor="lot">
        {lot ? `Lotaje · ${lot.symbol}` : "Lotaje"}
      </label>
      <div className="lot-row">
        <input
          id="lot"
          className="lot-input"
          type="number"
          inputMode="decimal"
          min={lot?.min}
          max={lot?.max}
          step={lot?.step}
          value={value}
          disabled={!lot || isSaving}
          aria-describedby="lot-hint"
          onChange={(event) => edit(event.target.value)}
        />
        <button className="lot-save" type="submit" disabled={!isDirty || isSaving}>
          Guardar
        </button>
      </div>
      <span id="lot-hint" className={hint?.kind === "error" ? "kpi-sub warn" : "kpi-sub"} role="status">
        {hint?.text ?? usage}
      </span>
    </form>
  );
}
