import React, { useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "../icons";
import { useI18n } from "../context/I18nContext";
import { useSheet } from "../hooks/useSheet";
import "../workspace/workspace.css";

/**
 * A sheet for details: a centered card on wide screens that opens wider then taller,
 * a bottom sheet on phones that follows the finger. Back, Esc, a tap outside or a swipe
 * down close it; the page behind dims and blurs.
 *   <Sheet title="Tomatoes" onClose={close} footer={<Button>...</Button>}>...</Sheet>
 */
export function Sheet({ title, onClose, children, footer, wide = false }) {
  const { t } = useI18n();
  const ref = useRef(null);
  useSheet(ref, onClose);
  return createPortal(
    <div className="ws-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div ref={ref} className={`ws-modal ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : undefined}>
        <div className="ws-modal-h">
          {title && <h2>{title}</h2>}
          <button type="button" className="ws-btn ghost icon" onClick={onClose} aria-label={t("common.close")}>
            <X size={18} />
          </button>
        </div>
        <div className="ws-modal-b tg-sheet-body">{children}</div>
        {footer && <div className="ws-modal-f">{footer}</div>}
      </div>
    </div>,
    document.body
  );
}
