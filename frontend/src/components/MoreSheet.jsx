import { Bx, TabIcon } from "./Bx";
import React, { useEffect } from "react";
import { useI18n } from "../context/I18nContext";

export const MoreSheet = ({ tabs, sections, activeId, onChange, onClose }) => {
  const { t } = useI18n();
  useEffect(() => {
    const prevBody = document.body.style.overflow;
    const prevHtml = document.documentElement.style.overflow;
    document.body.style.overflow = "hidden";
    document.documentElement.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevBody;
      document.documentElement.style.overflow = prevHtml;
    };
  }, []);
  return (
    <div className="veil" onClick={onClose} style={{ zIndex: 120, alignItems: "flex-end" }}>
      <div
        className="modal"
        onClick={(e) => e.stopPropagation()}
        style={{
          width: "100%",
          maxWidth: 480,
          margin: 0,
          borderBottomLeftRadius: 0,
          borderBottomRightRadius: 0,
        }}
      >
        <div className="modal-h">
          <h2 style={{ fontSize: 18, margin: 0 }}>{t("nav.more")}</h2>
          <button
            onClick={onClose}
            aria-label={t("common.close")}
            style={{
              background: "var(--color-fog)",
              border: "none",
              width: 32,
              height: 32,
              borderRadius: "50%",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              cursor: "pointer",
            }}
          >
            <Bx name="bx-x" size={20} />
          </button>
        </div>
        <div className="modal-b" style={{ padding: "8px 20px calc(24px + env(safe-area-inset-bottom, 0px))" }}>
          {(sections || [{ id: "all", tabs }]).map((sec) => (
            <div key={sec.id} className="more-sec" data-tone={sec.tone}>
              {sec.label && <h3 className="more-sec-h">{sec.label}</h3>}
              <div className="sidebar-nav">
                {sec.tabs.map((tab) => {
                  const isActive = activeId === tab.id;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      className={`sidebar-nav-item ${isActive ? "active" : ""}`}
                      onClick={() => {
                        onChange(tab.id);
                        onClose();
                      }}
                    >
                      <TabIcon icon={tab.icon} />
                      <span>{tab.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
