import React, { useMemo, useState } from "react";
import {
  PenSquare,
  FlaskConical,
  LayoutTemplate,
  Sparkles,
  CheckCircle2,
  Send,
  Trash2,
  Copy,
  Save,
  Plus,
  Calendar,
} from "lucide-react";
import { apiPost } from "../api";
import EditorialCalendarTab from "../components/EditorialCalendarTab";

const LANES = [
  { id: "x_reply", label: "ردود X" },
  { id: "x_post", label: "بوستات X" },
  { id: "li_comment", label: "تعليقات LinkedIn" },
  { id: "li_post", label: "منشورات LinkedIn" },
  { id: "all", label: "الكل" },
];

function laneOf(d) {
  const p = String(d.platform || "").toLowerCase();
  const t = String(d.type || "").toLowerCase();
  if (p === "x" && (t.includes("reply") || t.includes("quote"))) return "x_reply";
  if (p === "x") return "x_post";
  if (p === "linkedin" && t.includes("comment")) return "li_comment";
  if (p === "linkedin") return "li_post";
  return "all";
}

export default function StudioView({ data, subTab, setSubTab, onRefresh, onNotify, onLogActivity }) {
  const currentTab = subTab || "drafts";
  const [lane, setLane] = useState("all");
  const [draftEdits, setDraftEdits] = useState({});
  const [pbIdea, setPbIdea] = useState("");
  const [pbType, setPbType] = useState("project");
  const [pbBusy, setPbBusy] = useState(false);

  // Carousel state
  const [carTopic, setCarTopic] = useState("");
  const [carTheme, setCarTheme] = useState("midnight");
  const [carSlides, setCarSlides] = useState([]);
  const [carBusy, setCarBusy] = useState(false);

  const drafts = data?.drafts || [];
  const playbooks = data?.playbooks || [];
  const carousels = data?.carousels || [];

  const filteredDrafts = useMemo(() => {
    return drafts.filter((d) => lane === "all" || laneOf(d) === lane);
  }, [drafts, lane]);

  async function saveDraft(d, status) {
    const draftPath = d.path || d.rel_path;
    const body = draftEdits[draftPath] ?? d.body;
    try {
      await apiPost("/api/drafts/update", {
        path: draftPath,
        status: status || d.status || "pending",
        body,
      });
      onNotify(
        status === "approved"
          ? "✅ تم اعتماد المسودة وحفظ أسلوبك في Style Memory."
          : status === "posted"
            ? "🚀 تم تسجيل المنشور كـ Posted!"
            : "💾 تم حفظ التعديلات."
      );
      onLogActivity?.("draft", `${status || "saved"}: ${d.title}`, d.platform || "");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function rewriteDraft(d, instruction) {
    const draftPath = d.path || d.rel_path;
    onNotify("✨ جاري إعادة الصياغة بالعامية المصرية المهنية...");
    try {
      const res = await apiPost("/api/ai/rewrite", {
        text: draftEdits[draftPath] ?? d.body,
        platform: d.platform || "linkedin",
        instruction,
      });
      if (res.text) {
        setDraftEdits((prev) => ({ ...prev, [draftPath]: res.text }));
        onNotify("✅ تم تحديث الصياغة — راجعها قبل الاعتماد.");
      }
    } catch (err) {
      onNotify("⚠️ خطأ AI: " + err.message);
    }
  }

  async function togglePlaybookTask(pb, idx, checked) {
    try {
      await apiPost("/api/playbooks/toggle_task", {
        path: pb.path || pb.rel_path,
        index: idx,
        done: checked,
      });
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function generatePlaybook(e) {
    e.preventDefault();
    if (!pbIdea.trim()) return;
    setPbBusy(true);
    try {
      const res = await apiPost("/api/playbooks/generate", {
        topic: pbIdea.trim(),
        type: pbType,
      });
      setPbIdea("");
      onNotify(res.message || "✅ تم توليد Blueprint جديد في Action Lab!");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    } finally {
      setPbBusy(false);
    }
  }

  async function generateCarousel(e) {
    e.preventDefault();
    if (!carTopic.trim()) return;
    setCarBusy(true);
    try {
      const res = await apiPost("/api/carousel/generate", {
        topic: carTopic.trim(),
        slide_count: 6,
      });
      setCarSlides(res.slides || []);
      onNotify(`✅ تم توليد ${(res.slides || []).length} شرائح.`);
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    } finally {
      setCarBusy(false);
    }
  }

  async function saveCarouselDesign() {
    if (!carSlides.length) return;
    try {
      await apiPost("/api/carousels/save", {
        title: carTopic.trim() || "Carousel Design",
        theme: carTheme,
        slides: carSlides,
      });
      onNotify("💾 تم حفظ تصميم الـ Carousel في مكتبتك.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  function copy(txt) {
    navigator.clipboard?.writeText(txt);
    onNotify("📋 تم نسخ النص.");
  }

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">✍️ استوديو الإنتاج</h1>
          <p className="page-sub">
            مسودات X و LinkedIn (مراجعة بشرية كاملة)، مختبر المشاريع التفاعلي (Action Lab)، واستوديو الـ Carousel.
          </p>
        </div>
      </div>

      <div className="subtabs">
        <button className={`subtab ${currentTab === "drafts" ? "active" : ""}`} onClick={() => setSubTab("drafts")}>
          <PenSquare size={14} /> المسودات ({drafts.filter((d) => d.status === "pending").length})
        </button>
        <button className={`subtab ${currentTab === "calendar" ? "active" : ""}`} onClick={() => setSubTab("calendar")}>
          <Calendar size={14} /> تقويم النشر ({(data?.editorial_calendar?.slots || []).length})
        </button>
        <button className={`subtab ${currentTab === "playbooks" ? "active" : ""}`} onClick={() => setSubTab("playbooks")}>
          <FlaskConical size={14} /> Action Lab ({playbooks.length})
        </button>
        <button className={`subtab ${currentTab === "carousel" ? "active" : ""}`} onClick={() => setSubTab("carousel")}>
          <LayoutTemplate size={14} /> Carousel ({carousels.length})
        </button>
      </div>

      {currentTab === "calendar" && (
        <EditorialCalendarTab
          calendar={data?.editorial_calendar}
          onRefresh={onRefresh}
          onNotify={onNotify}
          onLogActivity={onLogActivity}
          onOpenDrafts={() => setSubTab("drafts")}
        />
      )}

      {currentTab === "drafts" && (
        <div className="stack">
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {LANES.map((l) => (
              <button key={l.id} className={`chip ${lane === l.id ? "active" : ""}`} onClick={() => setLane(l.id)}>
                {l.label} ({l.id === "all" ? drafts.length : drafts.filter((d) => laneOf(d) === l.id).length})
              </button>
            ))}
          </div>

          {filteredDrafts.length === 0 ? (
            <div className="empty-state">لا توجد مسودات في هذا القسم.</div>
          ) : (
            <div className="stack">
              {filteredDrafts.map((d) => {
                const draftPath = d.path || d.rel_path;
                const val = draftEdits[draftPath] ?? d.body ?? "";
                return (
                  <div key={draftPath} className="card stack" style={{ gap: 10 }}>
                    <div className="row-between">
                      <div>
                        <strong style={{ fontSize: "0.96rem" }}>{d.title}</strong>
                        <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 2 }}>
                          {d.platform} • {d.type || "post"} • {d.date}
                        </div>
                      </div>
                      <span
                        className={`badge ${
                          d.status === "posted"
                            ? "badge-green"
                            : d.status === "approved"
                              ? "badge-cyan"
                              : d.status === "discarded"
                                ? "badge-rose"
                                : "badge-amber"
                        }`}
                      >
                        {d.status || "pending"}
                      </span>
                    </div>

                    <textarea
                      className="textarea"
                      rows={5}
                      value={val}
                      onChange={(e) => setDraftEdits((p) => ({ ...p, [draftPath]: e.target.value }))}
                    />

                    <div className="row-between">
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <button className="btn btn-sm" onClick={() => rewriteDraft(d, "اجعلها أقصر وأوضح بلهجة مصرية مهنية طبيعية بدون أي كليشيهات ذكاء اصطناعي")}>
                          <Sparkles size={13} /> تحسين بالـ AI
                        </button>
                        <button className="btn btn-sm" onClick={() => copy(val)}>
                          <Copy size={13} /> نسخ
                        </button>
                      </div>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <button className="btn btn-sm" onClick={() => saveDraft(d)}>
                          <Save size={13} /> حفظ
                        </button>
                        <button className="btn btn-sm btn-success" onClick={() => saveDraft(d, "approved")}>
                          <CheckCircle2 size={13} /> اعتماد
                        </button>
                        <button className="btn btn-sm btn-primary" onClick={() => saveDraft(d, "posted")}>
                          <Send size={13} /> تم النشر
                        </button>
                        <button className="btn btn-sm btn-danger" onClick={() => saveDraft(d, "discarded")}>
                          <Trash2 size={13} /> تجاهل
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {currentTab === "playbooks" && (
        <div className="stack">
          <form className="card row-between" onSubmit={generatePlaybook}>
            <input
              className="input"
              style={{ flex: 1, minWidth: 220 }}
              placeholder="اكتب فكرة مشروع أو مقارنة لتوليد Blueprint جديد (مثال: Local EmbeddingGemma RAG)..."
              value={pbIdea}
              onChange={(e) => setPbIdea(e.target.value)}
            />
            <select className="select" value={pbType} onChange={(e) => setPbType(e.target.value)}>
              <option value="project">مشروع عملي</option>
              <option value="comparison">مقارنة معمارية</option>
              <option value="playbook">دليل خطوات</option>
            </select>
            <button className="btn btn-primary" type="submit" disabled={pbBusy}>
              <Plus size={14} /> {pbBusy ? "جاري التوليد..." : "توليد بالـ AI"}
            </button>
          </form>

          {playbooks.length === 0 ? (
            <div className="empty-state">مختبر المشاريع فارغ حاليًا.</div>
          ) : (
            <div className="grid-2">
              {playbooks.map((pb) => {
                const lines = String(pb.body || "").split(/\r?\n/);
                let taskCounter = 0;
                const tasks = [];
                lines.forEach((ln) => {
                  const m = ln.match(/^\s*[-*]\s+\[([ xX])\]\s+(.*)$/);
                  if (m) tasks.push({ idx: taskCounter++, done: m[1].toLowerCase() === "x", text: m[2] });
                });
                const doneCount = tasks.filter((t) => t.done).length;
                const pct = tasks.length ? Math.round((doneCount / tasks.length) * 100) : 0;

                return (
                  <div key={pb.rel_path} className="card stack" style={{ gap: 10 }}>
                    <div className="row-between">
                      <strong style={{ fontSize: "0.95rem" }}>{pb.title}</strong>
                      <span className="badge badge-cyan">{pb.type || "playbook"}</span>
                    </div>
                    {tasks.length > 0 && (
                      <div>
                        <div className="row-between" style={{ fontSize: "0.75rem", color: "var(--muted)", marginBottom: 4 }}>
                          <span>التقدم</span>
                          <span>{doneCount} / {tasks.length} ({pct}%)</span>
                        </div>
                        <div className="progress-track">
                          <div className="progress-fill" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    )}
                    <div className="stack" style={{ gap: 6 }}>
                      {tasks.map((t) => (
                        <label
                          key={t.idx}
                          style={{
                            display: "flex",
                            alignItems: "flex-start",
                            gap: 8,
                            fontSize: "0.84rem",
                            color: t.done ? "var(--muted)" : "var(--text-secondary)",
                            textDecoration: t.done ? "line-through" : "none",
                            cursor: "pointer",
                          }}
                        >
                          <input
                            type="checkbox"
                            checked={t.done}
                            onChange={(e) => togglePlaybookTask(pb, t.idx, e.target.checked)}
                            style={{ marginTop: 4 }}
                          />
                          <span>{t.text}</span>
                        </label>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {currentTab === "carousel" && (
        <div className="stack">
          <form className="card row-between" onSubmit={generateCarousel}>
            <input
              className="input"
              style={{ flex: 1, minWidth: 220 }}
              placeholder="اكتب موضوع الـ Carousel لتوليد شرائح حقيقية بالـ AI..."
              value={carTopic}
              onChange={(e) => setCarTopic(e.target.value)}
            />
            <select className="select" value={carTheme} onChange={(e) => setCarTheme(e.target.value)}>
              <option value="midnight">Midnight</option>
              <option value="clinical">Clinical Clean</option>
              <option value="emerald">Emerald AI</option>
              <option value="slate">Slate Pro</option>
            </select>
            <button className="btn btn-primary" type="submit" disabled={carBusy}>
              <Sparkles size={14} /> {carBusy ? "جاري التوليد..." : "توليد شرائح"}
            </button>
            {carSlides.length > 0 && (
              <button type="button" className="btn btn-success" onClick={saveCarouselDesign}>
                <Save size={14} /> حفظ التصميم
              </button>
            )}
          </form>

          {carSlides.length === 0 ? (
            <div className="empty-state">
              {carousels.length > 0
                ? `لديك ${carousels.length} تصاميم محفوظة في مكتبتك.`
                : "اكتب موضوعًا أعلاه لتوليد شرائح Carousel حقيقية (بدون أي شرائح تجريبية وهمية)."}
            </div>
          ) : (
            <div className="grid-3">
              {carSlides.map((sl, i) => (
                <div
                  key={i}
                  className="card stack"
                  style={{
                    minHeight: 210,
                    background:
                      carTheme === "clinical"
                        ? "#f8fafc"
                        : carTheme === "emerald"
                          ? "linear-gradient(145deg,#064e3b,#0f172a)"
                          : "linear-gradient(145deg,#1e1b4b,#0f172a)",
                    color: carTheme === "clinical" ? "#0f172a" : "#eef2ff",
                  }}
                >
                  <span className="badge badge-cyan" style={{ width: "fit-content" }}>Slide {i + 1}</span>
                  <h4 style={{ margin: 0 }}>{sl.title || sl.heading || `شريحة ${i + 1}`}</h4>
                  <p style={{ margin: 0, fontSize: "0.86rem", lineHeight: 1.65 }}>
                    {sl.body || sl.content || sl.text || ""}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
