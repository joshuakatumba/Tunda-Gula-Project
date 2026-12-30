import React from "react";
import { X } from "../icons";
import { useI18n } from "../context/I18nContext";
import { useSheet } from "../hooks/useSheet";
export const Modal = ({
  title,
  onClose,
  children,
  wide,
  footer
}) => {
  const { t } = useI18n();
  const sheetRef = React.useRef(null);
  // Back closes it, a swipe down closes it on phones, Esc closes it, the page behind holds still.
  useSheet(sheetRef, onClose);
  return <div className="veil" onClick={onClose}><div
    ref={sheetRef}
    className="modal"
    style={{
      maxWidth: wide ? 620 : 460,
      maxHeight: "94dvh",
      borderRadius: "var(--radius-largecards)",
      background: "var(--color-paper)",
      boxShadow: "var(--shadow-xl)",
      overflow: "hidden",
      display: "flex",
      flexDirection: "column"
    }}
    onClick={(e) => e.stopPropagation()}
  ><div className="sheet-handle" /><div
    style={{
      background: "var(--color-paper)",
      color: "var(--color-obsidian)",
      padding: "20px 24px 8px",
      display: "flex",
      justifyContent: "space-between",
      alignItems: "center"
    }}
  ><h2 style={{
    margin: 0,
    fontFamily: "var(--font-display)",
    fontSize: "18px",
    fontWeight: 600,
    letterSpacing: "-0.02em",
    textWrap: "balance",
    color: "var(--color-obsidian)"
  }}>{title}</h2><button
    onClick={onClose}
    aria-label={t("common.close")}
    style={{
      display: "inline-flex",
      alignItems: "center",
      justifyContent: "center",
      width: "44px",
      height: "44px",
      borderRadius: "var(--radius-buttons)",
      color: "var(--color-slate)",
      background: "var(--color-fog)",
      cursor: "pointer",
      border: "none",
      padding: 0
    }}
  ><X size={18} /></button></div><div
    className="modal-b"
    style={{
      padding: "16px 20px",
      display: "flex",
      flexDirection: "column",
      gap: "12px",
      maxHeight: "calc(94dvh - 60px)",
      overflowY: "auto",
      scrollbarWidth: "none",
      msOverflowStyle: "none"
    }}
  >{children}</div>{footer && <div style={{
    padding: "12px 20px calc(16px + env(safe-area-inset-bottom, 0px))",
    background: "var(--color-paper)",
    position: "sticky",
    bottom: 0
  }}>{footer}</div>}</div></div>;
};
