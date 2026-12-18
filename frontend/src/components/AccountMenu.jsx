import { useEffect, useRef, useState } from "react";
import { User, X, LogOut } from "lucide-react";
import { useI18n } from "../context/I18nContext";

/**
 * The account button in every top bar. Opens the same fold menu as the
 * navigation menu: account links first, then "Log out" set apart at the end.
 * items: [{ id, label, icon: LucideIcon, onSelect, active? }]
 */
export const AccountMenu = ({ items = [], onLogout, userName }) => {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [closing, setClosing] = useState(false);
  const wrapRef = useRef(null);

  const closeMenu = () => {
    if (!open) return;
    setClosing(true);
    setTimeout(() => {
      setOpen(false);
      setClosing(false);
    }, 150);
  };

  useEffect(() => {
    if (!open) return;
    const onOutside = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) closeMenu();
    };
    const onKey = (e) => {
      if (e.key === "Escape") closeMenu();
    };
    document.addEventListener("mousedown", onOutside);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onOutside);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const choose = (fn) => () => {
    closeMenu();
    fn?.();
  };

  return (
    <div ref={wrapRef} style={{ position: "relative" }}>
      <button
        type="button"
        className="tb-ctl tb-icon"
        onClick={() => (open ? closeMenu() : setOpen(true))}
        aria-label={t("site.my_account")}
        aria-haspopup="menu"
        aria-expanded={open}
        title={t("site.my_account")}
      >
        {open ? <X size={19} /> : <User size={19} />}
      </button>

      {open && (
        <div className={`fold-menu ${closing ? "closing" : ""}`} role="menu">
          {userName && <div className="fold-menu-head" translate="no">{userName}</div>}
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              role="menuitem"
              className={`fold-menu-item ${item.active ? "active" : ""}`}
              onClick={choose(item.onSelect)}
            >
              {item.icon && <item.icon size={17} />}
              <span>{item.label}</span>
            </button>
          ))}
          {items.length > 0 && <div className="fold-menu-sep" role="separator" />}
          <button type="button" role="menuitem" className="fold-menu-item danger" onClick={choose(onLogout)}>
            <LogOut size={17} />
            <span>{t("nav.logout")}</span>
          </button>
        </div>
      )}
    </div>
  );
};
