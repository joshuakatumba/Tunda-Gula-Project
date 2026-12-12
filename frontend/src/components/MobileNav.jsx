import { useState } from "react";
import { createPortal } from "react-dom";
import { X, Menu } from "lucide-react";
import { useI18n } from "../context/I18nContext";

export const MobileNav = ({
  tabs,
  activeTab,
  onTabChange
}) => {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);

  if (!tabs || tabs.length === 0) return null;

  return (
    <>
      <button
        className="tb-ctl tb-icon desktop-only"
        style={{ display: undefined }}
        onClick={() => setOpen(true)}
        aria-label={t("nav.navigation")}
        title={t("nav.navigation")}
      >
        <Menu size={20} />
      </button>
      {open && createPortal(
        <div className="drawer-overlay" onClick={() => setOpen(false)}>
          <div className="drawer" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <h2 style={{ fontSize: "18px", fontWeight: 600, margin: 0, color: "var(--color-obsidian)" }}>
                {t("nav.navigation")}
              </h2>
              <button
                onClick={() => setOpen(false)}
                aria-label={t("common.close")}
                style={{
                  background: "var(--color-fog)",
                  border: "none",
                  borderRadius: "50%",
                  width: 32,
                  height: 32,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  cursor: "pointer",
                  color: "var(--color-charcoal)"
                }}
              >
                <X size={16} />
              </button>
            </div>
            <div className="drawer-content">
              <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                {tabs.map((tabItem) => {
                  const isCurrent = activeTab === tabItem.id;
                  return (
                    <button
                      key={tabItem.id}
                      type="button"
                      onClick={() => {
                        onTabChange?.(tabItem.id);
                        setOpen(false);
                      }}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: "12px",
                        padding: "12px 14px",
                        borderRadius: "var(--radius-cards)",
                        background: isCurrent ? "var(--color-linen-mist)" : "var(--color-paper)",
                        border: `1px solid ${isCurrent ? "var(--color-forest-ink)" : "var(--color-fog)"}`,
                        color: isCurrent ? "var(--color-forest-ink)" : "var(--color-obsidian)",
                        fontWeight: isCurrent ? 600 : 500,
                        fontSize: "14px",
                        cursor: "pointer",
                        textAlign: "left"
                      }}
                    >
                      <i className={`bx ${tabItem.icon}`} style={{ fontSize: "18px" }} />
                      <span>{tabItem.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>,
        document.body
      )}
    </>
  );
};
