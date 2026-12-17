import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { MessageSquare, Send } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { asList, Button, Card, Empty, ErrorNote, PageHeader, Skeleton, dateTime, useFetch } from "../ui";
import Translatable from "../vici/Translatable";
import { useViciStatus } from "../vici/useVici";

export default function Messages() {
  const { t } = useI18n();
  const [params, setParams] = useSearchParams();
  const list = useFetch("/trade/conversations/");
  const convos = asList(list.data);
  const openId = params.get("c") || (convos[0] && String(convos[0].id));

  return (
    <>
      <PageHeader title={t("ws.nav.messages")} description={t("ws.msg.sub")} />
      <div className="ws-grid" style={{ gridTemplateColumns: "minmax(240px, 320px) 1fr", alignItems: "start" }}>
        <Card pad={false}>
          {list.loading && !convos.length ? <Skeleton /> : list.error ? <ErrorNote error={list.error} onRetry={list.reload} /> : convos.length ? (
            <div className="ws-list">
              {convos.map((c) => (
                <div key={c.id} className="ws-list-item click" style={String(c.id) === openId ? { background: "var(--accent-soft)" } : undefined}
                  onClick={() => setParams({ c: String(c.id) })}>
                  <div className="main">
                    <div className="t" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{c.other_party || c.subject}</div>
                    <div className="s" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{c.subject}</div>
                    <div className="s" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{c.last_message}</div>
                  </div>
                  {c.unread > 0 && <b className="ws-badge brand">{c.unread}</b>}
                </div>
              ))}
            </div>
          ) : <Empty icon={MessageSquare} title={t("ws.msg.none")} text={t("ws.msg.none_text")} />}
        </Card>
        {openId ? <Thread key={openId} id={openId} onSent={list.reload} /> : null}
      </div>
    </>
  );
}

function Thread({ id, onSent }) {
  const { t } = useI18n();
  const { data, loading, error, reload } = useFetch(`/trade/conversations/${id}/messages/`);
  const { translate } = useViciStatus();
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [data]);

  const send = async (e) => {
    e.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    try {
      await api.post(`/trade/conversations/${id}/messages/`, { body });
      setBody("");
      reload();
      onSent();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (loading && !data) return <Card><Skeleton /></Card>;
  if (error) return <Card><ErrorNote error={error} onRetry={reload} /></Card>;
  return (
    <Card pad={false}>
      <div style={{ padding: 16, borderBottom: "1px solid var(--g-100)" }}>
        <div style={{ fontWeight: 600 }}>{data.conversation.other_party}</div>
        <div className="ws-small ws-muted">{data.conversation.subject}</div>
      </div>
      <div style={{ padding: 16, display: "flex", flexDirection: "column", gap: 8, maxHeight: "55dvh", overflowY: "auto" }}>
        {data.messages.map((m) => (
          <div key={m.id} style={{ alignSelf: m.is_mine ? "flex-end" : "flex-start", maxWidth: "78%" }}>
            <Translatable text={m.body} enabled={translate && !m.is_mine} style={{ background: m.is_mine ? "var(--brand)" : "var(--g-100)", color: m.is_mine ? "#fff" : "var(--g-900)", padding: "8px 12px", borderRadius: 12, whiteSpace: "pre-wrap" }} />
            <div className="ws-small ws-muted" style={{ textAlign: m.is_mine ? "right" : "left", marginTop: 4 }}>{m.is_mine ? t("ws.msg.you") : m.sender_name} · {dateTime(m.created_at)}</div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <form onSubmit={send} className="ws-row" style={{ padding: 16, borderTop: "1px solid var(--g-100)", flexWrap: "nowrap" }}>
        <input className="ws-input" value={body} onChange={(e) => setBody(e.target.value)} placeholder={t("ws.msg.write")} aria-label={t("ws.msg.write")} maxLength={4000} />
        <Button variant="primary" icon={Send} loading={busy} onClick={send} aria-label={t("ws.msg.send")} />
      </form>
    </Card>
  );
}
