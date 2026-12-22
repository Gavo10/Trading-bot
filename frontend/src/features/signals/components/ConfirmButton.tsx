import { useConfirm } from "../hooks/useConfirm";

interface Props {
  label: string;
  confirmLabel: string;
  busyLabel: string;
  title: string;
  isBusy: boolean;
  isDisabled: boolean;
  isPrimary?: boolean;
  onConfirm: () => void;
}

/** Envía una orden con un segundo clic. */
export function ConfirmButton(props: Props) {
  const { isArmed, buttonProps } = useConfirm(props.isDisabled, props.onConfirm);
  const className = [props.isPrimary && "primary", isArmed && "armed"].filter(Boolean).join(" ");
  return (
    <button type="button" className={className} title={props.title} {...buttonProps}>
      {props.isBusy ? props.busyLabel : isArmed ? props.confirmLabel : props.label}
    </button>
  );
}
