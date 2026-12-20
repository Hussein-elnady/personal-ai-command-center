import React, { useEffect, useState } from "react";
import { TrendingUp, Users, Settings, Clock, Save, Trash2, Plus, ArrowUpRight } from "lucide-react";
import { apiGet, apiPost } from "../api";

export default function SettingsView({ data, subTab, setSubTab, onRefresh, onNotify }) {
  const currentTab = subTab || "growth";
  const gm = data?.growth_metrics || { snapshots: [], posts: [] };
  const accounts = data?.accounts_config?.accounts || data?.accounts || [];
  const muted = data?.accounts_config?.muted_accounts || data?.muted || [];

  const [schedTime, setSchedTime] = useState("09:00");
  const [schedTz, setSchedTz] = useState("Africa/Cairo");
  const [schedStatus, setSchedStatus] = useState("");
  const [updateWin, setUpdateWin] = useState(true);
  const [newAcc, setNewAcc] = useState("");
  const [newMute, setNewMute] = useState("");

  useEffect(() => {
    apiGet("/api/schedule/get")
      .then((res) => {
        if (res.time) setSchedTime(res.time);
        if (res.timezone) setSchedTz(res.timezone);
        setSchedStatus(
          `الموعد الحالي: ${res.time || "09:00"} (${res.timezone || "Africa/Cairo"}) — ${res.antigravity_found ? "Antigravity ✅" : "Antigravity —"}`
        );
      })
      .catch(() => {});
  }, []);

  async function saveSchedule(e) {
    e.preventDefault();
    try {
      const res = await apiPost("/api/schedule/set", { time: schedTime, update_windows: updateWin });
      setSchedStatus(
        `الموعد الجديد: ${res.time} (${res.timezone}) — ${res.antigravity_updated ? "Antigravity ✅" : "Antigravity —"} | ${res.windows_updated ? "Windows ✅ (StartWhenAvailable)" : res.windows_error ? "Windows ⚠️" : "Windows —"}`
      );
      onNotify(res.message || "✅ تم تحديث وقت السحب اليومي.");
    } catch (err) {
      onNotify("⚠️ خطأ تحديث الجدولة: " + err.message);
    }
  }

  async function addAccount(e) {
    e.preventDefault();
    if (!newAcc.trim()) return;
    try {
      await apiPost("/api/accounts/add", { handle: newAcc.trim(), platform: "x" });
      setNewAcc("");
      onNotify("✅ تمت إضافة الحساب.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function removeAccount(handle) {
    try {
      await apiPost("/api/accounts/remove", { handle });
      onNotify("تم حذف الحساب.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function addMuted(e) {
    e.preventDefault();
    if (!newMute.trim()) return;
    try {
      await apiPost("/api/muted/add", { handle: newMute.trim() });
      setNewMute("");
      onNotify("✅ تمت إضافة الحساب إلى قائمة الكتم.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function removeMuted(handle) {
    try {
      await apiPost("/api/muted/remove", { handle });
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">📈 النمو والإعدادات والجدولة</h1>
          <p className="page-sub">
            تحليلات النمو الفعلية من <code>growth_metrics.json</code>، إدارة الحسابات والكتم، وضبط وقت السحب اليومي من الواجهة.
          </p>
        </div>
      </div>

      <div className="subtabs">
        <button className={`subtab ${currentTab === "growth" ? "active" : ""}`} onClick={() => setSubTab("growth")}>
          <TrendingUp size={14} /> النمو ({(gm.posts || []).length})
        </button>
        <button className={`subtab ${currentTab === "accounts" ? "active" : ""}`} onClick={() => setSubTab("accounts")}>
          <Users size={14} /> الحسابات والكتم ({accounts.length})
        </button>
        <button className={`subtab ${currentTab === "schedule" ? "active" : ""}`} onClick={() => setSubTab("schedule")}>
          <Clock size={14} /> الجدولة اليومية
        </button>
      </div>

      {currentTab === "growth" && (
        <div className="stack">
          <div className="grid-2">
            {(gm.snapshots || []).map((sn, i) => (
              <div key={i} className="kpi-card">
                <div className="kpi-label">
                  <span>{sn.platform === "linkedin" ? "LinkedIn Followers" : "X Followers"}</span>
                  <span className="badge badge-cyan">{sn.date}</span>
                </div>
                <div className="kpi-val">{sn.followers}</div>
                <div className="kpi-meta">{sn.note || `Following: ${sn.following || 0}`}</div>
              </div>
            ))}
          </div>

          <div className="card stack">
            <h3 className="card-title" style={{ margin: 0 }}>أحدث المنشورات المقاسة فعليًا</h3>
            {(gm.posts || []).length === 0 ? (
              <div className="empty-state">لا توجد منشورات مقاسة بعد.</div>
            ) : (
              (gm.posts || []).map((p, i) => (
                <div
                  key={i}
                  className="row-between"
                  style={{ padding: 12, borderRadius: 12, background: "var(--bg-elevated)", border: "1px solid var(--border)" }}
                >
                  <div>
                    <strong style={{ fontSize: "0.9rem" }}>{p.title}</strong>
                    <div style={{ fontSize: "0.75rem", color: "var(--muted)", marginTop: 3 }}>
                      {p.platform} • {p.date} • 👁️ {p.views ?? 0} • ❤️ {p.likes ?? 0} • 💬 {p.comments ?? 0}
                    </div>
                  </div>
                  {p.url && (
                    <a href={p.url} target="_blank" rel="noopener noreferrer" className="btn btn-sm">
                      فتح <ArrowUpRight size={13} />
                    </a>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {currentTab === "accounts" && (
        <div className="grid-2">
          <div className="card stack">
            <h3 className="card-title" style={{ margin: 0 }}>الحسابات المتابَعة ({accounts.length})</h3>
            <form style={{ display: "flex", gap: 6 }} onSubmit={addAccount}>
              <input className="input" style={{ flex: 1 }} placeholder="@handle" value={newAcc} onChange={(e) => setNewAcc(e.target.value)} />
              <button className="btn btn-primary btn-sm" type="submit"><Plus size={14} /> إضافة</button>
            </form>
            <div className="stack" style={{ gap: 6, maxHeight: 360, overflowY: "auto" }}>
              {accounts.map((a, i) => {
                const h = typeof a === "string" ? a : a.handle || a.name;
                return (
                  <div key={i} className="row-between" style={{ padding: "8px 10px", borderRadius: 9, background: "var(--bg-elevated)" }}>
                    <span className="mono" style={{ fontSize: "0.82rem" }}>{h}</span>
                    <button className="btn btn-sm btn-danger" onClick={() => removeAccount(h)}>
                      <Trash2 size={12} />
                    </button>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="card stack">
            <h3 className="card-title" style={{ margin: 0 }}>قائمة الكتم ({muted.length})</h3>
            <form style={{ display: "flex", gap: 6 }} onSubmit={addMuted}>
              <input className="input" style={{ flex: 1 }} placeholder="@handle لكتمه" value={newMute} onChange={(e) => setNewMute(e.target.value)} />
              <button className="btn btn-sm" type="submit"><Plus size={14} /> كتم</button>
            </form>
            <div className="stack" style={{ gap: 6 }}>
              {muted.map((m, i) => {
                const h = typeof m === "string" ? m : m.handle || m.name;
                return (
                  <div key={i} className="row-between" style={{ padding: "8px 10px", borderRadius: 9, background: "var(--bg-elevated)" }}>
                    <span className="mono" style={{ fontSize: "0.82rem" }}>{h}</span>
                    <button className="btn btn-sm" onClick={() => removeMuted(h)}>فك الكتم</button>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {currentTab === "schedule" && (
        <form className="card stack" onSubmit={saveSchedule} style={{ maxWidth: 640 }}>
          <h3 className="card-title" style={{ margin: 0 }}>
            <Settings size={17} color="var(--cyan)" /> التحكم في وقت السحب اليومي (Antigravity + Windows)
          </h3>
          <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--muted)", lineHeight: 1.65 }}>
            يحدّث هذا الإعداد موعد <strong>Daily Intel Pull (6 Sources)</strong> داخل Antigravity وشبكة أمان <strong>Windows Task Scheduler (StartWhenAvailable)</strong> التي تعمل فور فتح اللاب لو فات الموعد.
          </p>
          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <label style={{ fontSize: "0.86rem", fontWeight: 700 }}>وقت التشغيل اليومي ({schedTz}):</label>
            <input
              type="time"
              className="input mono"
              style={{ width: 140, direction: "ltr" }}
              value={schedTime}
              onChange={(e) => setSchedTime(e.target.value)}
            />
          </div>
          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.84rem", color: "var(--text-secondary)", cursor: "pointer" }}>
            <input type="checkbox" checked={updateWin} onChange={(e) => setUpdateWin(e.target.checked)} />
            تحديث Windows Task Scheduler مع تفعيل <code>StartWhenAvailable</code> (يعمل فور فتح اللاب)
          </label>
          <div className="row-between">
            <span style={{ fontSize: "0.8rem", color: "var(--muted)" }}>{schedStatus || "جاري قراءة الموعد الحالي..."}</span>
            <button type="submit" className="btn btn-primary">
              <Save size={14} /> حفظ وتطبيق الوقت
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
