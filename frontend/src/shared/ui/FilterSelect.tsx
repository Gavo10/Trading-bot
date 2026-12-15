import type { ReactNode } from "react";

interface Props {
  label: string;
  /** La opción que no filtra: «Todas», «Cualquiera». */
  anyLabel: string;
  options: ReadonlyMap<string, string>;
  value: string;
  onChange: (value: string) => void;
}

/** Un filtro con lo que hay en los datos. */
export function FilterSelect({ label, anyLabel, options, value, onChange }: Props) {
  return (
    <SelectField label={label} value={value} onChange={onChange}>
      <option value="">{anyLabel}</option>
      {[...options].map(([key, name]) => (
        <option key={key} value={key}>
          {name}
        </option>
      ))}
    </SelectField>
  );
}

export function SelectField({
  label,
  value,
  onChange,
  children,
}: Pick<Props, "label" | "value" | "onChange"> & { children: ReactNode }) {
  return (
    <label>
      {label}{" "}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {children}
      </select>
    </label>
  );
}
