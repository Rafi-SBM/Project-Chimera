export interface Evidence {
  title: string;
  year: string;
  url: string;
  journal?: string;
  pmid?: string;
  pmcid?: string;
  abstract?: string;
  source_excerpt?: string;
  identity_verification?: {
    status?: string;
    reason?: string;
    verified_at?: string;
  };
  canonical_url?: string;
}
export interface Brief {
  consensus: string;
  contradictions: string;
  knowledge_gaps: string;
  confidence: string;
}
export interface EvidenceAudit {
  is_grounded?: boolean;
  audit_status?: string;
  reflexion_note?: string;
  claim_checks?: Array<{
    claim_id: string;
    source_id: string;
    quote: string;
    supported: boolean;
  }>;
}
export interface AgentDecision {
  agent_id: string;
  action: string;
  tools: string[];
  iteration: number;
  details?: Record<string, unknown>;
}
export interface RetrievalInfo {
  strategy?: string;
  graph_candidates?: number;
  graph_nodes?: number;
  community_count?: number;
  communities?: Array<{ id: number; entities: string[] }>;
  total_ms?: number;
  timings?: Record<string, number>;
  cache_hit?: boolean;
}
export interface ResearchResult {
  brief: Brief;
  audit?: EvidenceAudit;
  evidence: Evidence[];
  agent_decisions?: AgentDecision[];
  retrieval?: RetrievalInfo;
  persona_synthesis?: { status?: string; objective?: string };
  follow_up_questions?: string[];
  highlighted_concepts?: string[];
  agent_log?: string[];
  trace_id?: string | null;
}
export interface HistoryItem {
  query: string;
  persona: string;
  timestamp: string;
}
export interface Stats {
  total_publications?: number;
  searchable_publications?: number;
  quarantined_publications?: number;
  unique_subjects?: number;
  graph_connections?: number;
  graph_nodes?: number;
  dataset_records?: number;
  cache_hit_rate?: number;
  system_status?: string;
  processed_queries?: number;
  last_query_time_ms?: number;
  llm?: {
    generation_verified?: boolean;
    provider?: string;
    model?: string;
    available?: boolean;
    last_generation_error?: string | null;
  };
  recent_metrics?: Array<{
    agent: string;
    operation: string;
    time_ms: number;
    status: string;
    timestamp: string;
  }>;
}
export const API_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
/** Raised when the API rejects a stored sign-in, so the whole workspace can react. */
export const SESSION_EXPIRED_EVENT = "chimera:session-expired";
export function reportExpiredSession(status: number) {
  if (status === 401 && localStorage.getItem("auth_token"))
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
}
export const PERSONAS = [
  "Research Scientist",
  "Mission Architect",
  "Flight Director",
  "Executive Leader",
  "Manager",
];
export const RESEARCH_STAGES = [
  {
    name: "The Orchestrator",
    label: "Research planning",
    description: "Scope the question and coordinate the review.",
  },
  {
    name: "NASA Data Source Manager",
    label: "NASA data sources",
    description: "Check available space biology datasets.",
  },
  {
    name: "The Librarian",
    label: "Literature retrieval",
    description: "Find and rank relevant publications.",
  },
  {
    name: "The Cartographer",
    label: "Evidence mapping",
    description: "Connect publications and biological entities.",
  },
  {
    name: "The Analyst",
    label: "Scientific synthesis",
    description: "Compare findings and identify gaps.",
  },
  {
    name: "The Communicator",
    label: "Audience synthesis",
    description: "Prepare a brief for the selected audience.",
  },
  {
    name: "The Reviewer",
    label: "Source review",
    description: "Review source identities and citations.",
  },
  {
    name: "The Auditor",
    label: "Grounding checks",
    description: "Validate supporting quotes against the sources.",
  },
];
export const formatNumber = (value?: number) =>
  value === undefined ? "—" : value.toLocaleString();
