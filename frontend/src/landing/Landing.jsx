import React, { useState, useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, ChevronLeft, ChevronRight, Menu, Phone, Sprout, Wallet, X } from "../icons";
import { EMOJI } from "../data/categories";
import { REF_PRICES } from "../data/refPrices";
import { useRegionalPrices, usePriceRegion } from "../data/regionalPrices";
import { RegionPicker, PriceSource } from "../components/RegionPicker";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { useI18n } from "../context/I18nContext";
import { LanguageMenu } from "../components/LanguageMenu";
import { Thumb } from "../components/Thumb";
import { ugx } from "../utils/helpers";
import "../styles/landing.css";

const list = (data) => (Array.isArray(data) ? data : data?.results || []);

/* Links with a green pill that slides behind the one under the pointer */
function SlideLinks({ links, className }) {
  const box = useRef(null);
  const [pill, setPill] = useState(null);
  const move = (e) => {
    const a = e.currentTarget, r = a.getBoundingClientRect(), b = box.current.getBoundingClientRect();
    setPill({ left: r.left - b.left, width: r.width });
  };
  return (
    <nav ref={box} className={className} onMouseLeave={() => setPill((p) => p && { ...p, gone: true })}>
      <span className="lp-pill" aria-hidden style={pill ? { transform: `translateX(${pill.left}px)`, width: pill.width, opacity: pill.gone ? 0 : 1 } : { opacity: 0 }} />
      {links.map(([to, label]) => (
        <Link key={to} to={to} onMouseEnter={move} onFocus={move}>{label}</Link>
      ))}
    </nav>
  );
}

/* Three photo cards, the middle one in front */
function Ways({ cards }) {
  const [at, setAt] = useState(0);
  const n = cards.length;
  const go = (d) => setAt((i) => (i + d + n) % n);
  const startX = useRef(0);
  return (
    <div className="lp-ways">
      <div className="lp-ways-stage" onTouchStart={(e) => { startX.current = e.touches[0].clientX; }} onTouchEnd={(e) => { const dx = e.changedTouches[0].clientX - startX.current; if (Math.abs(dx) > 40) go(dx < 0 ? 1 : -1); }}>
        {cards.map((c, i) => {
          const pos = ((i - at + n + 1) % n) - 1; // -1 left, 0 front, 1 right
          return (
            <div key={c.title} className="lp-way" data-pos={pos} onClick={() => pos !== 0 && setAt(i)} aria-hidden={pos !== 0}>
              <img src={c.img} alt="" loading="lazy" />
              <div className="lp-way-text">
                <h3>{c.title}</h3>
                <p>{c.text}</p>
                <button className="lp-chip" tabIndex={pos === 0 ? 0 : -1} onClick={(e) => { e.stopPropagation(); c.go(); }}>
                  {c.btn}
                </button>
              </div>
            </div>
          );
        })}
      </div>
      <div className="lp-ways-ctl">
        <button className="lp-round" onClick={() => go(-1)} aria-label="Previous"><ChevronLeft size={18} /></button>
        <span className="lp-dots">{cards.map((c, i) => <i key={c.title} className={i === at ? "on" : ""} />)}</span>
        <button className="lp-round" onClick={() => go(1)} aria-label="Next"><ChevronRight size={18} /></button>
      </div>
    </div>
  );
}

export default function Landing({ onJoin, onLogin, signedIn }) {
  const { t, tp, tu } = useI18n();
  const [prices, setPrices] = useState(null);
  const [fresh, setFresh] = useState(null);

  useEffect(() => {
    // Load the next pages quietly, so clicking a link does not flash a blank screen
    const warm = () => { import("../public/Market"); import("../public/Pages"); import("../public/Home"); import("../workspace/Shell"); };
    const id = window.requestIdleCallback ? window.requestIdleCallback(warm, { timeout: 2500 }) : setTimeout(warm, 1200);
    return () => (window.cancelIdleCallback ? window.cancelIdleCallback(id) : clearTimeout(id));
  }, []);

  useEffect(() => {
    api.get(ENDPOINTS.prices).then((d) => {
      const items = list(d);
      setPrices(items.length ? items.map((p) => ({ name: p.name, unit: p.unit, price: p.price })) : REF_PRICES);
    }).catch(() => setPrices(REF_PRICES));
    api.get(ENDPOINTS.listings).then((d) => setFresh(list(d).slice(0, 4))).catch(() => setFresh([]));
  }, []);

  const regional = useRegionalPrices();
  const [priceRegion] = usePriceRegion();
  const inRegion = (regional || []).filter((r) => r.prices[priceRegion])
    .map((r) => ({ name: r.crop, unit: r.unit, price: r.prices[priceRegion].price, src: r.prices[priceRegion] }));
  const shownPrices = inRegion.length ? inRegion : prices;

  const [menu, setMenu] = useState(false);
  const navRef = useRef(null);
  useEffect(() => {
    if (!menu) return undefined;
    const out = (e) => (!navRef.current?.contains(e.target) || e.target.closest?.(".lang-menu")) && setMenu(false);
    const key = (e) => e.key === "Escape" && setMenu(false);
    document.addEventListener("pointerdown", out);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", out); document.removeEventListener("keydown", key); };
  }, [menu]);

  const links = [["/market", t("site.marketplace")], ["/platform", t("lp.nav.orgs")], ["/pricing", t("site.pricing")]];
  const steps = [[Phone, t("lp.step1")], [Sprout, t("lp.step2")], [Wallet, t("lp.step3")]];
  const ways = [
    { img: "/images/harvest.jpg", title: t("lp.way1"), text: t("lp.way1.text"), btn: t("lp.hero.sell"), go: () => onJoin("seller") },
    { img: "/images/farmers.jpg", title: t("lp.way2"), text: t("lp.way2.text"), btn: t("lp.way2.btn"), go: () => onJoin("seller") },
    { img: "/images/market.jpg", title: t("lp.way3"), text: t("lp.way3.text"), btn: t("lp.hero.buy"), go: () => onJoin("buyer") },
  ];

  return (
    <div className="lp">
      <section className="lp-hero">
        <picture>
          <source media="(min-width: 900px)" srcSet="/images/hero-wide.jpg" />
          <img src="/images/hero.jpg" alt="" className="lp-hero-img" fetchpriority="high" />
        </picture>
        <div className="lp-hero-shade" />

        <header className="lp-nav" ref={navRef}>
          <Link to="/" className="lp-brand">Tunda<span>Gula</span></Link>
          <SlideLinks links={links} className="lp-links" />
          <div className="lp-nav-end">
            <LanguageMenu />
            {signedIn ? <Link to="/app" className="lp-join lp-join-link">{t("site.workspace")}</Link> : <>
              <button className="lp-login" onClick={onLogin}>{t("nav.login")}</button>
              <button className="lp-join" onClick={() => onJoin()}>{t("nav.join")}</button>
            </>}
            <button type="button" className="lp-burger" onClick={() => setMenu((m) => !m)} aria-expanded={menu} aria-controls="lp-drop"
              aria-label={t(menu ? "ws.close" : "ws.open_menu")}>{menu ? <X size={18} /> : <Menu size={18} />}</button>
          </div>
          {menu && (
            <nav id="lp-drop" className="lp-drop" aria-label={t("site.nav")}>
              {links.map(([to, label]) => <Link key={to} to={to} onClick={() => setMenu(false)}>{label}</Link>)}
              {!signedIn && <button type="button" className="lp-drop-login" onClick={() => { setMenu(false); onJoin(); }}>{t("nav.join")}</button>}
            </nav>
          )}
        </header>

        <div className="lp-hero-text">
          <h1>{t("lp.hero.title")}</h1>
          <p>{t("lp.hero.text")}</p>
          <button className="lp-cta" onClick={() => onJoin("seller")}>
            <span>{t("lp.hero.sell")}</span>
            <span className="lp-cta-go"><ArrowRight size={20} /></span>
          </button>
          <button className="lp-cta-alt" onClick={() => onJoin("buyer")}>{t("lp.hero.buy")}</button>
        </div>
      </section>

      <section className="lp-sec lp-center">
        <h2>{t("lp.ways")}</h2>
        <Ways cards={ways} />
      </section>

      <section className="lp-sec">
        <div className="lp-bento">
          <img className="lp-bento-photo" src="/images/produce.jpg" alt={t("lp.prices.alt")} loading="lazy" />
          <div className="lp-tile lp-tile-lime"><b>{t("lp.stat1")}</b><span>{t("lp.stat1.text")}</span></div>
          <div className="lp-tile lp-tile-sun"><b>3</b><span>{t("lp.stat2.text")}</span></div>
          <div className="lp-tile lp-tile-sky lp-tile-wide">
            <div className="lp-tile-head"><h3>{t("lp.prices")}</h3><RegionPicker /><Link to="/prices">{t("lp.prices.all")}</Link></div>
            <ul className="lp-prices">
              {shownPrices
                ? shownPrices.slice(0, 4).map((p) => (
                    <li key={`${p.name}-${p.unit}`}><span>{tp(p.name)} <small> {t("per", { unit: tu(p.unit) })}</small>{p.src && <PriceSource p={p.src} style={{ display: "block" }} />}</span><strong>{ugx(p.price)}</strong></li>
                  ))
                : [0, 1, 2, 3].map((i) => <li key={i}><span className="sk" style={{ width: "40%" }} /><span className="sk" style={{ width: 90 }} /></li>)}
            </ul>
          </div>
        </div>
      </section>

      <section className="lp-sec lp-center" id="how">
        <h2>{t("lp.how")}</h2>
        <ol className="lp-steps">
          {steps.map(([Icon, label], i) => (
            <li key={i}>
              <span className="lp-step-ic"><Icon size={22} /></span>
              <strong>{label}</strong>
            </li>
          ))}
        </ol>
      </section>

      {(fresh === null || fresh.length > 0) && (
        <section className="lp-sec">
          <div className="lp-row-head">
            <h2>{t("lp.fresh")}</h2>
            <Link to="/market" className="lp-chip lp-chip-dark">{t("lp.see_all")}</Link>
          </div>
          <div className="lp-fresh">
            {fresh === null
              ? [0, 1, 2, 3].map((i) => (
                  <div key={i} className="lp-item" aria-hidden>
                    <span className="sk sk-img" />
                    <span className="sk" style={{ width: "70%", height: 16 }} />
                    <span className="sk" style={{ width: "45%" }} />
                  </div>
                ))
              : fresh.map((l) => (
                  <button key={l.id} className="lp-item" onClick={() => onJoin("buyer")}>
                    <Thumb src={l.thumbnail} alt={tp(l.name)} fallback={EMOJI[l.category]} size="100%" className="lp-item-img" />
                    <strong>{tp(l.name)}</strong>
                    <span>{l.district}</span>
                    <b>{ugx(l.price)} <small> {t("per", { unit: tu(l.unit) })}</small></b>
                  </button>
                ))}
          </div>
        </section>
      )}

      <section className="lp-band">
        <img src="/images/band.jpg" alt="" loading="lazy" />
        <div className="lp-band-text">
          <h2>{t("lp.band")}</h2>
          <p>{t("lp.band.text")}</p>
          <button className="lp-chip" onClick={() => onJoin("seller")}>{t("lp.hero.sell")}</button>
        </div>
      </section>

      <footer className="lp-foot">
        <div className="lp-foot-in">
          <div className="lp-foot-grid">
            <span className="lp-brand lp-brand-light">Tunda<span>Gula</span></span>
            <div>
              <h4>{t("lp.foot.explore")}</h4>
              {links.map(([to, label]) => <Link key={to} to={to}>{label}</Link>)}
            </div>
            <div>
              <h4>{t("lp.foot.account")}</h4>
              <button onClick={() => onJoin()}>{t("nav.join")}</button>
              <button onClick={onLogin}>{t("nav.login")}</button>
            </div>
          </div>
          <small>{t("lp.credits")}: Emmanuel Ssekaggo, Owobusingye · CC BY-SA 4.0 · Wikimedia Commons</small>
        </div>
        <div className="lp-foot-word" aria-hidden>TundaGula</div>
      </footer>
    </div>
  );
}
