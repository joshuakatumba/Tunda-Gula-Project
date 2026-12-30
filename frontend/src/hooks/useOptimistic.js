import { useCallback } from "react";
import { toast } from "sonner";
import { useI18n } from "../context/I18nContext";

/**
 * Show the change at once, then save it. If saving fails, put it back and say why.
 *   await optimistic({ apply: () => setRows(next), rollback: () => setRows(prev), commit: () => api.patch(...) })
 * apply may return its own rollback function instead.
 */
export async function optimistic({ apply, rollback, commit, error }) {
  const undo = apply?.();
  try {
    return await commit();
  } catch (e) {
    (rollback || (typeof undo === "function" ? undo : null))?.();
    toast.error(error || e?.message || "");
    throw e;
  }
}

/**
 * A toast with an Undo button. Returns the toast id.
 *   toastUndo("Removed", () => restore(), { label: t("common.undo") })
 */
export function toastUndo(message, onUndo, { label = "Undo", duration = 5000, onDismiss, onAutoClose } = {}) {
  return toast(message, {
    duration,
    action: { label, onClick: () => onUndo?.() },
    classNames: { actionButton: "tg-toast-action" },
    onDismiss,
    onAutoClose,
  });
}

/**
 * Remove (or change) something now, offer Undo, and only save when the toast goes away.
 *   withUndo({ message: t("..."), apply: () => hide(id), rollback: () => show(id), commit: () => api.delete(...) })
 */
export function withUndo({ message, apply, rollback, commit, label, duration = 5000, error }) {
  const undo = apply?.();
  const restore = rollback || (typeof undo === "function" ? undo : null);
  let undone = false;
  let sent = false;
  const send = async () => {
    if (undone || sent) return;
    sent = true;
    try { await commit?.(); } catch (e) { restore?.(); toast.error(error || e?.message || ""); }
  };
  toastUndo(message, () => { undone = true; restore?.(); }, { label, duration, onDismiss: send, onAutoClose: send });
}

/** The same helpers with the Undo label in the reader's language. */
export function useOptimistic() {
  const { t } = useI18n();
  const label = t("common.undo");
  return {
    optimistic: useCallback((o) => optimistic(o), []),
    withUndo: useCallback((o) => withUndo({ label, ...o }), [label]),
    toastUndo: useCallback((msg, onUndo, o = {}) => toastUndo(msg, onUndo, { label, ...o }), [label]),
  };
}
