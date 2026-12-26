import React, { useEffect, useRef, useState } from "react";
import { Search, X, FileText, Loader2 } from "lucide-react";
import { apiGet } from "../api";

const KIND_LABELS = {
  all: "الكل",
  digest: "تقارير",
  draft: "مسودات",
  inbox: "وارد",
  playbook: "مشاريع",
  knowledge: "معرفة",
  proposal: "مقترحات",
};

export default function SearchModal({ open, onClose, onNavigate }) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("all");
  const [semanticMode, setSemanticMode] = useState(false);
  const [actualMode, setActualMode] = useState("");
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 40);
    } else {
      setQuery("");
      setResults([]);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const q = query.trim();
    if (!q) {
      setResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        if (semanticMode) {
          const res = await apiGet(`/api/semantic/search?q=${encodeURIComponent(q)}&limit=16`);
          setActualMode(res.mode || "");
          setResults(res.results || []);
        } else {
          setActualMode("keyword");
          const res = await apiGet(
            `/api/search?q=${encodeURIComponent(q)}&kind=${encodeURIComponent(kind)}&limit=24`
          );
          setResults(res.results || []);
        }
      } catch (_e) {
        setResults([]);
      } finally {
        setLoading(false);
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [open, query, kind, semanticMode]);

  if (!open) return null;

  function jump(r) {
    const k = String(r.kind || "").toLowerCase();
    if (k.includes("draft")) onNavigate("studio", "drafts");
    else if (k.includes("dossier")) onNavigate("intel", "dossiers");
    else if (k.includes("playbook")) onNavigate("studio", "playbooks");
    else if (k.includes("inbox")) onNavigate("today", "inbox");
    else if (k.includes("knowledge")) onNavigate("intel", "knowledge");
    else if (k.includes("proposal")) onNavigate("skills", "proposals");
    else onNavigate("intel", "digests");
    onClose();
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-box" onClick={(e) => e.stopPropagation()}>
        <div className="row-between" style={{ marginBottom: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flex: 1 }}>
            <Search size={18} color="var(--cyan)" />
            <input
              ref={inputRef}
              className="input"
              style={{ width: "100%", border: "none", fontSize: "1rem", padding: "6px 4px" }}
              placeholder="ابحث في كل التقارير والمسودات والمشاريع والمعرفة (FHIR, LangGraph, Kaggle)..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <button className="btn btn-sm" onClick={onClose} title="إغلاق">
            <X size={15} />
          </button>
        </div>

        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 12, alignItems: "center" }}>
          <button
            className={`chip ${semanticMode ? "active" : ""}`}
            onClick={() => setSemanticMode((v) => !v)}
          >
            {semanticMode ? "🧠 بحث دلالي بالمعنى (نشط)" : "🧠 فعّل البحث الدلالي (Gemini)"}
          </button>
          {!semanticMode && Object.entries(KIND_LABELS).map(([k, lbl]) => (
            <button
              key={k}
              className={`chip ${kind === k ? "active" : ""}`}
              onClick={() => setKind(k)}
            >
              {lbl}
            </button>
          ))}
          {semanticMode && actualMode && (
            <span className="badge badge-accent">
              {actualMode === "gemini" ? "Gemini Embeddings" : "Fallback محلي (حدّث الفهرس من الإعدادات)"}
            </span>
          )}
        </div>

        {loading && (
          <div style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--muted)", padding: 14 }}>
            <Loader2 size={16} className="spin" /> جاري البحث في الفهرس الموحد...
          </div>
        )}

        {!loading && query.trim() && results.length === 0 && (
          <div className="empty-state">لا توجد نتائج مطابقة لعبارة «{query}».</div>
        )}

        {!loading && !query.trim() && (
          <div style={{ color: "var(--muted)", fontSize: "0.84rem", padding: "8px 4px" }}>
            اكتب أي كلمة مفتاحية للبحث الفوري عبر <code>/api/search</code> (مثال: <strong>FHIR</strong>، <strong>SNOMED</strong>، <strong>ToolUniverse</strong>، <strong>Novartis</strong>).
          </div>
        )}

        <div className="stack" style={{ gap: 8 }}>
          {results.map((r, i) => (
            <button
              key={r.rel_path || r.path || i}
              className="card"
              onClick={() => jump(r)}
              style={{
                width: "100%",
                textAlign: "right",
                cursor: "pointer",
                padding: 12,
              }}
            >
              <div className="row-between" style={{ marginBottom: 4 }}>
                <span style={{ fontWeight: 700, fontSize: "0.9rem", display: "flex", alignItems: "center", gap: 6 }}>
                  <FileText size={14} color="var(--accent)" />
                  {r.title || r.filename || r.rel_path}
                </span>
                <span className="badge badge-cyan">{KIND_LABELS[r.kind] || r.kind}</span>
              </div>
              {r.snippet && (
                <div style={{ fontSize: "0.8rem", color: "var(--muted)", lineHeight: 1.55 }}>
                  {r.snippet}
                </div>
              )}
              {r.date && (
                <div style={{ fontSize: "0.72rem", color: "var(--muted)", marginTop: 4 }}>
                  {r.date}
                </div>
              )}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
