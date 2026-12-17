import { useEffect, useRef, useState } from "react";
import { Check, Globe, Mic } from "lucide-react";
import { useI18n } from "../context/I18nContext";

/** The language button in every top bar, on every screen size. A microphone marks languages Vici can hear. */
export const LanguageMenu = () => {
  const { t, lang, setLang, languages } = useI18n();
  const [open, setOpen] = useState(false);
  const wrap = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const outside = (e) => !wrap.current?.contains(e.target) && setOpen(false);
    const key = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", outside); document.removeEventListener("keydown", key); };
  }, [open]);

  return (
    <div ref={wrap} className="lang-menu" translate="no">
      <button type="button" className="tb-ctl tb-lang" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}
        aria-label={t("nav.language")} title={t("nav.language")}>
        <Globe size={16} /><span>{lang.toUpperCase()}</span>
      </button>
      {open && (
        <div className="fold-menu" role="menu">
          {languages.map((l) => (
            <button key={l.code} type="button" role="menuitemradio" aria-checked={l.code === lang}
              className={`fold-menu-item ${l.code === lang ? "active" : ""}`} onClick={() => { setLang(l.code); setOpen(false); }}>
              <span>{l.native}</span>
              {l.hears && <Mic size={14} className="lang-mic" />}
              {l.code === lang && <Check size={16} className="lang-on" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
