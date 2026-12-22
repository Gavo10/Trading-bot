import { amount } from "@/shared/lib/format";
import { useLive } from "@/shared/live/LiveProvider";
import { LotForm } from "./LotForm";
import "./account.css";

export function AccountCard() {
  const account = useLive((state) => state.account);
  return (
    <section className="card account-card" aria-label="Cuenta y lotaje">
      <div className="kpi">
        <span className="kpi-label">Capital</span>
        <span className="kpi-value">{account ? `${amount(account.equity)} ${account.currency}` : "—"}</span>
        <span className="kpi-sub">{account ? `Balance ${amount(account.balance)} ${account.currency}` : " "}</span>
      </div>
      <LotForm />
    </section>
  );
}
