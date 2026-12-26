import React from "react";

function renderInline(text) {
  const tokenRe = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\((?:https?:\/\/|\/|[a-zA-Z0-9_.-]+\/)[^)\s]+\)|\*[^*\n]+\*|https?:\/\/[^\s)]+)/g;
  const parts = String(text || "").split(tokenRe);
  return parts.map((part, idx) => {
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return <code key={idx}>{part.slice(1, -1)}</code>;
    }
    const mdLink = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    if (mdLink) {
      const [, label, href] = mdLink;
      const isExt = /^https?:\/\//.test(href);
      return (
        <a
          key={idx}
          href={href}
          target={isExt ? "_blank" : undefined}
          rel={isExt ? "noopener noreferrer" : undefined}
        >
          {label}
        </a>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return <em key={idx}>{part.slice(1, -1)}</em>;
    }
    if (/^https?:\/\//.test(part)) {
      return (
        <a key={idx} href={part} target="_blank" rel="noopener noreferrer">
          {part.length > 52 ? part.slice(0, 52) + "…" : part}
        </a>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export default function MdBlock({ text }) {
  const lines = String(text || "")
    .replace(/:::deep[^\n]*\n?/g, "")
    .replace(/:::/g, "")
    .split(/\r?\n/);

  const nodes = [];
  let listBuf = [];
  let i = 0;

  function flushList(keyPrefix) {
    if (listBuf.length) {
      nodes.push(
        <ul key={`ul-${keyPrefix}`}>
          {listBuf.map((li, j) => (
            <li key={j}>{renderInline(li)}</li>
          ))}
        </ul>
      );
      listBuf = [];
    }
  }

  while (i < lines.length) {
    const ln = lines[i];
    if (ln.trim().startsWith("```")) {
      flushList(i);
      const codeLines = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      nodes.push(
        <pre key={`pre-${i}`}>
          <code>{codeLines.join("\n")}</code>
        </pre>
      );
      i++;
      continue;
    }
    if (/^\s*[-*]\s+/.test(ln)) {
      listBuf.push(ln.replace(/^\s*[-*]\s+/, ""));
      i++;
      continue;
    }
    flushList(i);
    const trimmed = ln.trim();
    if (!trimmed) {
      i++;
      continue;
    }
    if (trimmed.startsWith("### ")) {
      nodes.push(<h4 key={`h4-${i}`}>{renderInline(trimmed.slice(4))}</h4>);
    } else if (trimmed.startsWith("## ")) {
      nodes.push(<h3 key={`h3-${i}`}>{renderInline(trimmed.slice(3))}</h3>);
    } else if (trimmed.startsWith("# ")) {
      nodes.push(<h2 key={`h2-${i}`}>{renderInline(trimmed.slice(2))}</h2>);
    } else if (trimmed === "---") {
      nodes.push(<hr key={`hr-${i}`} style={{ border: "none", borderTop: "1px solid var(--border)", margin: "10px 0" }} />);
    } else {
      nodes.push(<p key={`p-${i}`}>{renderInline(trimmed)}</p>);
    }
    i++;
  }
  flushList("end");
  return <div className="md-body">{nodes}</div>;
}
