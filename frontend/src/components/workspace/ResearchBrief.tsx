import { useCallback, useState } from "react";
import {
  ArrowDownToLine,
  ArrowUpRight,
  Check,
  CheckCircle2,
  ChevronDown,
  FileText,
  Presentation,
  Mail,
  ShieldCheck,
  AlertCircle,
  ArrowRight,
} from "lucide-react";
import { BriefContent } from "../BriefContent";
import { BriefFeedback } from "./BriefFeedback";
import { Dialog } from "./Dialog";
import { type ResearchResult } from "../../types/research";

export function ResearchBrief({
  result,
  question,
  persona,
  onFollowUp,
  onExport,
  onExportError,
}: {
  result: ResearchResult;
  question: string;
  persona: string;
  onFollowUp: (question: string) => void;
  onExport: (
    format: "markdown" | "powerpoint" | "executive" | "email",
  ) => Promise<void>;
  onExportError: (message: string) => void;
}) {
  const [tab, setTab] = useState<"findings" | "review">("findings");
  const [sourceIndex, setSourceIndex] = useState<number | null>(null);
  const [exporting, setExporting] = useState(false);
  const {
    brief,
    evidence,
    audit,
    retrieval,
    agent_decisions: decisions = [],
  } = result;
  const grounded =
    audit?.is_grounded === true || audit?.audit_status === "PASSED";
  const openCitation = useCallback(
    (index: number) => {
      if (evidence[index]) setSourceIndex(index);
    },
    [evidence],
  );
  const source = sourceIndex === null ? null : evidence[sourceIndex];
  const sourceChecks =
    audit?.claim_checks?.filter(
      (check) => check.source_id === `S${(sourceIndex ?? 0) + 1}`,
    ) || [];
  const exportBrief = async (
    format: "markdown" | "powerpoint" | "executive" | "email",
  ) => {
    setExporting(true);
    try {
      await onExport(format);
    } catch {
      onExportError("The export could not be created. Please try again.");
    } finally {
      setExporting(false);
    }
  };
  return (
    <div className="brief-workspace">
      <header className="brief-heading">
        <div className="eyebrow">Research brief</div>
        <h1>{question}</h1>
        <div className="brief-metadata">
          <span>Prepared for {persona.toLowerCase()}</span>
          <span className="metadata-dot">·</span>
          <span>{evidence.length} sources</span>
          <span
            className={`status-tag ${grounded ? "status-success" : "status-caution"}`}
          >
            {grounded ? <ShieldCheck size={14} /> : <AlertCircle size={14} />}
            {grounded ? "Source checks passed" : "Needs review"}
          </span>
        </div>
      </header>
      <div className="brief-toolbar">
        <div className="view-tabs" aria-label="Brief view">
          <button
            aria-pressed={tab === "findings"}
            onClick={() => setTab("findings")}
          >
            Findings
          </button>
          <button
            aria-pressed={tab === "review"}
            onClick={() => setTab("review")}
          >
            Review & method
          </button>
        </div>
        <details className="export-menu">
          <summary
            className="button button-secondary"
            aria-label="Export research brief"
          >
            <ArrowDownToLine size={16} />
            {exporting ? "Preparing…" : "Export brief"}
            <ChevronDown size={14} />
          </summary>
          <div className="export-options">
            {(
              [
                ["markdown", "Markdown document", FileText],
                ["powerpoint", "Presentation (.pptx)", Presentation],
                ["executive", "Executive summary (.txt)", FileText],
                ["email", "Email draft (.eml)", Mail],
              ] as const
            ).map(([format, label, Icon]) => (
              <button
                key={format}
                disabled={exporting}
                onClick={(event) => {
                  event.currentTarget
                    .closest("details")
                    ?.removeAttribute("open");
                  void exportBrief(format);
                }}
              >
                <Icon size={16} />
                {label}
              </button>
            ))}
          </div>
        </details>
      </div>
      <div className="reader-layout">
        <div className="reader-main">
          {tab === "findings" ? (
            <>
              <div className="reader-note">
                <ShieldCheck size={17} />
                <p>
                  AI-assisted synthesis. Citation identities and supporting
                  quotes are checked automatically; review the original studies
                  before use.
                </p>
              </div>
              <article className="brief-article" aria-label="Research findings">
                {(
                  [
                    ["01", "Consensus findings", brief.consensus],
                    ["02", "Differences & limitations", brief.contradictions],
                    ["03", "Open questions", brief.knowledge_gaps],
                  ] as const
                ).map(([number, title, text]) => (
                  <section className="finding-section" key={number}>
                    <div className="section-kicker">
                      {number}
                      <span />
                    </div>
                    <h2>{title}</h2>
                    <BriefContent
                      text={text}
                      concepts={result.highlighted_concepts}
                      onCitation={openCitation}
                    />
                  </section>
                ))}
              </article>
              {!!result.follow_up_questions?.length && (
                <section className="follow-up-section">
                  <h2>Continue the investigation</h2>
                  <div className="follow-up-list">
                    {result.follow_up_questions.map((question) => (
                      <button
                        key={question}
                        onClick={() => onFollowUp(question)}
                      >
                        {question}
                        <ArrowRight size={17} />
                      </button>
                    ))}
                  </div>
                </section>
              )}
              {result.trace_id && (
                <BriefFeedback
                  key={result.trace_id}
                  traceId={result.trace_id}
                  question={question}
                  persona={persona}
                />
              )}
            </>
          ) : (
            <div className="review-content">
              <div className={`review-banner ${grounded ? "passed" : ""}`}>
                {grounded ? (
                  <CheckCircle2 size={22} />
                ) : (
                  <AlertCircle size={22} />
                )}
                <div>
                  <h2>
                    {grounded
                      ? "Automated source checks passed"
                      : "This brief needs further review"}
                  </h2>
                  <p>
                    {audit?.reflexion_note ||
                      "No detailed grounding note was returned for this brief."}
                  </p>
                </div>
              </div>
              <section className="review-section">
                <h2>Claim grounding</h2>
                <p className="muted">
                  These excerpts were checked against the source text. A
                  matching quote does not replace a scientific review.
                </p>
                {audit?.claim_checks?.length ? (
                  <div className="claim-list">
                    {audit.claim_checks.map((check, index) => (
                      <div className="claim-check" key={index}>
                        <div className="claim-label">
                          <span>{check.claim_id}</span>
                          <button
                            className="text-button"
                            onClick={() => {
                              const number =
                                Number(check.source_id.replace("S", "")) - 1;
                              if (evidence[number]) setSourceIndex(number);
                            }}
                          >
                            {check.source_id}
                            <ArrowUpRight size={13} />
                          </button>
                          <span
                            className={`status-tag ${check.supported ? "status-success" : "status-caution"}`}
                          >
                            {check.supported ? "Quote matched" : "Unconfirmed"}
                          </span>
                        </div>
                        <blockquote>{check.quote}</blockquote>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="empty-inline">No claim checks were returned.</p>
                )}
              </section>
              <section className="review-section">
                <h2>Retrieval & synthesis</h2>
                <dl className="method-list">
                  <div>
                    <dt>Retrieval strategy</dt>
                    <dd>
                      {retrieval?.strategy?.replaceAll("_", " ") ||
                        "Not reported"}
                    </dd>
                  </div>
                  <div>
                    <dt>Retrieval time</dt>
                    <dd>
                      {retrieval?.total_ms === undefined
                        ? "Not reported"
                        : `${retrieval.total_ms.toFixed(1)} ms`}
                    </dd>
                  </div>
                  <div>
                    <dt>Graph candidates</dt>
                    <dd>{retrieval?.graph_candidates ?? "Not reported"}</dd>
                  </div>
                  <div>
                    <dt>Research audience</dt>
                    <dd>{persona}</dd>
                  </div>
                  <div>
                    <dt>Reported confidence</dt>
                    <dd>{brief.confidence || "Not reported"}</dd>
                  </div>
                  <div>
                    <dt>Audience synthesis</dt>
                    <dd>
                      {result.persona_synthesis?.status || "Not reported"}
                    </dd>
                  </div>
                </dl>
                {result.persona_synthesis?.objective && (
                  <p className="muted">{result.persona_synthesis.objective}</p>
                )}
              </section>
              <section className="review-section">
                <h2>Research decisions</h2>
                <ol className="decision-list">
                  {decisions.map((decision, index) => (
                    <li key={index}>
                      <span className="eyebrow">
                        {decision.agent_id.replaceAll("_", " ")} · Pass{" "}
                        {decision.iteration}
                      </span>
                      <p>{decision.action}</p>
                      <span className="field-hint">
                        {decision.tools.join(" · ").replaceAll("_", " ")}
                      </span>
                    </li>
                  ))}
                </ol>
                {!decisions.length && (
                  <p className="muted">No decision trace was returned.</p>
                )}
              </section>
            </div>
          )}
        </div>
        <aside className="evidence-rail" aria-label="Supporting sources">
          <div className="rail-heading">
            <h2>Source evidence</h2>
            <span>{evidence.length.toString().padStart(2, "0")}</span>
          </div>
          <p className="field-hint">
            Inspect a citation to read its source excerpt.
          </p>
          <ol className="source-list">
            {evidence.map((item, index) => (
              <li key={`${item.url}-${index}`}>
                <button
                  className="source-card"
                  onClick={() => setSourceIndex(index)}
                >
                  <span className="source-number">{index + 1}</span>
                  <span className="source-card-body">
                    <span className="source-meta">
                      {item.year || "Year unavailable"}
                      {item.journal ? ` · ${item.journal}` : ""}
                    </span>
                    <span className="source-title">{item.title}</span>
                    <span className="source-link">
                      Review source
                      <ArrowUpRight size={13} />
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
          {!evidence.length && (
            <p className="muted">No supporting sources were returned.</p>
          )}
        </aside>
      </div>
      {source && (
        <Dialog
          title={`Source ${sourceIndex! + 1}`}
          wide
          onClose={() => setSourceIndex(null)}
        >
          <div className="source-detail">
            <div className="source-detail-meta">
              {source.journal || "Publication"} ·{" "}
              {source.year || "Year unavailable"}
            </div>
            <h3>{source.title}</h3>
            <div className="source-identifiers">
              {source.pmid && <span>PMID {source.pmid}</span>}
              {source.pmcid && <span>{source.pmcid}</span>}
              <span
                className={`status-tag ${source.identity_verification?.status === "verified" ? "status-success" : "status-neutral"}`}
              >
                {source.identity_verification?.status === "verified" && (
                  <Check size={13} />
                )}
                {source.identity_verification?.status === "verified"
                  ? "PubMed identity verified"
                  : "Identity check: " +
                    (source.identity_verification?.status || "not reported")}
              </span>
            </div>
            <h4>Retrieved source excerpt</h4>
            <div className="source-excerpt">
              {source.source_excerpt ||
                source.abstract ||
                "No source excerpt was returned. Open the original publication to read the study."}
            </div>
            {sourceChecks.length > 0 && (
              <section className="source-quotes">
                <h4>Quotes used in this brief</h4>
                {sourceChecks.map((check, index) => (
                  <blockquote key={index}>
                    {check.quote}
                    <span>
                      {check.claim_id} ·{" "}
                      {check.supported ? "Quote matched" : "Unconfirmed"}
                    </span>
                  </blockquote>
                ))}
              </section>
            )}
            <a
              className="button button-primary"
              href={source.canonical_url || source.url}
              target="_blank"
              rel="noopener noreferrer"
            >
              Open original publication
              <ArrowUpRight size={16} />
            </a>
          </div>
        </Dialog>
      )}
    </div>
  );
}
