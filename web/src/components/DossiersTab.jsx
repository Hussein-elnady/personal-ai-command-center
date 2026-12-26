import React, { useMemo, useState } from "react";
import {
  FolderKanban,
  Sparkles,
  ChevronDown,
  ChevronUp,
  ArrowUpRight,
  PenSquare,
  Flame,
  Loader2,
  FileText,
} from "lucide-react";
import { apiGet, apiPost } from "../api";
import MdBlock from "./MdBlock";

export default function DossiersTab({
  pillars = [],
  dossiers = [],
  archivePolicy = {},
  onRefresh,
  onNotify,
  onLogActivity,
}) {
  const [selectedPillar, setSelectedPillar] = useState("all");
  const [statusFilter, setStatusFilter] = useState("active");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState({});
  const [busyId, setBusyId] = useState("");
  const [relatedMap, setRelatedMap] = useState({});

  async function findRelated(dos) {
    setBusyId(`rel-${dos.id}`);
    try {
      const res = await apiGet(`/api/semantic/search?q=${encodeURIComponent(dos.title || "")}&limit=5`);
      const filteredRel = (res.results || []).filter((r) => r.id !== `dossier:${dos.id}`).slice(0, 4);
      setRelatedMap((p) => ({ ...p, [dos.id]: { mode: res.mode, items: filteredRel } }));
    } catch (err) {
      onNotify("⚠️ تعذر البحث الدلالي: " + err.message);
    } finally {
      setBusyId("");
    }
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return dossiers.filter((d) => {
      if (selectedPillar !== "all" && d.pillar_id !== selectedPillar) return false;
      if (statusFilter === "hot" && d.status !== "hot") return false;
      if (statusFilter === "clustered" && (d.card_count || 0) < 2) return false;
      if (statusFilter === "active" && d.status === "archived") return false;
      if (statusFilter === "archived" && d.status !== "archived") return false;
      if (q) {
        const hay = `${d.title || ""} ${d.summary || ""} ${(d.terms || []).join(" ")} ${d.pillar_label || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [dossiers, selectedPillar, statusFilter, query]);

  async function summarizeDossier(dos) {
    setBusyId(`sum-${dos.id}`);
    try {
      const res = await apiPost("/api/dossiers/summarize", { dossier_id: dos.id });
      if (!res.ok) {
        onNotify(`⚠️ ${res.error || "تعذر التلخيص."}`);
        return;
      }
      onLogActivity?.("dossier", `تلخيص AI لملف الموضوع: ${dos.title}`);
      onNotify("✅ تم تحديث ملخص ملف الموضوع بواسطة AI.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ تعذر التلخيص: " + err.message);
    } finally {
      setBusyId("");
    }
  }

  async function generateDraft(dos, platform, kind) {
    setBusyId(`dr-${dos.id}-${platform}-${kind}`);
    try {
      const res = await apiPost("/api/dossiers/generate_draft", {
        dossier_id: dos.id,
        platform,
        kind,
      });
      if (!res.ok) {
        onNotify(`⚠️ ${res.error || "تعذر توليد المسودة."}`);
        return;
      }
      onLogActivity?.("draft", `توليد مسودة ${platform} (${kind}) من Dossier: ${dos.title}`);
      onNotify(res.message || "✅ تم توليد مسودة جديدة بحالة pending في استوديو الإنتاج.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ توليد المسودة: " + err.message);
    } finally {
      setBusyId("");
    }
  }

  const hotCount = dossiers.filter((d) => d.status === "hot").length;
  const clusteredCount = dossiers.filter((d) => (d.card_count || 0) >= 2).length;

  return (
    <div className="stack" style={{ gap: 16 }}>
      {/* 6 Pillars Strip */}
      <div className="card stack" style={{ gap: 12 }}>
        <div className="row-between">
          <div>
            <h3 className="card-title" style={{ margin: 0 }}>
              <FolderKanban size={17} color="var(--cyan)" /> الأعمدة المعرفية الـ 6 ({pillars.length})
            </h3>
            <p style={{ margin: "4px 0 0", fontSize: "0.8rem", color: "var(--muted)" }}>
              تصنيف تلقائي + Story Clustering يجمع الأخبار المتشابهة في ملفات حيّة (Dossiers). الأرشفة التلقائية غير مدمرة بعد{" "}
              {archivePolicy.after_days ?? 7} أيام للبطاقات ذات Score أقل من {archivePolicy.min_signal_score ?? 55}.
            </p>
          </div>
          <span className="badge badge-accent">🔥 {hotCount} Hot • 🔗 {clusteredCount} مجمّع</span>
        </div>

        <div className="grid-3" style={{ gap: 10 }}>
          {pillars.map((p) => {
            const active = selectedPillar === p.id;
            return (
              <button
                key={p.id}
                onClick={() => setSelectedPillar(active ? "all" : p.id)}
                className="card"
                style={{
                  textAlign: "right",
                  cursor: "pointer",
                  padding: "12px 14px",
                  borderColor: active ? p.color || "var(--accent)" : "var(--border)",
                  background: active ? "var(--accent-soft)" : "var(--bg-elevated)",
                  transition: "border-color 0.15s ease",
                }}
              >
                <div className="row-between">
                  <span style={{ fontWeight: 700, fontSize: "0.9rem" }}>
                    {p.icon} {p.short}
                  </span>
                  <span className="badge" style={{ borderColor: p.color }}>
                    {p.dossier_count ?? 0} ملف
                  </span>
                </div>
                <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 4 }}>{p.label}</div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8, fontSize: "0.72rem" }}>
                  <span className="badge badge-green">{p.active_cards ?? 0} نشط</span>
                  {(p.hot_dossiers ?? 0) > 0 && <span className="badge badge-amber">🔥 {p.hot_dossiers}</span>}
                  {(p.archived_cards ?? 0) > 0 && <span className="badge">أرشيف {p.archived_cards}</span>}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Filters */}
      <div className="card row-between" style={{ gap: 10, flexWrap: "wrap" }}>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {[
            { id: "active", label: "النشطة" },
            { id: "hot", label: `🔥 Hot (${hotCount})` },
            { id: "clustered", label: `🔗 متعددة المصادر (${clusteredCount})` },
            { id: "archived", label: "مؤرشفة" },
            { id: "all", label: `الكل (${dossiers.length})` },
          ].map((f) => (
            <button
              key={f.id}
              className={`chip ${statusFilter === f.id ? "active" : ""}`}
              onClick={() => setStatusFilter(f.id)}
            >
              {f.label}
            </button>
          ))}
          {selectedPillar !== "all" && (
            <button className="btn btn-sm" onClick={() => setSelectedPillar("all")}>
              إلغاء فلتر العمود
            </button>
          )}
        </div>
        <input
          className="input"
          style={{ width: 220 }}
          placeholder="ابحث في ملفات المواضيع..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>

      <div style={{ fontSize: "0.8rem", color: "var(--muted)" }}>
        عرض {Math.min(filtered.length, 40)} من أصل {filtered.length} ملف موضوع مطابق.
      </div>

      {filtered.length === 0 ? (
        <div className="empty-state">لا توجد ملفات مواضيع مطابقة لهذا الفلتر حاليًا.</div>
      ) : (
        <div className="stack" style={{ gap: 12 }}>
          {filtered.slice(0, 40).map((dos) => {
            const isOpen = !!expanded[dos.id];
            const sumBusy = busyId === `sum-${dos.id}`;
            return (
              <div
                key={dos.id}
                className="card stack"
                style={{
                  gap: 10,
                  borderInlineStart: `3px solid ${dos.pillar_color || "var(--accent)"}`,
                }}
              >
                <div className="row-between" style={{ alignItems: "flex-start" }}>
                  <div style={{ flex: 1 }}>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", marginBottom: 6 }}>
                      <span className="badge" style={{ borderColor: dos.pillar_color }}>
                        {dos.pillar_icon} {dos.pillar_short}
                      </span>
                      {dos.status === "hot" && (
                        <span className="badge badge-amber">
                          <Flame size={11} /> Hot
                        </span>
                      )}
                      <span className="badge badge-cyan">{dos.card_count} كارت</span>
                      <span className="badge badge-accent">Score {dos.top_score}</span>
                      {dos.latest_date && (
                        <span style={{ fontSize: "0.74rem", color: "var(--muted)" }}>
                          {dos.first_date && dos.first_date !== dos.latest_date
                            ? `${dos.first_date} ← ${dos.latest_date}`
                            : dos.latest_date}
                        </span>
                      )}
                      {(dos.draft_count || 0) > 0 && (
                        <span className="badge badge-green">
                          <FileText size={11} /> {dos.draft_count} مسودة
                        </span>
                      )}
                    </div>
                    <h4 style={{ margin: 0, fontSize: "1rem", lineHeight: 1.45 }}>{dos.title}</h4>
                  </div>
                </div>

                {dos.summary && (
                  <div
                    style={{
                      fontSize: "0.86rem",
                      color: "var(--text)",
                      background: "var(--bg-elevated)",
                      border: "1px solid var(--border)",
                      borderRadius: 10,
                      padding: "10px 12px",
                    }}
                  >
                    <MdBlock text={dos.summary} />
                  </div>
                )}

                {relatedMap[dos.id] && (
                  <div
                    style={{
                      padding: "10px 12px",
                      borderRadius: 10,
                      background: "var(--accent-soft)",
                      border: "1px solid rgba(99,102,241,0.3)",
                      fontSize: "0.8rem",
                    }}
                  >
                    <div className="row-between" style={{ marginBottom: 6 }}>
                      <strong>🔗 مواضيع/ملاحظات مرتبطة بالمعنى</strong>
                      <span className="badge badge-cyan">{relatedMap[dos.id].mode === "gemini" ? "Gemini" : "محلي"}</span>
                    </div>
                    {relatedMap[dos.id].items.length === 0 ? (
                      <div style={{ color: "var(--muted)" }}>لا توجد ملفات مرتبطة مباشرة بعد.</div>
                    ) : (
                      <div className="stack" style={{ gap: 4 }}>
                        {relatedMap[dos.id].items.map((rel) => (
                          <div key={rel.id} className="row-between" style={{ gap: 6 }}>
                            <span>• {rel.title}</span>
                            <span className="badge">{rel.kind} ({rel.score})</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {dos.terms?.length > 0 && (
                  <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                    {dos.terms.map((t) => (
                      <span key={t} className="badge" style={{ fontSize: "0.71rem" }}>
                        #{t}
                      </span>
                    ))}
                  </div>
                )}

                <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                  <button
                    className="btn btn-sm"
                    disabled={!!busyId}
                    onClick={() => findRelated(dos)}
                  >
                    {busyId === `rel-${dos.id}` ? <Loader2 size={13} className="spin" /> : "🔗"} مرتبطة بالمعنى
                  </button>
                  <button
                    className="btn btn-sm btn-primary"
                    disabled={!!busyId}
                    onClick={() => generateDraft(dos, "linkedin", "post")}
                  >
                    {busyId === `dr-${dos.id}-linkedin-post` ? (
                      <Loader2 size={13} className="spin" />
                    ) : (
                      <PenSquare size={13} />
                    )}
                    مسودة LinkedIn
                  </button>
                  <button
                    className="btn btn-sm"
                    disabled={!!busyId}
                    onClick={() => generateDraft(dos, "x", "thread")}
                  >
                    {busyId === `dr-${dos.id}-x-thread` ? (
                      <Loader2 size={13} className="spin" />
                    ) : (
                      <PenSquare size={13} />
                    )}
                    ثريد X
                  </button>
                  <button
                    className="btn btn-sm"
                    disabled={!!busyId}
                    onClick={() => generateDraft(dos, "x", "reply")}
                  >
                    رد X
                  </button>
                  <button
                    className="btn btn-sm"
                    disabled={sumBusy || !!busyId}
                    onClick={() => summarizeDossier(dos)}
                  >
                    {sumBusy ? <Loader2 size={13} className="spin" /> : <Sparkles size={13} />}
                    تلخيص AI مدمج
                  </button>
                  <button
                    className="btn btn-sm"
                    onClick={() => setExpanded((prev) => ({ ...prev, [dos.id]: !prev[dos.id] }))}
                  >
                    {isOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                    {isOpen ? "إخفاء الكروت" : `عرض الكروت المجمعة (${dos.items?.length || 0})`}
                  </button>
                </div>

                {isOpen && (
                  <div className="stack" style={{ gap: 6, paddingTop: 8, borderTop: "1px solid var(--border)" }}>
                    {(dos.items || []).map((it) => (
                      <div
                        key={it.id}
                        className="row-between"
                        style={{
                          padding: "6px 10px",
                          borderRadius: 8,
                          background: "var(--bg-elevated)",
                          fontSize: "0.82rem",
                        }}
                      >
                        <div style={{ flex: 1 }}>
                          <span>{it.title}</span>
                          <div style={{ fontSize: "0.72rem", color: "var(--muted)" }}>
                            {it.platform} • {it.date} • Score {it.score}
                            {it.auto_archived ? " • مؤرشف" : ""}
                          </div>
                        </div>
                        {it.url && (
                          <a href={it.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm">
                            فتح <ArrowUpRight size={12} />
                          </a>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
