import React, { useCallback, useEffect, useState } from "react";
import { Check, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { ADMIN } from "../nav";
import { Button, ErrorNote, Skeleton } from "../ui";

const MAX = 300;

/** One-line form that teaches Vici something about this organization. */
export function TeachForm({ org, onSaved, onCancel, autoFocus }) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async (e) => {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    try {
      const lesson = await api.post(`/vici/org/${org.slug}/lessons/`, { text: text.trim() });
      setText("");
      toast.success(t(lesson.is_active ? "vici.lesson_saved" : "vici.lesson_pending"));
      onSaved?.(lesson);
    } catch (err) {
      toast.error(t(err.data?.code === "lessons_full" ? "vici.lessons_full" : "vici.err_save"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="vici-teach" onSubmit={save}>
      <label className="ws-field">
        <span>{t("vici.teach_label")}</span>
        <textarea className="ws-textarea" rows={2} maxLength={MAX} value={text} autoFocus={autoFocus} placeholder={t("vici.teach_example")} onChange={(e) => setText(e.target.value)} />
      </label>
      <div className="ws-row">
        <Button type="submit" variant="primary" size="sm" loading={busy} disabled={!text.trim()}>{t("vici.teach_save")}</Button>
        {onCancel && <Button variant="ghost" size="sm" onClick={onCancel}>{t("vici.cancel")}</Button>}
      </div>
    </form>
  );
}

/** What this organization has taught Vici. Owners and managers approve and delete. */
export function Lessons({ org }) {
  const { t } = useI18n();
  const admin = ADMIN.includes(org.my_role);
  const [lessons, setLessons] = useState(null);
  const [error, setError] = useState(null);
  const url = `/vici/org/${org.slug}/lessons/`;

  const load = useCallback(() => {
    setError(null);
    api.get(url).then(setLessons).catch(setError);
  }, [url]);
  useEffect(load, [load]);

  const run = async (request) => {
    try {
      await request();
      load();
    } catch (err) {
      toast.error(t(err.data?.code === "lessons_full" ? "vici.lessons_full" : "vici.err_save"));
    }
  };

  return (
    <>
      <p className="vici-hello">{t("vici.lessons_about", { org: org.name })}</p>
      <TeachForm org={org} onSaved={load} />
      {error ? <ErrorNote error={error} onRetry={load} /> : !lessons ? <Skeleton rows={3} /> : lessons.length === 0
        ? <p className="ws-muted">{t("vici.lessons_none")}</p>
        : (
          <ul className="vici-lessons">
            {lessons.map((l) => (
              <li key={l.id}>
                <div>
                  {l.text}
                  <div className="ws-small ws-muted">{l.created_by_name}{!l.is_active && ` · ${t("vici.lesson_waiting")}`}</div>
                </div>
                {admin && !l.is_active && <Button variant="secondary" size="sm" icon={Check} onClick={() => run(() => api.post(`${url}${l.id}/approve/`))} aria-label={t("vici.lesson_approve")} title={t("vici.lesson_approve")} />}
                {admin && <Button variant="ghost" size="sm" icon={Trash2} onClick={() => run(() => api.delete(`${url}${l.id}/`))} aria-label={t("vici.lesson_delete")} title={t("vici.lesson_delete")} />}
              </li>
            ))}
          </ul>
        )}
    </>
  );
}
