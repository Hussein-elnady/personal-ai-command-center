const CLINICAL_KEYWORDS = [
  "fhir",
  "snomed",
  "hl7",
  "umls",
  "icd-11",
  "icd-10",
  "clinical ai",
  "nursing",
  "cdss",
  "ehr",
  "medgemma",
  "embeddinggemma",
  "tooluniverse",
  "da vinci",
  "cms-0057",
  "biomed",
  "patient",
  "hospital",
  "clinical",
  "oncology",
  "pfs",
  "novartis",
];

const AGENT_KEYWORDS = [
  "langgraph",
  "mcp",
  "model context protocol",
  "graphrag",
  "rag",
  "guardrails",
  "multi-agent",
  "agent harness",
  "evaluation",
  "on-prem",
  "local",
];

export function scoreItem(item, todayIso) {
  const hay = `${item.title || ""} ${item.summary_md || item.summary || ""} ${item.deep_md || item.deep || ""} ${item.url || ""}`.toLowerCase();
  const reasons = [];

  // 1) Clinical / Health Informatics relevance (max 36)
  let clinScore = 0;
  for (const kw of CLINICAL_KEYWORDS) {
    if (hay.includes(kw)) {
      clinScore += 12;
      if (reasons.length < 3) reasons.push(kw.toUpperCase());
      if (clinScore >= 36) break;
    }
  }

  // 2) Agentic / Engineering relevance (max 14)
  let agScore = 0;
  for (const kw of AGENT_KEYWORDS) {
    if (hay.includes(kw)) {
      agScore += 7;
      if (reasons.length < 3) reasons.push(kw);
      if (agScore >= 14) break;
    }
  }

  // 3) Primary source & research quality (max 20)
  let srcScore = 0;
  const isResearch = !!item.is_research || Object.keys(item.research_ids || {}).length > 0;
  if (isResearch) {
    srcScore += 14;
    reasons.unshift("بحث علمي");
  }
  const url = String(item.url || "").toLowerCase();
  if (
    url.includes("github.com") ||
    url.includes("nature.com") ||
    url.includes("arxiv.org") ||
    url.includes("europepmc.org") ||
    url.includes("pubmed") ||
    url.includes("hl7.org") ||
    url.includes("medrxiv.org")
  ) {
    srcScore += 8;
  }
  srcScore = Math.min(srcScore, 20);

  // 4) Recency (max 25)
  let recScore = 2;
  if (item.date && todayIso) {
    const diffDays = (new Date(todayIso) - new Date(item.date)) / (1000 * 60 * 60 * 24);
    if (diffDays <= 0) {
      recScore = 25;
      reasons.unshift("اليوم");
    } else if (diffDays <= 2) {
      recScore = 20;
    } else if (diffDays <= 7) {
      recScore = 14;
    } else if (diffDays <= 14) {
      recScore = 8;
    }
  }

  // 5) Completeness (max 5)
  const compScore = (item.summary_md || item.summary) && (item.deep_md || item.deep) ? 5 : 0;

  const total = Math.min(100, clinScore + agScore + srcScore + recScore + compScore);
  return {
    score: total,
    reasons: [...new Set(reasons)].slice(0, 3),
  };
}

export function getTopSignals(items, todayIso, limit = 5) {
  return (items || [])
    .filter((it) => !it.read)
    .map((it) => ({ item: it, ...scoreItem(it, todayIso) }))
    .sort((a, b) => b.score - a.score)
    .slice(0, limit);
}
