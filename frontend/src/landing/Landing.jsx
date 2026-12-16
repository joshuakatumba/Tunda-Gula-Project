import React, { useState, useEffect } from "react";
import { Sprout, ShoppingBasket } from "lucide-react";
import { CATEGORIES, EMOJI, TINT } from "../data/categories";
import { REF_PRICES } from "../data/refPrices";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { useI18n } from "../context/I18nContext";
import { Thumb } from "../components/Thumb";
import { ugx } from "../utils/helpers";

export default function Landing({ onJoin, onLogin }) {
  const { t, tp, tu } = useI18n();
  const [prices, setPrices] = useState(REF_PRICES);
  const [previewListings, setPreviewListings] = useState([]);
  const [stats, setStats] = useState(null);

  useEffect(() => {
    api.get(ENDPOINTS.prices).then((data) => {
      const items = Array.isArray(data) ? data : data?.results || [];
      if (items.length > 0) {
        setPrices(items.map((p) => ({ name: p.name, unit: p.unit, price: p.price, move: p.week_change ?? 0 })));
      }
    }).catch(() => {});
    api.get("/public/stats/").then(setStats).catch(() => {});
    api.get(ENDPOINTS.listings).then((data) => {
      const items = Array.isArray(data) ? data : data?.results || [];
      setPreviewListings(items.slice(0, 4));
    }).catch(() => {});
  }, []);
  return (
    <>
      <section className="hero">
        <div className="hero-in">
          <div>
            <h1>{t("landing.hero.title")}</h1>
            <p>{t("landing.hero.subtitle")}</p>
            <div className="hero-cta" style={{ alignItems: "center" }}>
              <button className="btn-maize" onClick={() => onJoin("seller")}>{t("landing.hero.sell")}</button>
              <button className="btn-alt" onClick={() => onJoin("buyer")}>{t("landing.hero.buy")}</button>
            </div>
            <div className="hero-stats">
              {stats?.farmers > 0 && <div><span>{stats.farmers.toLocaleString()}</span><small>{t("landing.stats.farmers")}</small></div>}
              {stats?.districts > 0 && <div><span>{stats.districts.toLocaleString()}</span><small>{t("landing.stats.districts")}</small></div>}
              <div><span>5 to 8%</span><small>{t("landing.stats.fee")}</small></div>
            </div>
          </div>

          <div className="board">
            <div className="board-h"><span>{t("landing.board.title")}</span><span>UGX</span></div>
            {prices.slice(0, 5).map(p => (
              <div className="board-row" key={p.name}>
                <div className="n">{tp(p.name)}<small>/{tu(p.unit)}</small></div>
                <div className="p">
                  {p.price.toLocaleString()}{" "}
                  <span className={p.move > 0 ? "up" : p.move < 0 ? "down" : ""} style={{ fontSize: 12 }}>
                    {p.move > 0 ? "▲" : p.move < 0 ? "▼" : "–"}{p.move !== 0 && `${Math.abs(p.move)}%`}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="band" id="how">
        <div className="shell" style={{ paddingTop: 40, paddingBottom: 40 }}>
          <div className="sec-head"><h2 style={{ fontSize: 22 }}>{t("landing.how.title")}</h2></div>
          <div className="steps" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))" }}>
            {[
              [t("landing.step1.t"), t("landing.step1.d")],
              [t("landing.step2.t"), t("landing.step2.d")],
              [t("landing.step3.t"), t("landing.step3.d")],
            ].map(([h, d]) => (
              <div className="step" key={h}>
                <h3>{h}</h3>
                <p>{d}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="sec" id="who">
        <div className="shell" style={{ paddingTop: 40, paddingBottom: 40 }}>
          {previewListings.length > 0 && (
            <div style={{ marginBottom: 40 }}>
              <div className="between" style={{ alignItems: "center", marginBottom: 16 }}>
                <h2 style={{ fontSize: 20, margin: 0 }}>{t("landing.live_produce")}</h2>
                <button className="btn-sm" onClick={() => onJoin("buyer")}>{t("landing.hero.buy")}</button>
              </div>
              <div style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))" }}>
                {previewListings.map((l) => (
                  <button key={l.id} className="listing" onClick={() => onJoin("buyer")} style={{ textAlign: "left", padding: 0, cursor: "pointer" }}>
                    <div style={{ width: "100%", aspectRatio: "1/1" }}>
                      <Thumb src={l.thumbnail} alt={tp(l.name)} fallback={EMOJI[l.category]} size="100%" className="listing-thumb" />
                    </div>
                    <div style={{ padding: 12, display: "flex", flexDirection: "column", gap: 4 }}>
                      <strong style={{ fontSize: 14, color: "var(--color-obsidian)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{tp(l.name)}</strong>
                      <span style={{ fontSize: 12, color: "var(--color-slate)" }}>{l.district}{l.seller_verified ? " · ✓" : ""}</span>
                      <span style={{ fontSize: 14, fontWeight: 600, color: "var(--color-forest-ink)", marginTop: 2 }}>{ugx(l.price)} <small style={{ fontWeight: 400, color: "var(--color-pebble)" }}>/{tu(l.unit)}</small></span>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="grid g2">
            <div className="door">
              <span className="ic"><Sprout size="1em" /></span>
              <h3>{t("landing.sellers.t")}</h3>
              <p className="hint" style={{ margin: "8px 0 16px" }}>{t("landing.sellers.d")}</p>
              <button className="btn" onClick={() => onJoin("seller")}>{t("landing.sellers.btn")}</button>
            </div>
            <div className="door">
              <span className="ic"><ShoppingBasket size="1em" /></span>
              <h3>{t("landing.buyers.t")}</h3>
              <p className="hint" style={{ margin: "6px 0 14px" }}>{t("landing.buyers.d")}</p>
              <button className="btn" onClick={() => onJoin("buyer")}>{t("landing.buyers.btn")}</button>
            </div>
          </div>
        </div>
      </section>

      <section className="band" id="prices">
        <div className="shell" style={{ paddingTop: 40, paddingBottom: 40 }}>
          <div className="grid g5">
            {CATEGORIES.map(c => (
              <div className="card" key={c} style={{ background: TINT[c], borderColor: "var(--border-subtle)", textAlign: "center", padding: "20px 12px" }}>
                <div style={{ fontSize: 26 }}>{EMOJI[c]}</div>
                <h3 style={{ marginTop: 8, fontSize: 15 }}>{t(`cat.${c}`)}</h3>
              </div>
            ))}
          </div>
          <div style={{ textAlign: "center", marginTop: 24 }}>
            <button className="btn-text" onClick={onLogin} style={{ fontSize: 13, color: "var(--color-slate)" }}>
              {t("landing.staff_login")}
            </button>
          </div>
        </div>
      </section>

      <footer className="foot">
        <div className="shell" style={{ paddingTop: 20, paddingBottom: 20, textAlign: "center", fontSize: 13 }}>
          {t("landing.footer")}
        </div>
      </footer>
    </>
  );
}
