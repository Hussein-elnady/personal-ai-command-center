import React, { useEffect, useState } from "react";
import {
  Zap,
  Inbox,
  CheckCircle2,
  Plus,
  RefreshCw,
  Mail,
  PenSquare,
  FlaskConical,
  Archive,
  Trash2,
  Target,
  BookmarkPlus,
  ArrowUpRight,
  Check,
  Link2,
} from "lucide-react";
import { apiGet, apiPost } from "../api";
import MdBlock from "../components/MdBlock";
import { getTopSignals } from "../utils/signalScore";

export default function TodayView({
  data,
  subTab,
  setSubTab,
  onRefresh,
  onNotify,
  onNavigate,
  syncStatus,
  onSyncNow,
  todayIso,
  activityLog = [],
  onLogActivity,
  onClearActivity,
}) {
  const [decisions, setDecisions] = useState([]);
  const [decSummary, setDecSummary] = useState({ total: 0, open: 0, decided: 0 });
  const [decTitle, setDecTitle] = useState("");
  const [decContext, setDecContext] = useState("");
  const [decPriority, setDecPriority] = useState("medium");
  const [showDecForm, setShowDecForm] = useState(false);

  const stats = data?.stats || {};
  const openInbox = (data?.inbox || []).filter((i) => (i.status || "open") === "open");
  const pendingDrafts = (data?.drafts || []).filter((d) => (d.status || "pending") === "pending");
  const latestDigestDate = (data?.digests && data.digests[0] && data.digests[0].date) || "";
  const syncedToday = !!todayIso && latestDigestDate === todayIso;
  const todayCardsCount = (data?.atomic_items || []).filter((i) => i.date === todayIso).length;
  const topSignals = getTopSignals(data?.atomic_items || [], todayIso, 5);

  async function promoteSignal(item, dest) {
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
      onLogActivity?.("signal", `تحويل إشارة إلى ${dest}: ${item.title || item.id}`);
      onNotify(res.message || `✅ تم التحويل إلى ${dest}.`);
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function markSignalDone(item) {
    try {
      await apiPost("/api/items/state", { id: item.id, read: true });
      onLogActivity?.("signal", `إتمام مراجعة إشارة: ${item.title || item.id}`);
      onNotify("✅ تم تعليم البطاقة كمقروءة — دخلت التالية في Top 5.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function loadDecisions() {
    try {
      const res = await apiGet("/api/decisions");
      setDecisions(res.decisions || []);
      setDecSummary(res.summary || { total: 0, open: 0, decided: 0 });
    } catch (_e) {
      setDecisions([]);
    }
  }

  useEffect(() => {
    loadDecisions();
  }, [data]);

  async function handleCreateDecision(e) {
    e.preventDefault();
    if (!decTitle.trim()) return;
    try {
      await apiPost("/api/decisions/create", {
        title: decTitle.trim(),
        context: decContext.trim(),
        priority: decPriority,
        status: "open",
      });
      setDecTitle("");
      setDecContext("");
      setShowDecForm(false);
      onNotify("✅ تم تسجيل القرار في سجل القرارات.");
      onLogActivity?.("decision", `تسجيل قرار جديد: ${decTitle.trim()}`);
      loadDecisions();
    } catch (err) {
      onNotify("⚠️ تعذر إنشاء القرار: " + err.message);
    }
  }

  async function handleUpdateDecision(dec, status) {
    try {
      await apiPost("/api/decisions/update", {
        path: dec.path || dec.rel_path || dec.id,
        status,
      });
      onNotify("✅ تم تحديث حالة القرار.");
      loadDecisions();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function updateInbox(item, status) {
    try {
      await apiPost("/api/inbox/update", { path: item.path || item.rel_path, status });
      onNotify(status === "done" ? "✅ تم تعليم التنبيه كمُنجز." : "🗄️ تمت أرشفة التنبيه.");
      onLogActivity?.("inbox", `${status === "done" ? "إنجاز" : "أرشفة"} تنبيه: ${item.title}`);
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function syncImap() {
    onNotify("📥 جاري سحب أحدث رسائل Gmail عبر IMAP...");
    try {
      const res = await apiPost("/api/imap/sync", { limit: 12 });
      onNotify(res.message || "تمت مزامنة البريد!");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ IMAP: " + err.message);
    }
  }

  const currentTab = subTab || "overview";

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">
            ⚡ اليوم والقرارات{" "}
            <span className={`badge ${syncedToday ? "badge-green" : "badge-amber"}`} style={{ fontSize: "0.75rem", verticalAlign: "middle" }}>
              {syncedToday ? `محدّث اليوم ✅ (${todayCardsCount} بطاقة)` : `آخر تحديث: ${latestDigestDate || "—"}`}
            </span>
          </h1>
          <p className="page-sub">
            متزامن تلقائيًا مع تاريخ اليوم (<code>{todayIso}</code>) — يراجع التحديثات عند فتح التطبيق أو العودة إلى التبويب.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn" onClick={() => onNavigate("intel", "analyze")}>
            <Link2 size={15} /> مراجعة رابط / ريل
          </button>
          <button className="btn btn-primary" onClick={onSyncNow} disabled={syncStatus?.state === "running"}>
            <RefreshCw size={15} className={syncStatus?.state === "running" ? "spin" : ""} />
            {syncStatus?.state === "running" ? "جاري السحب..." : "سحب LangGraph الآن"}
          </button>
          <button className="btn btn-success" onClick={syncImap}>
            <Mail size={15} /> مزامنة Gmail IMAP
          </button>
        </div>
      </div>

      {syncStatus?.state === "running" && (
        <div className="card" style={{ borderColor: "var(--cyan)" }}>
          <div className="row-between" style={{ marginBottom: 8 }}>
            <strong style={{ color: "var(--cyan)" }}>{syncStatus.agent || "Pipeline Running"}</strong>
            <span className="badge badge-cyan">
              خطوة {syncStatus.step || 1} / {syncStatus.total_steps || 5}
            </span>
          </div>
          <div className="progress-track">
            <div
              className="progress-fill"
              style={{
                width: `${Math.min(100, Math.round(((syncStatus.step || 1) / (syncStatus.total_steps || 5)) * 100))}%`,
              }}
            />
          </div>
          <div style={{ fontSize: "0.8rem", color: "var(--muted)", marginTop: 6 }}>{syncStatus.message}</div>
        </div>
      )}

      <div className="subtabs">
        <button className={`subtab ${currentTab === "overview" ? "active" : ""}`} onClick={() => setSubTab("overview")}>
          <Zap size={14} /> النظرة اليومية
        </button>
        <button className={`subtab ${currentTab === "decisions" ? "active" : ""}`} onClick={() => setSubTab("decisions")}>
          <CheckCircle2 size={14} /> سجل القرارات ({decisions.length})
        </button>
        <button className={`subtab ${currentTab === "inbox" ? "active" : ""}`} onClick={() => setSubTab("inbox")}>
          <Inbox size={14} /> تنبيهات الرسائل ({openInbox.length})
        </button>
        <button className={`subtab ${currentTab === "activity" ? "active" : ""}`} onClick={() => setSubTab("activity")}>
          <Archive size={14} /> سجل الحركات والأرشيف ({activityLog.length})
        </button>
      </div>

      {currentTab === "overview" && (
        <>
          <div className="grid-4">
            <div className="kpi-card" onClick={() => onNavigate("intel", "feed")} style={{ cursor: "pointer" }}>
              <div className="kpi-label"><span>بطاقات نشطة غير مقروءة</span><span className="badge badge-cyan">Feed</span></div>
              <div className="kpi-val">{stats.atomic_unread ?? 0}</div>
              <div className="kpi-meta">{stats.atomic_archived ?? 0} مؤرشف تلقائيًا من أصل {stats.atomic_total ?? 0}</div>
            </div>
            <div className="kpi-card" onClick={() => onNavigate("intel", "dossiers")} style={{ cursor: "pointer" }}>
              <div className="kpi-label"><span>ملفات المواضيع (Dossiers)</span><span className="badge badge-accent">6 أعمدة</span></div>
              <div className="kpi-val">{stats.dossiers ?? 0}</div>
              <div className="kpi-meta">{(data?.editorial_calendar?.slots || []).length} مهام في تقويم الأسبوع</div>
            </div>
            <div className="kpi-card" onClick={() => onNavigate("studio", "drafts")} style={{ cursor: "pointer" }}>
              <div className="kpi-label"><span>مسودات تنتظر المراجعة</span><span className="badge badge-amber">HITL</span></div>
              <div className="kpi-val">{stats.pending_drafts ?? 0}</div>
              <div className="kpi-meta">إجمالي {stats.total_drafts ?? 0} مسودة (لا يُنشر شيء تلقائيًا)</div>
            </div>
            <div className="kpi-card" onClick={() => setSubTab("inbox")} style={{ cursor: "pointer" }}>
              <div className="kpi-label"><span>تنبيهات Inbox مفتوحة</span><span className="badge badge-rose">خاص</span></div>
              <div className="kpi-val">{openInbox.length}</div>
              <div className="kpi-meta">معزولة عن المسودات العامة</div>
            </div>
            <div className="kpi-card" onClick={() => setSubTab("decisions")} style={{ cursor: "pointer" }}>
              <div className="kpi-label"><span>قرارات قيد المتابعة</span><span className="badge badge-accent">Tracker</span></div>
              <div className="kpi-val">{decSummary.open ?? decisions.filter((d) => d.status !== "done").length}</div>
              <div className="kpi-meta">إجمالي {decisions.length} قرار مسجل</div>
            </div>
          </div>

          {(data?.morning_brief?.actions?.length > 0) && (
            <div className="card stack" style={{ gap: 12, borderColor: "var(--cyan)", background: "var(--bg-elevated)" }}>
              <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                <div>
                  <h3 className="card-title" style={{ margin: 0 }}>
                    🤖 ملخص المساعد التنفيذي — اعمل الـ 3 دول النهارده
                  </h3>
                  <p style={{ margin: "3px 0 0", fontSize: "0.78rem", color: "var(--muted)" }}>
                    مُرتّب تلقائيًا حسب ذاكرة التعلّم التكيّفي ({data?.ranking_profile?.total_events || 0} إشارة تقييم).
                  </p>
                </div>
                <button
                  className="btn btn-sm"
                  onClick={async () => {
                    try {
                      const res = await apiPost("/api/brief/send_telegram", {});
                      onNotify(res.message || "✅ تم إرسال الملخص إلى Telegram.");
                    } catch (err) {
                      onNotify("⚠️ تعذر إرسال Telegram: " + err.message);
                    }
                  }}
                >
                  ✈️ إرسال لـ Telegram
                </button>
              </div>
              <div className="grid-3" style={{ gap: 10 }}>
                {data.morning_brief.actions.map((act) => (
                  <div
                    key={act.slot}
                    className="card stack"
                    style={{ gap: 6, padding: 12, justifyContent: "space-between" }}
                  >
                    <div className="stack" style={{ gap: 6 }}>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        <span className="badge badge-cyan">{act.slot}</span>
                        <span className="badge badge-accent">{act.badge}</span>
                      </div>
                      <strong style={{ fontSize: "0.9rem", lineHeight: 1.45 }}>{act.title}</strong>
                      {act.subtitle && <div style={{ fontSize: "0.76rem", color: "var(--muted)" }}>{act.subtitle}</div>}
                      {act.summary && <div style={{ fontSize: "0.78rem", color: "var(--muted)", lineHeight: 1.5 }}>{act.summary}</div>}
                    </div>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <button
                        className="btn btn-sm btn-primary"
                        onClick={() => onNavigate(act.target.section, act.target.tab)}
                      >
                        {act.action_label}
                      </button>
                      {act.url && (
                        <a href={act.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm">
                          <ArrowUpRight size={13} />
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {(data?.proactive_nudges?.length > 0) && (
            <div className="card stack" style={{ gap: 10 }}>
              <div className="row-between">
                <h3 className="card-title" style={{ margin: 0 }}>🔔 تنبيهات استباقية ومتابعات معلّقة</h3>
                <span className="badge badge-amber">{data.proactive_nudges.length} متابعة</span>
              </div>
              <div className="stack" style={{ gap: 8 }}>
                {data.proactive_nudges.map((n) => (
                  <div
                    key={n.id}
                    className="row-between"
                    style={{
                      gap: 10,
                      flexWrap: "wrap",
                      padding: "9px 12px",
                      borderRadius: 10,
                      background: "var(--bg-elevated)",
                      border: `1px solid ${n.severity === "high" ? "rgba(245,158,11,0.45)" : "var(--border)"}`,
                    }}
                  >
                    <div>
                      <strong style={{ fontSize: "0.86rem" }}>
                        {n.icon} {n.title}
                      </strong>
                      <div style={{ fontSize: "0.76rem", color: "var(--muted)", marginTop: 2 }}>{n.detail}</div>
                    </div>
                    <button
                      className="btn btn-sm"
                      onClick={() => onNavigate(n.target.section, n.target.tab)}
                    >
                      {n.action_label}
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {(data?.editorial_calendar?.slots?.length > 0 || (data?.dossiers || []).length > 0) && (
            <div className="card stack" style={{ gap: 10 }}>
              <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                <div>
                  <h3 className="card-title" style={{ margin: 0 }}>
                    📅 خطة الأسبوع ({data?.editorial_calendar?.week_id || data?.editorial_calendar?.week_key}) & ملفات المواضيع
                  </h3>
                  <p style={{ margin: "4px 0 0", fontSize: "0.78rem", color: "var(--muted)" }}>
                    {stats.dossiers ?? (data?.dossiers || []).length} ملف موضوع عبر {(data?.pillars || []).length} أعمدة •{" "}
                    🔥 {stats.dossiers_hot ?? 0} ملف ساخن • 📦 {stats.atomic_archived ?? 0} كارت مؤرشف تلقائيًا
                  </p>
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <button className="btn btn-sm" onClick={() => onNavigate("intel", "dossiers")}>
                    ملفات المواضيع
                  </button>
                  <button className="btn btn-sm btn-primary" onClick={() => onNavigate("studio", "calendar")}>
                    تقويم النشر التفاعلي
                  </button>
                </div>
              </div>
              <div className="grid-3" style={{ gap: 8 }}>
                {(data?.editorial_calendar?.slots || [])
                  .filter((s) => s.status !== "done")
                  .slice(0, 3)
                  .map((s) => (
                    <div
                      key={s.id}
                      onClick={() => onNavigate("studio", "calendar")}
                      style={{
                        cursor: "pointer",
                        padding: "10px 12px",
                        borderRadius: 10,
                        background: "var(--bg-elevated)",
                        border: s.is_today ? "1px solid var(--cyan)" : "1px solid var(--border)",
                        fontSize: "0.8rem",
                      }}
                    >
                      <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 4 }}>
                        <span className="badge badge-accent">{s.day_label}</span>
                        <span className="badge">{s.platform}</span>
                        {s.is_today && <span className="badge badge-cyan">اليوم</span>}
                      </div>
                      <div style={{ fontWeight: 600 }}>{s.label}</div>
                      {s.dossier && (
                        <div style={{ fontSize: "0.73rem", color: "var(--muted)", marginTop: 4 }}>
                          {s.dossier.pillar_icon} {s.dossier.title.slice(0, 56)}
                        </div>
                      )}
                    </div>
                  ))}
              </div>
            </div>
          )}

          <div className="card stack" style={{ gap: 12, borderColor: "rgba(99, 102, 241, 0.35)" }}>
            <div className="row-between">
              <div>
                <h3 className="card-title" style={{ margin: 0 }}>
                  <Target size={18} color="var(--cyan)" /> أهم 5 إشارات اليوم (Signal → Knowledge → Content → Action)
                </h3>
                <p style={{ margin: "3px 0 0", fontSize: "0.8rem", color: "var(--muted)" }}>
                  تم تصفيتها تلقائيًا من {stats.atomic_unread ?? 0} بطاقة غير مقروءة حسب تخصصك وحداثة التاريخ والمصدر العلمي.
                </p>
              </div>
              <button className="btn btn-sm" onClick={() => onNavigate("intel", "feed")}>كل البطاقات</button>
            </div>
            {topSignals.length === 0 ? (
              <div className="empty-state">لا توجد بطاقات غير مقروءة حاليًا.</div>
            ) : (
              <div className="stack" style={{ gap: 10 }}>
                {topSignals.map(({ item, score, reasons }) => (
                  <div
                    key={item.id}
                    style={{
                      padding: 14,
                      borderRadius: 12,
                      background: "var(--bg-elevated)",
                      border: "1px solid var(--border)",
                      display: "flex",
                      flexDirection: "column",
                      gap: 8,
                    }}
                  >
                    <div className="row-between">
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        <span className="badge badge-green">🔥 {score}/100</span>
                        <span className="badge badge-cyan">{item.platform}</span>
                        {reasons.map((r) => (
                          <span key={r} className="badge badge-accent">{r}</span>
                        ))}
                      </div>
                      <span style={{ fontSize: "0.74rem", color: "var(--muted)" }}>{item.date}</span>
                    </div>
                    <strong style={{ fontSize: "0.95rem", lineHeight: 1.45 }}>{item.title}</strong>
                    {(item.summary_md || item.summary) && (
                      <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)", lineHeight: 1.6 }}>
                        {String(item.summary_md || item.summary).replace(/\*\*/g, "").slice(0, 220)}
                        {String(item.summary_md || item.summary).length > 220 ? "…" : ""}
                      </div>
                    )}
                    <div className="row-between" style={{ paddingTop: 6, borderTop: "1px solid var(--border)" }}>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <button className="btn btn-sm" onClick={() => promoteSignal(item, "knowledge")}>
                          <BookmarkPlus size={13} /> للمعرفة
                        </button>
                        <button className="btn btn-sm btn-primary" onClick={() => promoteSignal(item, "draft")}>
                          <PenSquare size={13} /> لمسودة
                        </button>
                        <button className="btn btn-sm" onClick={() => promoteSignal(item, "playbook")}>
                          <FlaskConical size={13} /> Action Lab
                        </button>
                        <button className="btn btn-sm btn-success" onClick={() => markSignalDone(item)}>
                          <Check size={13} /> تم
                        </button>
                      </div>
                      {item.url && (
                        <a href={item.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm">
                          المصدر <ArrowUpRight size={13} />
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="grid-2">
            <div className="card">
              <div className="row-between" style={{ marginBottom: 10 }}>
                <h3 className="card-title" style={{ margin: 0 }}>
                  <Inbox size={17} color="var(--rose)" /> أهم تنبيهات Inbox المفتوحة
                </h3>
                <button className="btn btn-sm" onClick={() => setSubTab("inbox")}>عرض الكل</button>
              </div>
              {openInbox.length === 0 ? (
                <div className="empty-state">لا توجد تنبيهات خاصة مفتوحة حاليًا.</div>
              ) : (
                <div className="stack" style={{ gap: 10 }}>
                  {openInbox.slice(0, 4).map((it) => (
                    <div key={it.rel_path} style={{ padding: 12, borderRadius: 12, background: "var(--bg-elevated)", border: "1px solid var(--border)" }}>
                      <div className="row-between">
                        <strong style={{ fontSize: "0.88rem" }}>{it.title}</strong>
                        <span className="badge badge-rose">{it.priority || "medium"}</span>
                      </div>
                      <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 4 }}>
                        {it.platform} • {it.date}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="card">
              <div className="row-between" style={{ marginBottom: 10 }}>
                <h3 className="card-title" style={{ margin: 0 }}>
                  <PenSquare size={17} color="var(--amber)" /> أحدث مسودات للمراجعة
                </h3>
                <button className="btn btn-sm" onClick={() => onNavigate("studio", "drafts")}>فتح الاستوديو</button>
              </div>
              {pendingDrafts.length === 0 ? (
                <div className="empty-state">لا توجد مسودات معلّقة الآن.</div>
              ) : (
                <div className="stack" style={{ gap: 10 }}>
                  {pendingDrafts.slice(0, 4).map((d) => (
                    <div key={d.rel_path} style={{ padding: 12, borderRadius: 12, background: "var(--bg-elevated)", border: "1px solid var(--border)" }}>
                      <div className="row-between">
                        <strong style={{ fontSize: "0.88rem" }}>{d.title}</strong>
                        <span className="badge badge-accent">{d.platform || "draft"}</span>
                      </div>
                      <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 4 }}>
                        {d.type || "post"} • {d.date}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="row-between">
              <div>
                <h3 className="card-title" style={{ margin: 0 }}>
                  <FlaskConical size={17} color="var(--cyan)" /> خطوات سريعة
                </h3>
                <p style={{ margin: "4px 0 0", fontSize: "0.82rem", color: "var(--muted)" }}>
                  إجمالي التقارير: {stats.digests ?? 0} • Action Lab: {stats.playbooks ?? 0} • الروابط المؤرشفة: {stats.seen_urls ?? 0}
                </p>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button className="btn btn-sm" onClick={() => onNavigate("intel", "feed")}>فتح الخلاصة الذكية</button>
                <button className="btn btn-sm" onClick={() => onNavigate("studio", "playbooks")}>مختبر المشاريع</button>
                <button className="btn btn-sm" onClick={() => onNavigate("settings", "schedule")}>تعديل وقت الجدولة</button>
              </div>
            </div>
          </div>
        </>
      )}

      {currentTab === "decisions" && (
        <div className="stack">
          <div className="row-between">
            <span style={{ fontSize: "0.86rem", color: "var(--muted)" }}>
              سجل القرارات الاستراتيجية والبحثية (مربوط مباشرةً بـ <code>/api/decisions</code>).
            </span>
            <button className="btn btn-primary btn-sm" onClick={() => setShowDecForm((v) => !v)}>
              <Plus size={14} /> قرار جديد
            </button>
          </div>

          {showDecForm && (
            <form className="card stack" onSubmit={handleCreateDecision}>
              <input
                className="input"
                placeholder="عنوان القرار (مثال: اعتماد EmbeddingGemma للبحث الدلالي المحلي)"
                value={decTitle}
                onChange={(e) => setDecTitle(e.target.value)}
                required
              />
              <textarea
                className="textarea"
                rows={3}
                placeholder="السياق أو المعايير أو المخاطر..."
                value={decContext}
                onChange={(e) => setDecContext(e.target.value)}
              />
              <div className="row-between">
                <select className="select" value={decPriority} onChange={(e) => setDecPriority(e.target.value)}>
                  <option value="high">أولوية عالية</option>
                  <option value="medium">أولوية متوسطة</option>
                  <option value="low">أولوية منخفضة</option>
                </select>
                <button type="submit" className="btn btn-primary btn-sm">حفظ القرار</button>
              </div>
            </form>
          )}

          {decisions.length === 0 ? (
            <div className="empty-state">لا توجد قرارات مسجلة بعد. اضغط «قرار جديد» لتسجيل أول قرار.</div>
          ) : (
            <div className="grid-2">
              {decisions.map((dec) => (
                <div key={dec.id || dec.title} className="card stack" style={{ gap: 8 }}>
                  <div className="row-between">
                    <strong style={{ fontSize: "0.95rem" }}>{dec.title}</strong>
                    <span className={`badge ${dec.status === "done" || dec.status === "decided" ? "badge-green" : "badge-amber"}`}>
                      {dec.status || "open"}
                    </span>
                  </div>
                  {(dec.context || dec.summary || dec.note) && (
                    <div style={{ fontSize: "0.84rem", color: "var(--text-secondary)", lineHeight: 1.6 }}>
                      {dec.context || dec.summary || dec.note}
                    </div>
                  )}
                  <div className="row-between" style={{ marginTop: 4 }}>
                    <span style={{ fontSize: "0.74rem", color: "var(--muted)" }}>
                      {dec.priority || "medium"} • {dec.updated_at || dec.created_at || ""}
                    </span>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button className="btn btn-sm btn-success" onClick={() => handleUpdateDecision(dec, "decided")}>
                        تم الاعتماد
                      </button>
                      <button className="btn btn-sm" onClick={() => handleUpdateDecision(dec, "archived")}>
                        أرشفة
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {currentTab === "activity" && (
        <div className="stack">
          <div className="row-between">
            <span style={{ fontSize: "0.86rem", color: "var(--muted)" }}>
              تتبع زمني لكل الحركات اللي بتعملها داخل التطبيق (قراءة، نجمة، مسودات، قرارات، مزامنة).
            </span>
            {activityLog.length > 0 && (
              <button className="btn btn-sm btn-danger" onClick={onClearActivity}>
                <Trash2 size={13} /> مسح السجل
              </button>
            )}
          </div>
          {activityLog.length === 0 ? (
            <div className="empty-state">لم تُسجَّل حركات بعد في هذه الجلسة — أي إجراء تعمله هيظهر هنا تلقائيًا بالتاريخ والوقت.</div>
          ) : (
            <div className="stack" style={{ gap: 8 }}>
              {activityLog.map((ev) => (
                <div
                  key={ev.id}
                  className="row-between"
                  style={{
                    padding: "10px 14px",
                    borderRadius: 12,
                    background: "var(--card)",
                    border: "1px solid var(--border)",
                  }}
                >
                  <div>
                    <strong style={{ fontSize: "0.88rem" }}>{ev.title}</strong>
                    {ev.detail && <div style={{ fontSize: "0.78rem", color: "var(--muted)" }}>{ev.detail}</div>}
                  </div>
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    <span className="badge badge-cyan">{ev.type}</span>
                    <span className="badge">{ev.date} • {ev.time}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {currentTab === "inbox" && (
        <div className="stack">
          {(data?.inbox || []).length === 0 ? (
            <div className="empty-state">صندوق التنبيهات الخاصة فارغ حاليًا.</div>
          ) : (
            (data.inbox || []).map((it) => (
              <div key={it.rel_path} className="card stack" style={{ gap: 10 }}>
                <div className="row-between">
                  <div>
                    <strong style={{ fontSize: "0.98rem" }}>{it.title}</strong>
                    <div style={{ fontSize: "0.76rem", color: "var(--muted)", marginTop: 2 }}>
                      {it.sender || it.platform} • {it.date}
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    <span className={`badge ${it.status === "open" ? "badge-rose" : "badge-green"}`}>
                      {it.status || "open"}
                    </span>
                    {it.status === "open" && (
                      <>
                        <button className="btn btn-sm btn-success" onClick={() => updateInbox(it, "done")}>
                          <CheckCircle2 size={14} /> تم
                        </button>
                        <button className="btn btn-sm" onClick={() => updateInbox(it, "archived")}>
                          <Archive size={14} /> أرشفة
                        </button>
                      </>
                    )}
                    {it.status !== "open" && (
                      <button className="btn btn-sm" onClick={() => updateInbox(it, "open")}>
                        إعادة فتح
                      </button>
                    )}
                  </div>
                </div>
                <MdBlock text={it.body} />
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
