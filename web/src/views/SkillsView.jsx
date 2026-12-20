import React, { useState } from "react";
import { Cpu, Zap, Play, Terminal, CheckCircle2, XCircle } from "lucide-react";
import { apiPost } from "../api";
import MdBlock from "../components/MdBlock";

const MCP_TOOLS = [
  { name: "search_smart_feed", placeholder: '{"query": "FHIR", "limit": 3}' },
  { name: "search_knowledge", placeholder: '{"query": "SNOMED", "limit": 3}' },
  { name: "get_growth_summary", placeholder: "{}" },
  { name: "resolve_apa_citation", placeholder: '{"query": "ToolUniverse Nature Methods"}' },
];

export default function SkillsView({ data, subTab, setSubTab, onRefresh, onNotify }) {
  const currentTab = subTab || "skills";
  const [skillInput, setSkillInput] = useState({});
  const [skillOut, setSkillOut] = useState({});
  const [mcpTool, setMcpTool] = useState(MCP_TOOLS[0].name);
  const [mcpArgs, setMcpArgs] = useState(MCP_TOOLS[0].placeholder);
  const [mcpRes, setMcpRes] = useState("");
  const [busy, setBusy] = useState(false);

  const skills = data?.skills || [];
  const proposals = data?.proposals || [];

  async function runSkill(sk) {
    const prompt = (skillInput[sk.name] || "").trim();
    if (!prompt) {
      onNotify("⚠️ اكتب مدخلًا لتشغيل المهارة.");
      return;
    }
    setBusy(true);
    try {
      const res = await apiPost("/api/skills/run", {
        skill: sk.name,
        input: prompt,
      });
      setSkillOut((p) => ({ ...p, [sk.name]: res.output || JSON.stringify(res, null, 2) }));
      onNotify(`✅ تم تشغيل المهارة ${sk.name} وتحديث عداد الاستخدام.`);
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ تشغيل المهارة: " + err.message);
    } finally {
      setBusy(false);
    }
  }

  async function actProposal(prop, action) {
    try {
      const res = await apiPost("/api/proposals/action", {
        path: prop.path || prop.rel_path,
        action,
      });
      onNotify(res.message || `✅ تم تنفيذ: ${action}`);
      onRefresh();
    } catch (err) {
      onNotify("⚠️ خطأ: " + err.message);
    }
  }

  async function testMcp(e) {
    e.preventDefault();
    setBusy(true);
    setMcpRes("");
    try {
      let args = {};
      if (mcpArgs.trim()) args = JSON.parse(mcpArgs);
      const res = await apiPost("/api/mcp/test", { tool: mcpTool, arguments: args });
      setMcpRes(typeof res.result === "string" ? res.result : JSON.stringify(res.result ?? res, null, 2));
      onNotify("✅ تم اختبار أداة MCP بنجاح.");
    } catch (err) {
      setMcpRes("ERROR: " + err.message);
      onNotify("⚠️ خطأ MCP: " + err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-header">
        <div>
          <h1 className="page-title">🧩 المهارات و MCP</h1>
          <p className="page-sub">
            تشغيل فعلي للمهارات المثبتة مع عدادات استخدام، مراجعة مقترحات المهارات الجديدة، ومختبر حي لأدوات MCP.
          </p>
        </div>
      </div>

      <div className="subtabs">
        <button className={`subtab ${currentTab === "skills" ? "active" : ""}`} onClick={() => setSubTab("skills")}>
          <Cpu size={14} /> المهارات ({skills.length})
        </button>
        <button className={`subtab ${currentTab === "proposals" ? "active" : ""}`} onClick={() => setSubTab("proposals")}>
          <Zap size={14} /> المقترحات ({proposals.filter((p) => p.status === "pending").length})
        </button>
        <button className={`subtab ${currentTab === "mcp" ? "active" : ""}`} onClick={() => setSubTab("mcp")}>
          <Terminal size={14} /> مختبر MCP
        </button>
      </div>

      {currentTab === "skills" && (
        <div className="grid-2">
          {skills.map((sk) => (
            <div key={sk.name || sk.id} className="card stack" style={{ gap: 8 }}>
              <div className="row-between">
                <strong style={{ fontSize: "0.95rem" }}>{sk.name}</strong>
                <span className="badge badge-cyan">{sk.usage_count ?? 0} استخدام</span>
              </div>
              {sk.description && (
                <div style={{ fontSize: "0.82rem", color: "var(--muted)", lineHeight: 1.55 }}>{sk.description}</div>
              )}
              <div style={{ display: "flex", gap: 6 }}>
                <input
                  className="input"
                  style={{ flex: 1 }}
                  placeholder="اختبر المهارة بمدخل حقيقي..."
                  value={skillInput[sk.name] || ""}
                  onChange={(e) => setSkillInput((p) => ({ ...p, [sk.name]: e.target.value }))}
                />
                <button className="btn btn-primary btn-sm" onClick={() => runSkill(sk)} disabled={busy}>
                  <Play size={13} /> تشغيل
                </button>
              </div>
              {skillOut[sk.name] && (
                <div style={{ padding: 10, borderRadius: 10, background: "var(--bg-elevated)", border: "1px solid var(--border)" }}>
                  <MdBlock text={skillOut[sk.name]} />
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {currentTab === "proposals" && (
        <div className="stack">
          {proposals.length === 0 ? (
            <div className="empty-state">لا توجد مقترحات مهارات حاليًا.</div>
          ) : (
            proposals.map((p) => (
              <div key={p.rel_path} className="card stack" style={{ gap: 8 }}>
                <div className="row-between">
                  <strong style={{ fontSize: "0.95rem" }}>{p.title || p.name}</strong>
                  <span className={`badge ${p.status === "approved" ? "badge-green" : "badge-amber"}`}>{p.status || "pending"}</span>
                </div>
                <MdBlock text={p.body} />
                {p.status === "pending" && (
                  <div style={{ display: "flex", gap: 8 }}>
                    <button className="btn btn-sm btn-success" onClick={() => actProposal(p, "approve")}>
                      <CheckCircle2 size={14} /> اعتماد وتفعيل
                    </button>
                    <button className="btn btn-sm btn-danger" onClick={() => actProposal(p, "reject")}>
                      <XCircle size={14} /> رفض
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {currentTab === "mcp" && (
        <form className="card stack" onSubmit={testMcp}>
          <h3 className="card-title" style={{ margin: 0 }}>
            <Terminal size={16} color="var(--cyan)" /> اختبار مباشر لأدوات <code>personal-ai-command-center</code> MCP
          </h3>
          <div className="row-between">
            <select
              className="select"
              value={mcpTool}
              onChange={(e) => {
                const name = e.target.value;
                setMcpTool(name);
                const found = MCP_TOOLS.find((t) => t.name === name);
                if (found) setMcpArgs(found.placeholder);
              }}
            >
              {MCP_TOOLS.map((t) => (
                <option key={t.name} value={t.name}>{t.name}</option>
              ))}
            </select>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              <Play size={14} /> تشغيل الأداة
            </button>
          </div>
          <textarea
            className="textarea mono"
            rows={4}
            style={{ direction: "ltr", textAlign: "left" }}
            value={mcpArgs}
            onChange={(e) => setMcpArgs(e.target.value)}
          />
          {mcpRes && (
            <pre
              className="mono"
              style={{
                background: "var(--bg)",
                border: "1px solid var(--border)",
                padding: 12,
                borderRadius: 10,
                overflowX: "auto",
                direction: "ltr",
                textAlign: "left",
                fontSize: "0.8rem",
                maxHeight: 360,
              }}
            >
              {mcpRes}
            </pre>
          )}
        </form>
      )}
    </div>
  );
}
