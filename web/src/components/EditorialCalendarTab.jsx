import React, { useState } from "react";
import {
  Calendar,
  Sparkles,
  CheckCircle2,
  Loader2,
  PenSquare,
  Save,
  FolderKanban,
} from "lucide-react";
import { apiPost } from "../api";

const STATUS_OPTIONS = [
  { id: "planned", label: "مخطط", badge: "" },
  { id: "draft_ready", label: "مسودة جاهزة", badge: "badge-cyan" },
  { id: "approved", label: "معتمد للنشر", badge: "badge-accent" },
  { id: "done", label: "تم النشر / الإنجاز", badge: "badge-green" },
  { id: "skipped", label: "مؤجل", badge: "badge-amber" },
];

export default function EditorialCalendarTab({
  calendar,
  onRefresh,
  onNotify,
  onLogActivity,
  onOpenDrafts,
}) {
  const [busySlot, setBusySlot] = useState("");
  const [notesEdit, setNotesEdit] = useState({});

  const weekKey = calendar?.week_id || calendar?.week_key || "";
  const slots = calendar?.slots || [];

  async function updateSlot(slot, patch) {
    setBusySlot(slot.id);
    try {
      const res = await apiPost("/api/calendar/update", {
        week_id: weekKey,
        slot_id: slot.id,
        ...patch,
      });
      if (!res.ok) {
        onNotify(`⚠️ ${res.error || "تعذر تحديث الخانة."}`);
        return;
      }
      onLogActivity?.("calendar", `تحديث خانة التقويم (${slot.day_label}): ${patch.status || "ملاحظة"}`);
      onNotify("✅ تم تحديث تقويم النشر الأسبوعي.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    } finally {
      setBusySlot("");
    }
  }

  async function generateForSlot(slot) {
    if (!slot.dossier?.id) {
      onNotify("⚠️ لا يوجد ملف موضوع (Dossier) مقترح لهذه الخانة حاليًا.");
      return;
    }
    setBusySlot(`gen-${slot.id}`);
    try {
      const res = await apiPost("/api/dossiers/generate_draft", {
        dossier_id: slot.dossier.id,
        platform: slot.platform === "x" ? "x" : "linkedin",
        kind: slot.kind || "post",
        week_id: weekKey,
        slot_id: slot.id,
      });
      if (!res.ok) {
        onNotify(`⚠️ ${res.error || "تعذر توليد المسودة."}`);
        return;
      }
      onLogActivity?.("draft", `توليد مسودة لتقويم ${slot.day_label}: ${slot.dossier.title}`);
      onNotify(res.message || "✅ تم توليد مسودة وربطها بخانة التقويم.");
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    } finally {
      setBusySlot("");
    }
  }

  if (!calendar || slots.length === 0) {
    return <div className="empty-state">لم يتم تحميل تقويم النشر الأسبوعي بعد — تأكد من ملف <code>config/pillars.json</code>.</div>;
  }

  const doneCount = slots.filter((s) => s.status === "done").length;

  // Group slots by day preserving order
  const days = [];
  const seen = new Set();
  for (const s of slots) {
    const k = `${s.day}|${s.date}`;
    if (!seen.has(k)) {
      seen.add(k);
      days.push({
        key: k,
        day: s.day,
        day_label: s.day_label,
        date: s.date,
        is_today: s.is_today,
        slots: slots.filter((x) => x.day === s.day && x.date === s.date),
      });
    }
  }

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="card row-between" style={{ flexWrap: "wrap", gap: 10 }}>
        <div>
          <h3 className="card-title" style={{ margin: 0 }}>
            <Calendar size={17} color="var(--cyan)" /> تقويم النشر الأسبوعي — {weekKey}
          </h3>
          <p style={{ margin: "4px 0 0", fontSize: "0.82rem", color: "var(--muted)" }}>
            الأسبوع: <strong>{calendar.start_date}</strong> إلى <strong>{calendar.end_date}</strong>
            {calendar.is_upcoming ? " • (خطة الأسبوع القادم — متزامن تلقائيًا مع تاريخ اليوم)" : " • (الأسبوع الحالي)"}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span className="badge badge-green">
            <CheckCircle2 size={12} /> {doneCount} / {slots.length} منجز
          </span>
          {onOpenDrafts && (
            <button className="btn btn-sm" onClick={onOpenDrafts}>
              <PenSquare size={13} /> فتح المسودات
            </button>
          )}
        </div>
      </div>

      <div className="stack" style={{ gap: 12 }}>
        {days.map((d) => (
          <div
            key={d.key}
            className="card stack"
            style={{
              gap: 10,
              borderColor: d.is_today ? "var(--cyan)" : "var(--border)",
            }}
          >
            <div className="row-between">
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <strong style={{ fontSize: "1rem" }}>{d.day_label}</strong>
                <span className="badge">{d.date}</span>
                {d.is_today && <span className="badge badge-cyan">اليوم</span>}
              </div>
              <span style={{ fontSize: "0.75rem", color: "var(--muted)" }}>{d.slots.length} مهام</span>
            </div>

            <div className="stack" style={{ gap: 8 }}>
              {d.slots.map((slot) => {
                const draftObj = slot.linked_draft || slot.draft;
                const statusMeta = STATUS_OPTIONS.find((o) => o.id === slot.status) || STATUS_OPTIONS[0];
                const noteVal = notesEdit[slot.id] ?? (slot.note || slot.notes || "");
                const isGen = busySlot === `gen-${slot.id}`;
                return (
                  <div
                    key={slot.id}
                    style={{
                      padding: "12px",
                      borderRadius: 10,
                      background: "var(--bg-elevated)",
                      border: "1px solid var(--border)",
                      display: "flex",
                      flexDirection: "column",
                      gap: 8,
                    }}
                  >
                    <div className="row-between" style={{ gap: 8, flexWrap: "wrap" }}>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        <span className={`badge ${slot.platform === "linkedin" ? "badge-accent" : slot.platform === "x" ? "badge-cyan" : "badge-amber"}`}>
                          {slot.platform === "linkedin" ? "LinkedIn" : slot.platform === "x" ? "X" : "Review"} • {slot.kind}
                        </span>
                        <strong style={{ fontSize: "0.88rem" }}>{slot.label}</strong>
                      </div>
                      <select
                        className="select"
                        style={{ padding: "4px 8px", fontSize: "0.78rem" }}
                        value={slot.status || "planned"}
                        disabled={busySlot === slot.id}
                        onChange={(e) => updateSlot(slot, { status: e.target.value })}
                      >
                        {STATUS_OPTIONS.map((o) => (
                          <option key={o.id} value={o.id}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    {slot.dossier && (
                      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", fontSize: "0.8rem" }}>
                        <span className="badge" style={{ borderColor: slot.dossier.pillar_color }}>
                          <FolderKanban size={11} /> {slot.dossier.pillar_icon} {slot.dossier.pillar_short}
                        </span>
                        <span>{slot.dossier.title}</span>
                        <span style={{ color: "var(--muted)" }}>({slot.dossier.card_count} مصادر)</span>
                      </div>
                    )}

                    <div className="row-between" style={{ gap: 8, flexWrap: "wrap" }}>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        {draftObj ? (
                          <span className="badge badge-green">
                            <PenSquare size={11} /> مسودة مرتبطة: {draftObj.title || draftObj.path} ({draftObj.status})
                          </span>
                        ) : slot.platform !== "review" && slot.dossier ? (
                          <button
                            className="btn btn-sm btn-primary"
                            disabled={isGen || !!busySlot}
                            onClick={() => generateForSlot(slot)}
                          >
                            {isGen ? <Loader2 size={13} className="spin" /> : <Sparkles size={13} />}
                            ولّد مسودة للخانة
                          </button>
                        ) : (
                          <span className={`badge ${statusMeta.badge}`}>{statusMeta.label}</span>
                        )}
                      </div>

                      <div style={{ display: "flex", gap: 6, alignItems: "center", flex: 1, minWidth: 220, justifyContent: "flex-end" }}>
                        <input
                          className="input"
                          style={{ padding: "4px 8px", fontSize: "0.78rem", maxWidth: 260 }}
                          placeholder="ملاحظة سريعة للخانة..."
                          value={noteVal}
                          onChange={(e) => setNotesEdit((prev) => ({ ...prev, [slot.id]: e.target.value }))}
                        />
                        <button
                          className="btn btn-sm"
                          disabled={busySlot === slot.id}
                          onClick={() => updateSlot(slot, { note: noteVal })}
                        >
                          <Save size={12} /> حفظ
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
