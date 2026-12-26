import React, { useEffect, useState, useCallback } from "react";
import {
  Zap,
  Flame,
  PenSquare,
  Cpu,
  TrendingUp,
  Search,
  Sun,
  Moon,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { apiGet, apiPost } from "./api";
import SearchModal from "./components/SearchModal";
import CopilotDrawer from "./components/CopilotDrawer";
import TodayView from "./views/TodayView";
import IntelView from "./views/IntelView";
import StudioView from "./views/StudioView";
import SkillsView from "./views/SkillsView";
import SettingsView from "./views/SettingsView";

export default function App() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [section, setSection] = useState("today");
  const [subTab, setSubTab] = useState("overview");
  const [theme, setTheme] = useState(() => localStorage.getItem("cc_theme") || "dark");
  const [searchOpen, setSearchOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [toast, setToast] = useState("");
  const [syncStatus, setSyncStatus] = useState({ state: "idle" });
  const [now, setNow] = useState(() => new Date());
  const [activityLog, setActivityLog] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("cc_activity_log") || "[]");
    } catch (_e) {
      return [];
    }
  });

  const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const formattedDate = now.toLocaleDateString("ar-EG", {
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
  });
  const formattedTime = now.toLocaleTimeString("ar-EG", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });

  // Live clock synced with current date/time (updates every second)
  useEffect(() => {
    const tick = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(tick);
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("cc_theme", theme);
  }, [theme]);

  const notify = useCallback((msg) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? "" : cur)), 3600);
  }, []);

  const logActivity = useCallback((type, title, detail = "") => {
    const d = new Date();
    const dateIso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const timeStr = d.toLocaleTimeString("ar-EG", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    const entry = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      date: dateIso,
      time: timeStr,
      type,
      title,
      detail,
    };
    setActivityLog((prev) => {
      const next = [entry, ...prev].slice(0, 300);
      try {
        localStorage.setItem("cc_activity_log", JSON.stringify(next));
      } catch (_e) {}
      return next;
    });
  }, []);

  const loadData = useCallback(async () => {
    try {
      const res = await apiGet("/api/data");
      setData(res);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Ctrl+K Global Search shortcut
  useEffect(() => {
    function onKey(e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((v) => !v);
      } else if (e.key === "Escape") {
        setSearchOpen(false);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Poll sync status when running
  useEffect(() => {
    if (syncStatus.state !== "running") return;
    const t = setInterval(async () => {
      try {
        const st = await apiGet("/api/sync/status");
        setSyncStatus(st);
        if (st.state === "done" || st.state === "error") {
          notify(st.message || (st.state === "done" ? "✅ اكتمل السحب!" : "⚠️ حدث خطأ أثناء السحب."));
          loadData();
        }
      } catch (_e) {}
    }, 2000);
    return () => clearInterval(t);
  }, [syncStatus.state, loadData, notify]);

  const triggerSync = useCallback(async () => {
    try {
      const res = await apiPost("/api/sync/external", {});
      setSyncStatus({ state: "running", agent: "LangGraph Pipeline", step: 1, total_steps: 5, message: res.message || "جاري التشغيل..." });
      notify("🚀 تم بدء سحب LangGraph في الخلفية.");
    } catch (err) {
      notify("⚠️ تعذر بدء السحب: " + err.message);
    }
  }, [notify]);

  // Auto-sync once per calendar day when opening the app (or after midnight rollover)
  useEffect(() => {
    if (!data || syncStatus.state === "running") return;
    const latestDigestDate = (data.digests && data.digests[0] && data.digests[0].date) || "";
    const lastAuto = localStorage.getItem("cc_last_auto_sync_date") || "";
    if (lastAuto === todayIso) return;
    if (latestDigestDate !== todayIso) {
      localStorage.setItem("cc_last_auto_sync_date", todayIso);
      notify(`📅 يوم جديد (${todayIso}) — جاري مزامنة أحدث التحديثات تلقائيًا...`);
      triggerSync();
    } else {
      localStorage.setItem("cc_last_auto_sync_date", todayIso);
    }
  }, [data, todayIso, syncStatus.state, notify, triggerSync]);

  // Re-fetch server data automatically when the user returns to the browser tab
  useEffect(() => {
    function onVisible() {
      if (document.visibilityState === "visible") {
        setNow(new Date());
        loadData();
      }
    }
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [loadData]);

  function navigate(sec, sub) {
    setSection(sec);
    setSubTab(sub || "");
  }

  const s = data?.stats || {};
  const navItems = [
    { id: "today", label: "اليوم والقرارات", icon: Zap, badge: (s.open_inbox || 0), defaultSub: "overview" },
    { id: "intel", label: "الاستخبارات والمعرفة", icon: Flame, badge: s.atomic_unread || 0, defaultSub: "feed" },
    { id: "studio", label: "استوديو الإنتاج", icon: PenSquare, badge: s.pending_drafts || 0, defaultSub: "drafts" },
    { id: "skills", label: "المهارات و MCP", icon: Cpu, badge: s.active_skills || 0, defaultSub: "skills" },
    { id: "settings", label: "النمو والإعدادات", icon: TrendingUp, badge: s.accounts || 0, defaultSub: "growth" },
  ];

  const ownerName = data?.accounts_config?.owner_name || "Command Center";
  const ownerHandle = data?.accounts_config?.owner_handle || "";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">AI</div>
          <div>
            <div className="brand-title">{ownerName}</div>
            <div className="brand-sub">{ownerHandle || "Personal AI Command Center"}</div>
          </div>
        </div>

        <nav className="nav-list">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = section === item.id;
            return (
              <button
                key={item.id}
                className={`nav-item ${active ? "active" : ""}`}
                onClick={() => navigate(item.id, item.defaultSub)}
              >
                <span className="nav-item-left">
                  <Icon size={17} />
                  <span>{item.label}</span>
                </span>
                <span className="nav-badge">{item.badge}</span>
              </button>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <button className="btn btn-sm" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
            {theme === "dark" ? "الوضع الفاتح" : "الوضع الداكن"}
          </button>
          <button className="btn btn-sm" onClick={loadData}>
            <RefreshCw size={14} /> تحديث البيانات
          </button>
        </div>
      </aside>

      <div className="main-col">
        <header className="topbar">
          <button className="search-trigger" onClick={() => setSearchOpen(true)}>
            <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Search size={15} />
              ابحث في كل التقارير والمسودات والمشاريع...
            </span>
            <span className="kbd">Ctrl + K</span>
          </button>
          <div className="topbar-actions">
            <button
              className="btn btn-primary btn-sm"
              onClick={() => setCopilotOpen(true)}
              title="افتح المساعد التنفيذي (Copilot)"
            >
              <Sparkles size={14} /> اسأل Copilot
            </button>
            <span className="badge badge-accent" title="متزامن تلقائيًا مع التاريخ والوقت الحالي">
              📅 {formattedDate} • {formattedTime}
            </span>
            <span className="badge badge-cyan">{s.digests ?? 0} تقرير</span>
            <span className="badge badge-green">{s.seen_urls ?? 0} رابط مؤرشف</span>
          </div>
        </header>

        <main className="page-content">
          {loading && <div className="empty-state">⏳ جاري تحميل بيانات Command Center الحقيقية من <code>/api/data</code>...</div>}
          {!loading && error && (
            <div className="card" style={{ borderColor: "var(--rose)" }}>
              <strong>تعذر الاتصال بالخادم المحلي:</strong> {error}
              <div style={{ marginTop: 8, fontSize: "0.82rem", color: "var(--muted)" }}>
                تأكد من تشغيل <code>Start-Manager.bat</code> (على <code>127.0.0.1:8765</code>).
              </div>
            </div>
          )}
          {!loading && !error && data && (
            <>
              {section === "today" && (
                <TodayView
                  data={data}
                  subTab={subTab}
                  setSubTab={setSubTab}
                  onRefresh={loadData}
                  onNotify={notify}
                  onNavigate={navigate}
                  syncStatus={syncStatus}
                  onSyncNow={triggerSync}
                  todayIso={todayIso}
                  activityLog={activityLog}
                  onLogActivity={logActivity}
                  onClearActivity={() => {
                    setActivityLog([]);
                    localStorage.removeItem("cc_activity_log");
                    notify("تم مسح سجل الحركات المحلي.");
                  }}
                />
              )}
              {section === "intel" && (
                <IntelView
                  data={data}
                  subTab={subTab}
                  setSubTab={setSubTab}
                  onRefresh={loadData}
                  onNotify={notify}
                  todayIso={todayIso}
                  onLogActivity={logActivity}
                />
              )}
              {section === "studio" && (
                <StudioView
                  data={data}
                  subTab={subTab}
                  setSubTab={setSubTab}
                  onRefresh={loadData}
                  onNotify={notify}
                  onLogActivity={logActivity}
                />
              )}
              {section === "skills" && (
                <SkillsView
                  data={data}
                  subTab={subTab}
                  setSubTab={setSubTab}
                  onRefresh={loadData}
                  onNotify={notify}
                />
              )}
              {section === "settings" && (
                <SettingsView
                  data={data}
                  subTab={subTab}
                  setSubTab={setSubTab}
                  onRefresh={loadData}
                  onNotify={notify}
                />
              )}
            </>
          )}
        </main>
      </div>

      <SearchModal open={searchOpen} onClose={() => setSearchOpen(false)} onNavigate={navigate} />
      <CopilotDrawer
        open={copilotOpen}
        onClose={() => setCopilotOpen(false)}
        onNavigate={navigate}
        onNotify={notify}
        onRefresh={loadData}
      />
      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}
