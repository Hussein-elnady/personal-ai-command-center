import React, { useEffect, useRef, useState } from "react";
import { Sparkles, X, Send, Loader2, Trash2, ArrowUpRight } from "lucide-react";
import { apiPost } from "../api";
import MdBlock from "./MdBlock";

const QUICK_PROMPTS = [
  "إيه أهم حاجة حصلت في FHIR آخر فترة؟",
  "لخّصلي خطة الأسبوع ومهام النهارده",
  "إيه أقوى موضوع ساخن ينفع أعمله بوست LinkedIn؟",
];

export default function CopilotDrawer({ open, onClose, onNavigate, onNotify, onRefresh }) {
  const [messages, setMessages] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("cc_copilot_history") || "[]");
    } catch (_e) {
      return [];
    }
  });
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionBusy, setActionBusy] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    try {
      localStorage.setItem("cc_copilot_history", JSON.stringify(messages.slice(-24)));
    } catch (_e) {}
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, open]);

  if (!open) return null;

  async function ask(rawQ) {
    const q = String(rawQ ?? input).trim();
    if (!q || busy) return;
    setInput("");
    const userMsg = { role: "user", text: q, at: new Date().toLocaleTimeString("ar-EG", { hour: "2-digit", minute: "2-digit" }) };
    const nextHist = [...messages, userMsg];
    setMessages(nextHist);
    setBusy(true);
    try {
      const res = await apiPost("/api/copilot/ask", {
        question: q,
        history: nextHist.slice(-6).map((m) => ({ role: m.role, text: m.text })),
      });
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.answer || "",
          mode: res.mode || "fallback",
          citations: res.citations || [],
          actions: res.actions || [],
          at: res.at || "",
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: `⚠️ تعذر الرد حاليًا: ${err.message}`, mode: "error", citations: [], actions: [] },
      ]);
    } finally {
      setBusy(false);
    }
  }

  async function runAction(act) {
    if (act.type !== "generate_draft" || !act.dossier_id) return;
    const key = `${act.dossier_id}-${act.platform}-${act.draft_type}`;
    setActionBusy(key);
    try {
      const res = await apiPost("/api/dossiers/generate_draft", {
        dossier_id: act.dossier_id,
        platform: act.platform || "linkedin",
        type: act.draft_type || "post",
      });
      onNotify(res.message || "✅ تم إنشاء المسودة بحالة pending.");
      onRefresh?.();
    } catch (err) {
      onNotify("⚠️ تعذر إنشاء المسودة: " + err.message);
    } finally {
      setActionBusy("");
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose} style={{ justifyContent: "flex-start", padding: 0 }}>
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: "min(460px, 95vw)",
          height: "100vh",
          background: "var(--surface)",
          borderInlineEnd: "1px solid var(--border-strong)",
          display: "flex",
          flexDirection: "column",
          boxShadow: "0 20px 60px rgba(0,0,0,0.45)",
        }}
      >
        <div
          className="row-between"
          style={{
            padding: "14px 16px",
            borderBottom: "1px solid var(--border)",
            background: "var(--bg-elevated)",
          }}
        >
          <div>
            <strong style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.98rem" }}>
              <Sparkles size={16} color="var(--cyan)" /> المساعد التنفيذي (Copilot)
            </strong>
            <div style={{ fontSize: "0.73rem", color: "var(--muted)" }}>
              مُسنَد بملفات المواضيع + المعرفة + تقويم الأسبوع (بدون اختلاق)
            </div>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            {messages.length > 0 && (
              <button
                className="btn btn-sm"
                title="مسح المحادثة"
                onClick={() => {
                  setMessages([]);
                  localStorage.removeItem("cc_copilot_history");
                }}
              >
                <Trash2 size={13} />
              </button>
            )}
            <button className="btn btn-sm" onClick={onClose}>
              <X size={15} />
            </button>
          </div>
        </div>

        <div style={{ flex: 1, overflowY: "auto", padding: 14, display: "flex", flexDirection: "column", gap: 12 }}>
          {messages.length === 0 && (
            <div className="stack" style={{ gap: 10 }}>
              <div style={{ fontSize: "0.84rem", color: "var(--muted)", lineHeight: 1.6 }}>
                اسألني أي سؤال عن أبحاثك أو ملفات المواضيع أو خطة الأسبوع. تقدر كمان تحوّل أي نتيجة لمسودة جاهزة للمراجعة بضغطة واحدة.
              </div>
              {QUICK_PROMPTS.map((qp) => (
                <button
                  key={qp}
                  className="btn btn-sm"
                  style={{ justifyContent: "flex-start", textAlign: "right" }}
                  onClick={() => ask(qp)}
                >
                  ✨ {qp}
                </button>
              ))}
            </div>
          )}

          {messages.map((m, idx) => (
            <div
              key={idx}
              style={{
                alignSelf: m.role === "user" ? "flex-start" : "stretch",
                padding: "10px 12px",
                borderRadius: 12,
                background: m.role === "user" ? "var(--accent-soft)" : "var(--bg-elevated)",
                border: `1px solid ${m.role === "user" ? "rgba(99,102,241,0.35)" : "var(--border)"}`,
                fontSize: "0.86rem",
              }}
            >
              <div className="row-between" style={{ marginBottom: 4, fontSize: "0.7rem", color: "var(--muted)" }}>
                <span>{m.role === "user" ? "أنت" : "🤖 Copilot"}</span>
                <span>
                  {m.mode === "llm" ? "Gemini Grounded" : m.mode === "fallback" ? "Local Grounded" : ""}{" "}
                  {m.at}
                </span>
              </div>
              <MdBlock text={m.text} />

              {m.citations && m.citations.length > 0 && (
                <div style={{ marginTop: 8, paddingTop: 8, borderTop: "1px solid var(--border)", display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {m.citations.map((c, ci) => (
                    <button
                      key={ci}
                      className="chip"
                      style={{ fontSize: "0.72rem" }}
                      onClick={() => {
                        if (c.target) onNavigate(c.target.section, c.target.tab);
                        onClose();
                      }}
                    >
                      <ArrowUpRight size={11} /> {String(c.title || "").slice(0, 32)}
                    </button>
                  ))}
                </div>
              )}

              {m.actions && m.actions.length > 0 && (
                <div style={{ marginTop: 8, display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {m.actions.map((act, ai) => {
                    const key = `${act.dossier_id}-${act.platform}-${act.draft_type}`;
                    return (
                      <button
                        key={ai}
                        className="btn btn-sm btn-primary"
                        disabled={!!actionBusy}
                        onClick={() => runAction(act)}
                      >
                        {actionBusy === key ? <Loader2 size={12} className="spin" /> : null}
                        {act.label}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          ))}

          {busy && (
            <div style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--muted)", fontSize: "0.84rem" }}>
              <Loader2 size={15} className="spin" /> جاري البحث في ملفاتك وصياغة الإجابة...
            </div>
          )}
          <div ref={endRef} />
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask(input);
          }}
          style={{
            padding: 12,
            borderTop: "1px solid var(--border)",
            display: "flex",
            gap: 8,
            background: "var(--bg-elevated)",
          }}
        >
          <input
            className="input"
            style={{ flex: 1 }}
            placeholder="اسأل مساعدك عن أبحاثك أو خطة الأسبوع..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={busy}
          />
          <button className="btn btn-primary" type="submit" disabled={busy || !input.trim()}>
            <Send size={15} />
          </button>
        </form>
      </div>
    </div>
  );
}
