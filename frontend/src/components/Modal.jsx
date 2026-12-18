import React from "react";
import { X } from "lucide-react";
import { useI18n } from "../context/I18nContext";
export const Modal = ({
  title,
  onClose,
  children,
  wide,
  footer
}) => {
  const { t } = useI18n();
  const onCloseRef = React.useRef(onClose);
  React.useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);
  // The modal owns one history entry so the phone's Back button closes it.
  // Removing that entry is deferred: React (StrictMode, fast refresh) may unmount
  // and remount the same modal at once, and an immediate history.back() would then
  // fire a popstate that closes the freshly reopened modal.
  const idRef = React.useRef(`m${Math.random().toString(36).slice(2)}`);
  const pendingBackRef = React.useRef(null);
  React.useEffect(() => {
    const id = idRef.current;
    if (pendingBackRef.current) {
      clearTimeout(pendingBackRef.current);
      pendingBackRef.current = null;
    }
    const prevBody = document.body.style.overflow;
    const prevHtml = document.documentElement.style.overflow;
    document.body.style.overflow = "hidden";
    document.documentElement.style.overflow = "hidden";
    if (window.history.state?.modal !== id) {
      window.history.pushState({ ...window.history.state, modal: id }, "");
    }
    const handlePopState = (e) => {
      if (e.state?.modal !== id && onCloseRef.current) onCloseRef.current();
    };
    window.addEventListener("popstate", handlePopState);
    return () => {
      document.body.style.overflow = prevBody;
      document.documentElement.style.overflow = prevHtml;
      window.removeEventListener("popstate", handlePopState);
      pendingBackRef.current = setTimeout(() => {
        pendingBackRef.current = null;
        if (window.history.state?.modal === id) window.history.back();
      }, 0);
    };
  }, []);
  return <div className="veil" onClick={onClose}><div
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
      padding: "14px 20px",
      display: "flex",
      justifyContent: "space-between",
      alignItems: "center",
      borderBottom: "1px solid var(--color-fog)"
    }}
  ><h2 style={{
    margin: 0,
    fontFamily: "var(--font-display)",
    fontSize: "18px",
    fontWeight: 600,
    letterSpacing: "-0.02em",
    color: "var(--color-obsidian)"
  }}>{title}</h2><button
    onClick={onClose}
    aria-label={t("common.close")}
    style={{
      display: "inline-flex",
      alignItems: "center",
      justifyContent: "center",
      width: "32px",
      height: "32px",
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
    padding: "12px 20px",
    borderTop: "1px solid var(--color-fog)",
    background: "var(--color-paper)",
    position: "sticky",
    bottom: 0
  }}>{footer}</div>}</div></div>;
};
