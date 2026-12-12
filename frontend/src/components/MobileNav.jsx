import { useState, useRef, useEffect } from "react";
import { Menu, X } from "lucide-react";
import { useI18n } from "../context/I18nContext";

export const MobileNav = ({
  tabs,
  activeTab,
  onTabChange
}) => {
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
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        closeMenu();
      }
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

  if (!tabs || tabs.length === 0) return null;

  return (
    <div ref={wrapRef} className="desktop-only" style={{ position: "relative" }}>
      <button
        className="tb-ctl tb-icon"
        onClick={() => (open ? closeMenu() : setOpen(true))}
        aria-label={t("nav.navigation")}
        aria-expanded={open}
        title={t("nav.navigation")}
      >
        {open ? <X size={19} /> : <Menu size={20} />}
      </button>

      {open && (
        <div className={`fold-menu ${closing ? "closing" : ""}`}>
          {tabs.map((tabItem) => {
            const isCurrent = activeTab === tabItem.id;
            return (
              <button
                key={tabItem.id}
                type="button"
                className={`fold-menu-item ${isCurrent ? "active" : ""}`}
                onClick={() => {
                  onTabChange?.(tabItem.id);
                  closeMenu();
                }}
              >
                <i className={`bx ${tabItem.icon}`} style={{ fontSize: "17px" }} />
                <span>{tabItem.label}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};
