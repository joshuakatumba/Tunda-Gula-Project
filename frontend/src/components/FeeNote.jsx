import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { ugx } from "../utils/helpers";

/** Under a quote form: what the seller is paid after the platform fee (rule Q10). The server does the sum. */
export function FeeNote({ total }) {
  const { t } = useI18n();
  const [res, setRes] = useState(null);
  const amount = Math.max(0, Math.floor(Number(total) || 0));
  useEffect(() => {
    if (!amount) { setRes(null); return undefined; }
    const id = setTimeout(() => {
      api.get(`/trade/fee-preview/?total=${amount}`).then(setRes).catch(() => setRes(null));
    }, 300);
    return () => clearTimeout(id);
  }, [amount]);
  if (!amount || !res) return null;
  return (
    <div className="fee-note" role="status">
      <span>{t("q.you_receive")}</span>
      <b className="ws-num">{ugx(res.seller_receives)}</b>
      <small>{t("q.after_fee", { rate: Number(res.rate), fee: ugx(res.fee), total: ugx(res.total) })}</small>
    </div>
  );
}
