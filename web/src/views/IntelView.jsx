import React, { useMemo, useState } from "react";
import {
  Flame,
  BookOpen,
  Star,
  Check,
  CheckCheck,
  ArrowUpRight,
  BookmarkPlus,
  FileText,
  Calendar,
  Brain,
  GraduationCap,
  Download,
  Copy,
  Loader2,
  Link2,
  Sparkles,
  Trash2,
  FolderKanban,
  Pin,
  ArchiveRestore,
} from "lucide-react";
import { apiPost } from "../api";
import MdBlock from "../components/MdBlock";
import DossiersTab from "../components/DossiersTab";
import { scoreItem } from "../utils/signalScore";

const QUICK_TOPICS = ["FHIR", "SNOMED", "AI Agents", "LangGraph", "Clinical AI", "Guardrails", "RAG", "MCP"];

const DOMAIN_LABELS = {
  all: "كل المجالات",
  "ai-agents": "AI Agents",
  "research-nursing": "Clinical & Research",
  automation: "Automation",
};

export default function IntelView({ data, subTab, setSubTab, onRefresh, onNotify, todayIso, onLogActivity }) {
  const [sourceFilter, setSourceFilter] = useState("all");
  const [domainFilter, setDomainFilter] = useState("all");
  const [dateFilter, setDateFilter] = useState("all");
  const [readFilter, setReadFilter] = useState("unread");
  const [topicChip, setTopicChip] = useState("");
  const [searchQ, setSearchQ] = useState("");
  const [sortBy, setSortBy] = useState("score");
  const [expanded, setExpanded] = useState({});
  const [citeState, setCiteState] = useState({});

  // URL & Post Analyzer state
  const [anaUrl, setAnaUrl] = useState("");
  const [anaPlatform, setAnaPlatform] = useState("auto");
  const [anaRawText, setAnaRawText] = useState("");
  const [anaBusy, setAnaBusy] = useState(false);
  const [anaError, setAnaError] = useState("");
  const [anaResult, setAnaResult] = useState(null);
  const [showRawTranscript, setShowRawTranscript] = useState(false);
  const [anaHistory, setAnaHistory] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("cc_url_reviews") || "[]");
    } catch (_e) {
      return [];
    }
  });

  const currentTab = subTab || "feed";
  const items = data?.atomic_items || [];

  const filteredItems = useMemo(() => {
    return items.filter((it) => {
      if (sourceFilter !== "all" && (it.platform || "").toLowerCase() !== sourceFilter) return false;
      if (domainFilter !== "all") {
        const doms = [it.pillar_id, it.domain, ...(it.domains || []), ...(it.secondary_pillars || [])].map((x) => String(x || "").toLowerCase());
        if (!doms.includes(domainFilter)) return false;
      }
      if (dateFilter === "today" && todayIso && it.date !== todayIso) return false;
      if (dateFilter === "7d" && todayIso && it.date) {
        const diffDays = (new Date(todayIso) - new Date(it.date)) / (1000 * 60 * 60 * 24);
        if (diffDays > 7) return false;
      }
      if (readFilter === "unread" && (it.read || it.auto_archived)) return false;
      if (readFilter === "archived" && !it.auto_archived) return false;
      if (readFilter === "starred" && !it.starred) return false;
      const summaryText = it.summary_md || it.summary || "";
      const deepText = it.deep_md || it.deep || "";
      if (topicChip) {
        const hay = `${it.title || ""} ${summaryText} ${deepText} ${(it.domains || []).join(" ")} ${(it.matched_terms || []).join(" ")}`.toLowerCase();
        if (!hay.includes(topicChip.toLowerCase())) return false;
      }
      if (searchQ.trim()) {
        const hay = `${it.title || ""} ${summaryText} ${deepText} ${it.digest_title || ""} ${it.url || ""} ${it.pillar_label || ""}`.toLowerCase();
        if (!hay.includes(searchQ.trim().toLowerCase())) return false;
      }
      return true;
    }).map((it) => ({ ...it, _signal: it.signal_score !== undefined ? { score: it.signal_score, reasons: it.signal_reasons || [] } : scoreItem(it, todayIso) }))
      .sort((a, b) => {
        if (sortBy === "date") return String(b.date || "").localeCompare(String(a.date || ""));
        return b._signal.score - a._signal.score;
      });
  }, [items, sourceFilter, domainFilter, dateFilter, readFilter, topicChip, searchQ, todayIso, sortBy]);

  const sourceCounts = useMemo(() => {
    const map = { all: items.length };
    items.forEach((it) => {
      const k = (it.platform || "other").toLowerCase();
      map[k] = (map[k] || 0) + 1;
    });
    return map;
  }, [items]);

  async function toggleState(item, patch) {
    try {
      await apiPost("/api/items/state", { id: item.id, ...patch });
      if (onLogActivity) {
        const label =
          patch.read !== undefined
            ? patch.read
              ? "تعليم كمقروء"
              : "إعادة كغير مقروء"
            : patch.starred
              ? "تمييز بنجمة"
              : "إزالة النجمة";
        onLogActivity("feed", `${label}: ${item.title || item.id}`);
      }
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function bulkMarkRead() {
    const ids = filteredItems.filter((i) => !i.read).map((i) => i.id);
    if (!ids.length) return;
    try {
      await apiPost("/api/items/bulk_read", { ids, read: true });
      onLogActivity?.("feed", `تعليم ${ids.length} بطاقة كمقروءة`);
      onNotify(`✅ تم تعليم ${ids.length} بطاقة كمقروءة.`);
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function promoteItem(item, dest) {
    try {
      const res = await apiPost("/api/items/promote", {
        dest,
        title: item.title || "",
        summary: item.summary_md || item.summary || "",
        deep: item.deep_md || item.deep || "",
        url: item.url || "",
        platform: item.platform || "x",
        domain: item.domain || "research-nursing",
      });
      onLogActivity?.("promote", `ترقية إلى ${dest}: ${item.title || item.id}`);
      onNotify(res.message || `✅ تمت الترقية إلى ${dest}.`);
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function lookupCitation(item) {
    const ids = item.research_ids || {};
    const q = ids.doi || ids.pmid || ids.arxiv || item.title || item.url || "";
    if (!q) return;
    setCiteState((p) => ({ ...p, [item.id]: { loading: true } }));
    try {
      const res = await apiPost("/api/academic/cite", { query: q });
      setCiteState((p) => ({ ...p, [item.id]: { loading: false, data: res.citation || res } }));
      onLogActivity?.("citation", `استخراج توثيق APA 7th: ${item.title || q}`);
    } catch (err) {
      setCiteState((p) => ({ ...p, [item.id]: { loading: false, error: err.message } }));
      onNotify("⚠️ تعذر استخراج التوثيق: " + err.message);
    }
  }

  async function downloadPdf(item, pdfUrl) {
    onNotify("📥 جاري تحميل ملف الـ PDF...");
    try {
      const res = await apiPost("/api/academic/download_pdf", { pdf_url: pdfUrl, title: item.title || "paper" });
      onLogActivity?.("pdf", `تحميل PDF: ${item.title || "paper"}`);
      onNotify(res.message || "✅ تم تحميل الـ PDF بنجاح.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ تحميل PDF: " + err.message);
    }
  }

  async function runUrlAnalysis(e) {
    e.preventDefault();
    if (!anaUrl.trim() && !anaRawText.trim()) {
      onNotify("⚠️ أدخل رابط المنشور أو الصق نصه والتعليقات.");
      return;
    }
    setAnaBusy(true);
    setAnaError("");
    try {
      const res = await apiPost("/api/ai/summarize_url", {
        url: anaUrl.trim(),
        raw_text: anaRawText.trim(),
        platform: anaPlatform,
      });
      if (!res.ok) {
        setAnaError(res.error || "تعذر تحليل الرابط.");
        if (res.needs_paste) onNotify("⚠️ انسخ نص المنشور والتعليقات بالأسفل ثم أعد المحاولة.");
        return;
      }
      setAnaResult(res);
      const entry = {
        id: `${Date.now()}`,
        date: todayIso,
        title: res.title || anaUrl.trim() || "مراجعة منشور",
        url: res.url || anaUrl.trim(),
        platform: res.platform || "web",
        analysis: res.analysis || res.summary || "",
      };
      setAnaHistory((prev) => {
        const next = [entry, ...prev].slice(0, 20);
        try {
          localStorage.setItem("cc_url_reviews", JSON.stringify(next));
        } catch (_e) {}
        return next;
      });
      onLogActivity?.("analyze", `مراجعة رابط/منشور: ${entry.title}`, entry.platform);
      onNotify("✅ اكتملت مراجعة المنشور والأفكار والتعليقات.");
    } catch (err) {
      setAnaError(err.message);
      onNotify("⚠️ خطأ التحليل: " + err.message);
    } finally {
      setAnaBusy(false);
    }
  }

  async function promoteAnalysis(item, dest) {
    try {
      const res = await apiPost("/api/items/promote", {
        dest,
        title: item.title || "مراجعة منشور",
        summary: (item.analysis || item.summary || "").slice(0, 600),
        deep: item.analysis || item.summary || "",
        url: item.url || "",
        platform: item.platform || "web",
        domain: "ai-agents",
      });
      onLogActivity?.("promote", `تحويل مراجعة رابط إلى ${dest}: ${item.title || ""}`);
      onNotify(res.message || `✅ تم التحويل إلى ${dest}.`);
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  function resetFilters() {
    setTopicChip("");
    setSourceFilter("all");
    setDomainFilter("all");
    setDateFilter("all");
    setSearchQ("");
    setReadFilter("all");
  }

  const hasFilters =
    topicChip || sourceFilter !== "all" || domainFilter !== "all" || dateFilter !== "all" || searchQ || readFilter !== "unread";

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">🔥 الاستخبارات والمعرفة</h1>
          <p className="page-sub">
            الخلاصة الذكية ببطاقات الطبقتين (الملخص السريع + التقرير العميق)، التقارير الكاملة، الرادار الأسبوعي، وقاعدة المعرفة.
          </p>
        </div>
        {currentTab === "feed" && (
          <button className="btn btn-sm" onClick={bulkMarkRead}>
            <CheckCheck size={14} /> تعليم المعروض كمقروء ({filteredItems.filter((i) => !i.read).length})
          </button>
        )}
      </div>

      <div className="subtabs">
        <button className={`subtab ${currentTab === "feed" ? "active" : ""}`} onClick={() => setSubTab("feed")}>
          <Flame size={14} /> الخلاصة الذكية ({items.filter((i) => !i.read && !i.auto_archived).length})
        </button>
        <button className={`subtab ${currentTab === "dossiers" ? "active" : ""}`} onClick={() => setSubTab("dossiers")}>
          <FolderKanban size={14} /> ملفات المواضيع ({(data?.dossiers || []).length})
        </button>
        <button className={`subtab ${currentTab === "digests" ? "active" : ""}`} onClick={() => setSubTab("digests")}>
          <FileText size={14} /> التقارير ({(data?.digests || []).length})
        </button>
        <button className={`subtab ${currentTab === "weekly" ? "active" : ""}`} onClick={() => setSubTab("weekly")}>
          <Calendar size={14} /> الرادار ({(data?.weekly || []).length})
        </button>
        <button className={`subtab ${currentTab === "knowledge" ? "active" : ""}`} onClick={() => setSubTab("knowledge")}>
          <Brain size={14} /> المعرفة ({(data?.knowledge || []).length})
        </button>
        <button className={`subtab ${currentTab === "analyze" ? "active" : ""}`} onClick={() => setSubTab("analyze")}>
          <Link2 size={14} /> مراجعة رابط
        </button>
      </div>

      {currentTab === "feed" && (
        <>
          <div className="card stack" style={{ gap: 10 }}>
            <div className="row-between">
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {Object.entries(sourceCounts).map(([src, cnt]) => (
                  <button
                    key={src}
                    className={`chip ${sourceFilter === src ? "active" : ""}`}
                    onClick={() => setSourceFilter(src)}
                  >
                    {src === "all" ? "الكل" : src} ({cnt})
                  </button>
                ))}
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <select className="select" value={dateFilter} onChange={(e) => setDateFilter(e.target.value)}>
                  <option value="all">كل التواريخ</option>
                  <option value="today">اليوم فقط ({todayIso})</option>
                  <option value="7d">آخر 7 أيام</option>
                </select>
                <select className="select" value={domainFilter} onChange={(e) => setDomainFilter(e.target.value)}>
                  <option value="all">كل الأعمدة والمجالات</option>
                  {(data?.pillars || []).map((p) => (
                    <option key={p.id} value={p.id}>{p.icon} {p.short}</option>
                  ))}
                  {Object.entries(DOMAIN_LABELS).filter(([k]) => k !== "all").map(([k, lbl]) => (
                    <option key={k} value={k}>{lbl}</option>
                  ))}
                </select>
                <select className="select" value={readFilter} onChange={(e) => setReadFilter(e.target.value)}>
                  <option value="unread">النشطة غير المقروءة</option>
                  <option value="starred">مميزة بنجمة ⭐</option>
                  <option value="archived">📦 الأرشيف التلقائي ({items.filter((i) => i.auto_archived).length})</option>
                  <option value="all">الكل ({items.length})</option>
                </select>
                <select className="select" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
                  <option value="score">الأعلى قيمة (Signal)</option>
                  <option value="date">الأحدث تاريخًا</option>
                </select>
                <input
                  className="input"
                  style={{ width: 190 }}
                  placeholder="بحث في الملخصات..."
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                />
              </div>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <span style={{ fontSize: "0.75rem", color: "var(--muted)" }}>مواضيع سريعة:</span>
              {QUICK_TOPICS.map((t) => (
                <button
                  key={t}
                  className={`chip ${topicChip === t ? "active" : ""}`}
                  onClick={() => setTopicChip(topicChip === t ? "" : t)}
                >
                  # {t}
                </button>
              ))}
              {hasFilters && (
                <button className="btn btn-sm" onClick={resetFilters}>
                  إعادة ضبط
                </button>
              )}
            </div>
          </div>

          <div style={{ fontSize: "0.8rem", color: "var(--muted)" }}>
            عرض {Math.min(filteredItems.length, 60)} من أصل {filteredItems.length} بطاقة مطابقة.
          </div>

          {filteredItems.length === 0 ? (
            <div className="empty-state">لا توجد بطاقات مطابقة للفلاتر الحالية.</div>
          ) : (
            <div className="grid-2">
              {filteredItems.slice(0, 60).map((it) => {
                const isOpen = !!expanded[it.id];
                const summaryMd = it.summary_md || it.summary || "";
                const deepMd = it.deep_md || it.deep || "";
                const isResearch = !!it.is_research || Object.keys(it.research_ids || {}).length > 0;
                const cite = citeState[it.id];
                const apaText = cite?.data?.apa7 || cite?.data?.apa || "";
                const pdfUrl = cite?.data?.pdf_url || cite?.data?.open_access_pdf || "";

                return (
                  <div key={it.id} className="card stack" style={{ gap: 10, opacity: it.read ? 0.72 : 1 }}>
                    <div className="row-between">
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        {it._signal && (
                          <span className={`badge ${it._signal.score >= 55 ? "badge-green" : "badge-amber"}`}>
                            🔥 {it._signal.score}
                            {it.adaptive_delta ? ` (${it.adaptive_delta > 0 ? "+" : ""}${it.adaptive_delta})` : ""}
                          </span>
                        )}
                        {it.adaptive_reasons && it.adaptive_reasons.length > 0 && (
                          <span className="badge" title="سبب الترتيب التكيّفي" style={{ fontSize: "0.7rem" }}>
                            🧠 {it.adaptive_reasons[0]}
                          </span>
                        )}
                        <span className="badge badge-cyan">{it.platform || "intel"}</span>
                        {it.domain && <span className="badge badge-accent">{DOMAIN_LABELS[it.domain] || it.domain}</span>}
                        <span className="badge">{it.date}</span>
                        {isResearch && <span className="badge badge-green">بحث علمي</span>}
                      </div>
                      <div style={{ display: "flex", gap: 4 }}>
                        <button
                          className="btn btn-sm"
                          onClick={() => toggleState(it, { starred: !it.starred })}
                          title="تمييز بنجمة"
                        >
                          <Star
                            size={14}
                            fill={it.starred ? "var(--amber)" : "none"}
                            color={it.starred ? "var(--amber)" : "currentColor"}
                          />
                        </button>
                        <button
                          className="btn btn-sm"
                          onClick={() => toggleState(it, { read: !it.read })}
                          title={it.read ? "تعليم كغير مقروء" : "تعليم كمقروء"}
                        >
                          <Check size={14} color={it.read ? "var(--green)" : "currentColor"} />
                        </button>
                      </div>
                    </div>

                    <div style={{ fontWeight: 700, fontSize: "0.98rem", lineHeight: 1.45 }}>{it.title}</div>

                    {it.digest_title && (
                      <div style={{ fontSize: "0.74rem", color: "var(--muted)" }}>
                        من تقرير: {it.digest_title}
                      </div>
                    )}

                    {/* Layer 1: Always-visible clear summary */}
                    {summaryMd && (
                      <div
                        style={{
                          padding: "10px 12px",
                          borderRadius: 10,
                          background: "rgba(99, 102, 241, 0.06)",
                          border: "1px solid var(--border)",
                        }}
                      >
                        <MdBlock text={summaryMd} />
                      </div>
                    )}

                    {/* Layer 2: Expandable deep technical/scientific report */}
                    {deepMd && (
                      <div>
                        <button
                          className="btn btn-sm"
                          onClick={() => setExpanded((p) => ({ ...p, [it.id]: !isOpen }))}
                        >
                          <BookOpen size={13} /> {isOpen ? "إخفاء التفاصيل العميقة" : "📖 عرض التقرير العميق"}
                        </button>
                        {isOpen && (
                          <div
                            style={{
                              marginTop: 8,
                              padding: 12,
                              borderRadius: 10,
                              background: "var(--bg-elevated)",
                              border: "1px solid var(--border-strong)",
                            }}
                          >
                            <MdBlock text={deepMd} />
                          </div>
                        )}
                      </div>
                    )}

                    {/* Academic APA 7th citation result */}
                    {cite?.loading && (
                      <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.8rem", color: "var(--muted)" }}>
                        <Loader2 size={14} className="spin" /> جاري استخراج التوثيق العلمي APA 7th...
                      </div>
                    )}
                    {cite?.data && (
                      <div
                        style={{
                          padding: 10,
                          borderRadius: 10,
                          background: "var(--green-soft)",
                          border: "1px solid rgba(16, 185, 129, 0.3)",
                          fontSize: "0.8rem",
                          lineHeight: 1.6,
                        }}
                      >
                        <div style={{ fontWeight: 700, marginBottom: 4 }}>📚 APA 7th Reference</div>
                        <div style={{ direction: "ltr", textAlign: "left" }}>{apaText || JSON.stringify(cite.data)}</div>
                        <div style={{ display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" }}>
                          {apaText && (
                            <button
                              className="btn btn-sm"
                              onClick={() => {
                                navigator.clipboard?.writeText(apaText);
                                onNotify("📋 تم نسخ مرجع APA 7th.");
                              }}
                            >
                              <Copy size={12} /> نسخ المرجع
                            </button>
                          )}
                          {pdfUrl && (
                            <button className="btn btn-sm btn-success" onClick={() => downloadPdf(it, pdfUrl)}>
                              <Download size={12} /> تحميل PDF
                            </button>
                          )}
                        </div>
                      </div>
                    )}

                    <div className="row-between" style={{ paddingTop: 8, borderTop: "1px solid var(--border)" }}>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <button className="btn btn-sm" onClick={() => promoteItem(it, "knowledge")}>
                          <BookmarkPlus size={13} /> للمعرفة
                        </button>
                        <button className="btn btn-sm" onClick={() => promoteItem(it, "draft")}>
                          لمسودة
                        </button>
                        <button
                          className={`btn btn-sm ${it.pinned ? "btn-primary" : ""}`}
                          title="تثبيت البطاقة ومنع أرشفتها تلقائيًا"
                          onClick={() => toggleState(it, { pinned: !it.pinned })}
                        >
                          <Pin size={13} /> {it.pinned ? "مثبّت" : "تثبيت"}
                        </button>
                        {!it.dismissed && (
                          <button
                            className="btn btn-sm"
                            title="غير مهم — يدرّب المساعد على تقليل المواضيع المشابهة"
                            onClick={async () => {
                              try {
                                await apiPost("/api/ranker/feedback", {
                                  item_id: it.id,
                                  action: "dismiss",
                                  pillar_id: it.pillar_id || "",
                                  platform: it.platform || "",
                                  terms: it.matched_terms || [],
                                  title: it.title || "",
                                });
                                onLogActivity?.("ranker", `استبعاد (تعلّم تكيّفي): ${it.title || it.id}`);
                                onNotify("🧠 تم الاستبعاد وتحديث ذوق المساعد الذكي.");
                                onRefresh();
                              } catch (err) {
                                onNotify("⚠️ خطأ: " + err.message);
                              }
                            }}
                          >
                            👎 غير مهم
                          </button>
                        )}
                        {it.auto_archived && (
                          <button
                            className="btn btn-sm btn-success"
                            onClick={() => toggleState(it, { unarchived: true })}
                          >
                            <ArchiveRestore size={13} /> استرجاع من الأرشيف
                          </button>
                        )}
                        {it.cluster_size > 1 && (
                          <button
                            className="btn btn-sm"
                            onClick={() => setSubTab("dossiers")}
                          >
                            <FolderKanban size={13} /> +{it.cluster_size - 1} مرتبط
                          </button>
                        )}
                        {isResearch && (
                          <button className="btn btn-sm btn-success" onClick={() => lookupCitation(it)}>
                            <GraduationCap size={13} /> APA 7th & PDF
                          </button>
                        )}
                      </div>
                      {it.url && (
                        <a href={it.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm">
                          المصدر <ArrowUpRight size={13} />
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      {currentTab === "dossiers" && (
        <DossiersTab
          pillars={data?.pillars || []}
          dossiers={data?.dossiers || []}
          archivePolicy={data?.archive_policy || {}}
          onRefresh={onRefresh}
          onNotify={onNotify}
          onLogActivity={onLogActivity}
        />
      )}
      {currentTab === "digests" && <DocList docs={data?.digests || []} empty="لا توجد تقارير بعد." />}
      {currentTab === "weekly" && <WeeklyRadarList docs={data?.weekly || []} todayIso={todayIso} />}
      {currentTab === "knowledge" && <DocList docs={data?.knowledge || []} empty="قاعدة المعرفة فارغة حاليًا." />}
      {currentTab === "analyze" && (
        <div className="stack" style={{ gap: 16 }}>
          <form className="card stack" onSubmit={runUrlAnalysis} style={{ gap: 12 }}>
            <div>
              <h3 className="card-title" style={{ margin: 0 }}>
                <Link2 size={17} color="var(--cyan)" /> مراجعة رابط منشور (الأفكار + التعليقات + الردود)
              </h3>
              <p style={{ margin: "4px 0 0", fontSize: "0.82rem", color: "var(--muted)" }}>
                ضع رابط مقال أو GitHub أو منشور X / LinkedIn. لو المنصة طلبت تسجيل دخول أو أخفت التعليقات، الصق النص في الخانة الاختيارية بالأسفل ليتم تحليله بدقة بدون أي اختلاق.
              </p>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <input
                className="input"
                style={{ flex: 1, minWidth: 240, direction: "ltr", textAlign: "left" }}
                placeholder="https://x.com/... أو https://www.linkedin.com/... أو رابط مقال"
                value={anaUrl}
                onChange={(e) => setAnaUrl(e.target.value)}
              />
              <select className="select" value={anaPlatform} onChange={(e) => setAnaPlatform(e.target.value)}>
                <option value="auto">كشف تلقائي</option>
                <option value="youtube_shorts">YouTube / Shorts</option>
                <option value="facebook_reel">Facebook Reel</option>
                <option value="instagram_reel">Instagram Reel</option>
                <option value="x">X (Twitter)</option>
                <option value="linkedin">LinkedIn</option>
                <option value="web">مقال / بحث / GitHub</option>
              </select>
              <button className="btn btn-primary" type="submit" disabled={anaBusy}>
                {anaBusy ? <Loader2 size={14} className="spin" /> : <Sparkles size={14} />}
                {anaBusy ? "جاري المراجعة..." : "راجع المنشور والتعليقات"}
              </button>
            </div>
            <textarea
              className="textarea"
              rows={5}
              placeholder="(اختياري — مهم لـ X و LinkedIn): الصق هنا نص المنشور والتعليقات والردود عشان النظام يحلل نقاط الاتفاق والاعتراضات والأسئلة بدقة..."
              value={anaRawText}
              onChange={(e) => setAnaRawText(e.target.value)}
            />
            {anaError && (
              <div style={{ padding: 10, borderRadius: 10, background: "var(--amber-soft)", border: "1px solid rgba(245,158,11,0.35)", fontSize: "0.84rem" }}>
                ⚠️ {anaError}
              </div>
            )}
          </form>

          {anaResult && (
            <div className="card stack" style={{ borderColor: "var(--cyan)" }}>
              <div className="row-between">
                <div>
                  <strong style={{ fontSize: "1rem" }}>{anaResult.title}</strong>
                  <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 4, display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                    <span className="badge badge-cyan">{anaResult.media_type === "reel" ? "🎬 Reel / Video" : anaResult.platform}</span>
                    {anaResult.duration_label && <span className="badge">⏱ {anaResult.duration_label}</span>}
                    {anaResult.transcript_source && (
                      <span className="badge badge-accent">
                        {anaResult.transcript_source === "captions"
                          ? "ترجمة تلقائية"
                          : anaResult.transcript_source === "gemini_audio"
                            ? "تفريغ صوتي Gemini"
                            : anaResult.transcript_source === "description_only"
                              ? "الوصف فقط"
                              : anaResult.source_mode === "pasted"
                                ? "نص ملصق"
                                : "سحب مباشر"}
                      </span>
                    )}
                    {typeof anaResult.comment_count === "number" && anaResult.media_type === "reel" && (
                      <span className="badge">💬 {anaResult.comment_count} تعليق</span>
                    )}
                  </div>
                </div>
                {anaResult.url && (
                  <a href={anaResult.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm">
                    فتح المصدر <ArrowUpRight size={13} />
                  </a>
                )}
              </div>
              <div style={{ padding: 12, borderRadius: 12, background: "var(--bg-elevated)", border: "1px solid var(--border)" }}>
                <MdBlock text={anaResult.analysis || anaResult.summary || ""} />
              </div>
              {(anaResult.raw_transcript || anaResult.raw_comments) && (
                <div>
                  <button
                    className="btn btn-sm"
                    onClick={() => setShowRawTranscript((v) => !v)}
                  >
                    <BookOpen size={13} /> {showRawTranscript ? "إخفاء النص المفرّغ والتعليقات" : "عرض النص المفرّغ (Transcript) والتعليقات المسحوبة"}
                  </button>
                  {showRawTranscript && (
                    <div
                      style={{
                        marginTop: 8,
                        padding: 12,
                        borderRadius: 10,
                        background: "var(--bg)",
                        border: "1px solid var(--border)",
                        fontSize: "0.8rem",
                        maxHeight: 280,
                        overflowY: "auto",
                      }}
                    >
                      {anaResult.raw_transcript && (
                        <div style={{ marginBottom: 10 }}>
                          <strong>Transcript:</strong>
                          <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", margin: "4px 0 0" }}>{anaResult.raw_transcript}</pre>
                        </div>
                      )}
                      {anaResult.raw_comments && (
                        <div>
                          <strong>Comments:</strong>
                          <MdBlock text={anaResult.raw_comments} />
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
              <div className="row-between">
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <button className="btn btn-sm" onClick={() => promoteAnalysis(anaResult, "knowledge")}>
                    <BookmarkPlus size={13} /> للمعرفة
                  </button>
                  <button className="btn btn-sm btn-primary" onClick={() => promoteAnalysis(anaResult, "draft")}>
                    لمسودة
                  </button>
                  <button className="btn btn-sm" onClick={() => promoteAnalysis(anaResult, "playbook")}>
                    Action Lab
                  </button>
                </div>
                <button
                  className="btn btn-sm"
                  onClick={() => {
                    navigator.clipboard?.writeText(anaResult.analysis || anaResult.summary || "");
                    onNotify("📋 تم نسخ التقرير.");
                  }}
                >
                  <Copy size={13} /> نسخ التحليل
                </button>
              </div>
            </div>
          )}

          {anaHistory.length > 0 && (
            <div className="card stack" style={{ gap: 8 }}>
              <div className="row-between">
                <h3 className="card-title" style={{ margin: 0 }}>سجل المراجعات السابقة ({anaHistory.length})</h3>
                <button
                  className="btn btn-sm btn-danger"
                  onClick={() => {
                    setAnaHistory([]);
                    localStorage.removeItem("cc_url_reviews");
                  }}
                >
                  <Trash2 size={12} /> مسح السجل
                </button>
              </div>
              {anaHistory.map((h) => (
                <div
                  key={h.id}
                  className="row-between"
                  style={{ padding: "8px 12px", borderRadius: 10, background: "var(--bg-elevated)", cursor: "pointer" }}
                  onClick={() => setAnaResult({ ...h, source_mode: "history" })}
                >
                  <span style={{ fontSize: "0.86rem", fontWeight: 600 }}>{h.title}</span>
                  <div style={{ display: "flex", gap: 6 }}>
                    <span className="badge badge-cyan">{h.platform}</span>
                    <span className="badge">{h.date}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function WeeklyRadarList({ docs, todayIso }) {
  const [openKey, setOpenKey] = useState(() => (docs[0] ? docs[0].path || docs[0].rel_path || docs[0].title : null));
  const [showArchive, setShowArchive] = useState(false);

  if (!docs.length) return <div className="empty-state">لا توجد ملخصات أسبوعية بعد.</div>;

  function isArchived(doc) {
    if (String(doc.status || "").toLowerCase() === "archived") return true;
    if (!doc.date || !todayIso) return false;
    const diffMs = new Date(todayIso) - new Date(doc.date);
    return diffMs > 7 * 24 * 60 * 60 * 1000;
  }

  const activeDocs = docs.filter((d) => !isArchived(d));
  const archivedDocs = docs.filter((d) => isArchived(d));

  return (
    <div className="stack">
      <div className="row-between">
        <span style={{ fontSize: "0.86rem", color: "var(--muted)" }}>
          تاريخ اليوم: <strong>{todayIso}</strong> — الأسابيع التي مضى عليها أكثر من 7 أيام تُنقل تلقائيًا إلى الأرشيف.
        </span>
        <span className="badge badge-green">نشط: {activeDocs.length} | مؤرشف: {archivedDocs.length}</span>
      </div>

      {activeDocs.length === 0 ? (
        <div className="empty-state">لا يوجد رادار نشط للأسبوع الحالي.</div>
      ) : (
        activeDocs.map((doc) => {
          const key = doc.path || doc.rel_path || doc.title;
          const isOpen = openKey === key;
          return (
            <div key={key} className="card" style={{ borderColor: "rgba(16, 185, 129, 0.35)" }}>
              <div className="row-between" style={{ cursor: "pointer" }} onClick={() => setOpenKey(isOpen ? null : key)}>
                <div>
                  <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <strong style={{ fontSize: "0.98rem" }}>{doc.title}</strong>
                    <span className="badge badge-green">الأسبوع الحالي ✅</span>
                  </div>
                  <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 3 }}>{doc.date || ""}</div>
                </div>
                <span className="btn btn-sm">{isOpen ? "طي" : "قراءة"}</span>
              </div>
              {isOpen && (
                <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
                  <MdBlock text={doc.body} />
                </div>
              )}
            </div>
          );
        })
      )}

      {archivedDocs.length > 0 && (
        <div className="stack" style={{ marginTop: 8 }}>
          <button className="btn btn-sm" style={{ width: "fit-content" }} onClick={() => setShowArchive((v) => !v)}>
            {showArchive ? "إخفاء الأرشيف" : `🗄️ عرض الأرشيف (${archivedDocs.length} أسابيع سابقة منتهية)`}
          </button>
          {showArchive &&
            archivedDocs.map((doc) => {
              const key = doc.path || doc.rel_path || doc.title;
              const isOpen = openKey === key;
              return (
                <div key={key} className="card" style={{ opacity: 0.78 }}>
                  <div className="row-between" style={{ cursor: "pointer" }} onClick={() => setOpenKey(isOpen ? null : key)}>
                    <div>
                      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                        <strong style={{ fontSize: "0.94rem" }}>{doc.title}</strong>
                        <span className="badge badge-amber">🗄️ مؤرشف (منتهي)</span>
                      </div>
                      <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 3 }}>{doc.date || ""}</div>
                    </div>
                    <span className="btn btn-sm">{isOpen ? "طي" : "استعراض الأرشيف"}</span>
                  </div>
                  {isOpen && (
                    <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
                      <MdBlock text={doc.body} />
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

function DocList({ docs, empty }) {
  const [openKey, setOpenKey] = useState(null);
  if (!docs.length) return <div className="empty-state">{empty}</div>;
  return (
    <div className="stack">
      {docs.map((doc) => {
        const key = doc.path || doc.rel_path || doc.title;
        const isOpen = openKey === key;
        return (
          <div key={key} className="card">
            <div className="row-between" style={{ cursor: "pointer" }} onClick={() => setOpenKey(isOpen ? null : key)}>
              <div>
                <strong style={{ fontSize: "0.96rem" }}>{doc.title}</strong>
                <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 3 }}>
                  {doc.platform ? `${doc.platform} • ` : ""}{doc.date || ""}
                </div>
              </div>
              <span className="btn btn-sm">{isOpen ? "طي" : "قراءة"}</span>
            </div>
            {isOpen && (
              <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
                <MdBlock text={doc.body} />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
