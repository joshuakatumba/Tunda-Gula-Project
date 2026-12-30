import { useState, useEffect, useRef } from "react";
import { Play, Pause, MapPin, Mic, Loader2, ArrowLeft, ShoppingBag, Share2 } from "../icons";
import { EMOJI } from "../data/categories";
import { ugx, typeLabel } from "../utils/helpers";
import { resolveMediaUrl } from "../utils/media";
import { Badge } from "../components/Badge";
import { Field } from "../components/Field";
import { Button } from "../components/ui/Button";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { useI18n } from "../context/I18nContext";
import { toast } from "sonner";
export default function ListingDetail({ l: initial, other, onBack, onAdd, onOpen, cart = [], cartTotal = 0, onCheckout }) {
  const { t, tp, tu } = useI18n();
  const [l, setL] = useState(initial);
  const [subBusy, setSubBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [qty, setQty] = useState(10);
  const [shot, setShot] = useState(0);
  const audioRef = useRef(null);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    const rawId = String(initial.id).replace("L-", "");
    if (!rawId || isNaN(Number(rawId))) return;
    setLoading(true);
    api.get(ENDPOINTS.listing(rawId)).then((data) => {
      setL({
        id: `L-${data.id}`,
        seller: data.seller_name,
        sellerId: `S-${data.seller}`,
        sellerType: "",
        district: data.district,
        cat: data.category,
        name: data.name,
        qty: data.quantity,
        unit: data.unit,
        price: data.price,
        rating: 0,
        ratings: 0,
        verified: data.seller_verified,
        top: false,
        voice: data.voice_duration || 0,
        voice_file: data.voice_file || null,
        thumbnail: data.thumbnail || null,
        photos: data.photo_count || 0,
        photos_data: data.photos || [],
        ref: Math.round(data.price * 1.06),
        note: data.description || ""
      });
    }).catch(() => {
    }).finally(() => setLoading(false));
  }, [initial.id]);
  const toggleVoice = () => {
    if (!audioRef.current) return;
    if (playing) {
      audioRef.current.pause();
      setPlaying(false);
    } else {
      audioRef.current.play();
      setPlaying(true);
    }
  };
  const hasRealPhotos = l.photos_data && l.photos_data.length > 0;
  const shareListing = async () => {
    const shareText = `${tp(l.name)} — ${ugx(l.price)}/${tu(l.unit)} (${l.district}) on TundaGula`;
    const url = typeof window !== "undefined" ? window.location.href : "";
    if (navigator.share) {
      try {
        await navigator.share({ title: tp(l.name), text: shareText, url });
        return;
      } catch {}
    }
    try {
      await navigator.clipboard.writeText(`${shareText} ${url}`.trim());
      toast(t("toast.link_copied"));
    } catch {}
  };
  const inCartItem = cart?.find((x) => x.id === l.id);
  const inCartQty = inCartItem?.qty || 0;
  const subscribeWeekly = async () => {
    const rawId = Number(String(l.id).replace("L-", ""));
    if (!rawId) return;
    setSubBusy(true);
    try {
      const next = new Date();
      next.setDate(next.getDate() + 7);
      await api.post(ENDPOINTS.subscriptions, {
        listing: rawId,
        quantity: qty,
        frequency: "weekly",
        delivery_mode: "Motorcycle",
        next_run_date: next.toISOString().split("T")[0],
      });
      toast(t("buyer.subscribed"));
    } catch (err) {
      toast(err.message || "Failed");
    } finally {
      setSubBusy(false);
    }
  };
  return <div><div className="desktop-only row" style={{ justifyContent: "space-between", alignItems: "center", marginBottom: "20px" }}><button
    onClick={onBack}
    style={{
      display: "inline-flex",
      alignItems: "center",
      gap: "8px",
      background: "none",
      border: "none",
      color: "var(--color-forest-ink)",
      fontSize: "14px",
      fontWeight: 600,
      cursor: "pointer",
      padding: 0
    }}
  ><ArrowLeft size={16} /> {t("common.back")}
        </button><div className="row" style={{ gap: 8 }}><Button variant="outline" size="sm" onClick={shareListing} aria-label={t("common.share")}><Share2 size={15} /><span>{t("common.share")}</span></Button>{cart && cart.length > 0 && onCheckout && <Button
    variant="primary"
    size="sm"
    onClick={onCheckout}
    style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}
  ><ShoppingBag size={16} /><span>{t("q.request_quotes")} ({cart.length})</span></Button>}</div></div>{loading && <div style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "13px", color: "var(--color-slate)", marginBottom: "12px" }}><Loader2 size={14} className="spin" /> {t("detail.loading")}
        </div>}<div className="listing-layout"><div className="stack" style={{ gap: "20px" }}><div className="card" style={{ padding: 0, overflow: "hidden" }}><div style={{ height: 320, background: "var(--color-fog)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 96, position: "relative" }}><button
    className="listing-mobile-back"
    onClick={onBack}
    aria-label={t("common.back")}
    title={t("common.back")}
  ><ArrowLeft size={18} /></button>{l.thumbnail ? <img src={resolveMediaUrl(l.thumbnail) || void 0} alt={tp(l.name)} loading="lazy" style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : hasRealPhotos ? <img src={resolveMediaUrl(l.photos_data[shot]?.image) || void 0} alt={tp(l.name)} loading="lazy" style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : <span>{EMOJI[l.cat]}</span>}</div>{(hasRealPhotos || l.photos > 0) && <div className="row" style={{ padding: "16px", gap: "10px", background: "var(--color-paper)", borderTop: "1px solid var(--color-fog)" }}>{hasRealPhotos ? l.photos_data.map((p, i) => <button
    key={p.id}
    onClick={() => setShot(i)}
    style={{
      width: 64,
      height: 54,
      overflow: "hidden",
      border: i === shot ? "2px solid var(--color-forest-ink)" : "1px solid var(--color-fog)",
      borderRadius: "8px",
      padding: 0,
      cursor: "pointer"
    }}
  ><img src={resolveMediaUrl(p.image) || void 0} alt={`${i + 1}`} loading="lazy" style={{ width: "100%", height: "100%", objectFit: "cover" }} /></button>) : Array.from({ length: l.photos }).map((_, i) => <button
    key={i}
    onClick={() => setShot(i)}
    style={{
      width: 64,
      height: 54,
      background: "var(--color-fog)",
      border: i === shot ? "2px solid var(--color-forest-ink)" : "1px solid var(--color-fog)",
      borderRadius: "8px",
      fontSize: 24,
      cursor: "pointer"
    }}
  >{EMOJI[l.cat]}</button>)}<span style={{ marginLeft: "auto", fontSize: "12px", fontWeight: 600, color: "var(--color-slate)" }}>{t("detail.photos_count", { count: l.photos })}
                </span></div>}</div><div className="card"><div className="row" style={{ gap: "6px" }}>{l.verified && <Badge tone="b-green">{t("buyer.verified")}</Badge>}{l.top && <Badge tone="b-maize">{t("detail.top_seller")}</Badge>}<Badge>{t(`cat.${l.cat}`)}</Badge></div><h1 style={{ marginTop: "12px", fontSize: "28px", fontWeight: 700, color: "var(--color-obsidian)" }}>{tp(l.name)}</h1>{l.note && <p style={{ fontSize: "16px", color: "var(--color-charcoal)", lineHeight: 1.5, margin: "8px 0 0" }}>{l.note}</p>}{l.voice > 0 && <div style={{ marginTop: "16px", background: "var(--color-linen-mist)", padding: "16px", borderRadius: "var(--radius-cards)" }}>{l.voice_file ? <><audio ref={audioRef} src={l.voice_file} onEnded={() => setPlaying(false)} style={{ display: "none" }} /><div className="row" style={{ gap: "12px" }}><button
    className="btn-sm"
    style={{
      background: "var(--color-paper)",
      borderColor: "var(--color-forest-ink)",
      color: "var(--color-forest-ink)",
      fontWeight: 600
    }}
    onClick={toggleVoice}
  >{playing ? <><Pause size={14} /> {t("detail.pause")}</> : <><Play size={14} /> {t("detail.play_voice")}</>}</button><span style={{ fontSize: "12px", fontWeight: 600, color: "var(--color-forest-ink)" }}>{t("detail.recording_sec", { sec: l.voice })}
                      </span></div></> : <div className="row" style={{ gap: "8px", color: "var(--color-forest-ink)", fontSize: "14px" }}><Mic size={16} /><span>{t("detail.voice_desc_sec", { sec: l.voice })}</span></div>}</div>}<div className="grid g2" style={{ marginTop: "20px" }}><div><div style={{ fontSize: "12px", textTransform: "uppercase", letterSpacing: "0.08em", fontWeight: 600, color: "var(--color-slate)" }}>{t("detail.available")}</div><div style={{ fontSize: "18px", fontWeight: 700, color: "var(--color-obsidian)", marginTop: "4px" }}>{l.qty} {tu(l.unit)}</div></div><div><div style={{ fontSize: "12px", textTransform: "uppercase", letterSpacing: "0.08em", fontWeight: 600, color: "var(--color-slate)" }}>{t("detail.market_ref")}</div><div style={{ fontSize: "18px", fontWeight: 700, color: "var(--color-obsidian)", marginTop: "4px" }}>{ugx(l.ref)} {t("per", { unit: tu(l.unit) })}</div></div></div></div><div className="card"><h2 style={{ fontSize: "18px", fontWeight: 700, margin: "0 0 12px", color: "var(--color-obsidian)" }}>{t("detail.location")}</h2><div style={{ display: "flex", alignItems: "center", gap: "8px", color: "var(--color-forest-ink)", fontSize: "15px", fontWeight: 500 }}><MapPin size={18} /> {t("nav.district_suffix", { district: l.district })}
            </div></div>{other.length > 0 && <div className="card"><h2 style={{ fontSize: "18px", fontWeight: 700, margin: "0 0 16px", color: "var(--color-obsidian)" }}>{t("detail.more_from_seller")}</h2><div className="grid g3">{other.map((o) => <button
    key={o.id}
    className="listing"
    onClick={() => onOpen(o.id)}
    style={{ textAlign: "left", cursor: "pointer", padding: 0 }}
  ><div style={{ background: "var(--color-fog)", height: 70, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 24 }}><span>{EMOJI[o.cat]}</span></div><div style={{ padding: "10px" }}><h4 style={{ margin: 0, fontSize: "14px", fontWeight: 600 }}>{tp(o.name)}</h4><div style={{ fontSize: "13px", fontWeight: 700, color: "var(--color-forest-ink)", marginTop: "4px" }}>{ugx(o.price)} {t("per", { unit: tu(o.unit) })}</div></div></button>)}</div></div>}</div><div className="stack" style={{ position: "sticky", top: 90, gap: "16px" }}><div className="card"><div style={{ fontSize: "28px", fontWeight: 700, color: "var(--color-forest-ink)" }}>{ugx(l.price)}</div><div style={{ fontSize: "13px", color: "var(--color-slate)", marginTop: "2px" }}>{t("detail.per_unit_ref", { unit: tu(l.unit), ref: ugx(l.ref) })}</div><div className="rule" style={{ margin: "16px 0" }} /><Field label={t("buyer.qty_label", { unit: tu(l.unit) })}><div className="row" style={{ gap: 8, flexWrap: "nowrap" }}><button
    type="button"
    className="btn-sm"
    style={{ width: "36px", height: "36px", fontSize: "16px", fontWeight: "bold" }}
    onClick={() => setQty((q) => Math.max(1, q - 1))}
    disabled={qty <= 1}
  >
                  -
                </button><input
    type="number"
    value={qty}
    min="1"
    max={l.qty}
    style={{ textAlign: "center", fontWeight: 700, fontSize: "16px", flex: 1 }}
    onChange={(e) => {
      const val = parseInt(e.target.value, 10);
      if (!isNaN(val)) {
        setQty(Math.max(1, Math.min(l.qty, val)));
      } else {
        setQty(1);
      }
    }}
  /><button
    type="button"
    className="btn-sm"
    style={{ width: "36px", height: "36px", fontSize: "16px", fontWeight: "bold" }}
    onClick={() => setQty((q) => Math.min(l.qty, q + 1))}
    disabled={qty >= l.qty}
  >
                  +
                </button></div></Field><div className="between" style={{ marginTop: "16px", alignItems: "center" }}><span style={{ fontSize: "14px", fontWeight: 600, color: "var(--color-slate)" }}>{t("checkout.total")}</span><strong style={{ fontSize: "20px", color: "var(--color-obsidian)" }}>{ugx(qty * l.price)}</strong></div><div style={{ marginTop: "16px" }}><Button
    variant="primary"
    style={{ width: "100%" }}
    disabled={l.qty === 0}
    onClick={() => onAdd(l, qty)}
  >{l.qty === 0 ? t("buyer.sold_out") : t("buyer.add_basket")}</Button><Button
    variant="outline"
    style={{ width: "100%", marginTop: 8 }}
    disabled={l.qty === 0 || subBusy}
    onClick={subscribeWeekly}
  >{subBusy ? t("buyer.processing") : t("buyer.weekly_supply")}</Button></div></div><div className="card"><h3 style={{ margin: 0, fontSize: "16px", fontWeight: 700, color: "var(--color-obsidian)" }}>{l.seller}</h3><div style={{ fontSize: "13px", color: "var(--color-slate)", marginTop: "4px" }}>{typeLabel(l.sellerType) ? `${typeLabel(l.sellerType)} · ` : ""}{l.district}</div><div className="row" style={{ marginTop: "10px", gap: "6px" }}><span style={{ fontSize: "14px", fontWeight: 700, color: "var(--color-forest-ink)" }}>{l.rating ? `${l.rating} \u2605` : t("detail.new_seller")}</span>{l.ratings > 0 && <span style={{ fontSize: "12px", color: "var(--color-pebble)" }}>{t("detail.reviews_count", { count: l.ratings })}</span>}</div></div></div></div><div className="mobile-buy-bar"><div><div style={{ fontSize: "18px", fontWeight: 700, color: "var(--color-obsidian)" }}>{ugx(qty * l.price)}</div><div style={{ fontSize: "11px", color: "var(--color-slate)" }}>{t("detail.per_unit", { unit: tu(l.unit) })}</div></div><Button variant="primary" onClick={() => onAdd(l, qty)} disabled={l.qty === 0}>{l.qty === 0 ? t("buyer.sold_out") : t("buyer.add_basket")}</Button></div></div>;
}
