"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity as ActivityIcon,
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Check,
  ChevronDown,
  Database,
  FileText,
  FlaskConical,
  Menu,
  Network,
  Plus,
  Search,
  ShieldCheck,
  UserRound,
  LogOut,
  AlertCircle,
  CircleHelp,
  X,
} from "lucide-react";
import { CategoryDashboard } from "./components/CategoryDashboard";
import { ChatBot } from "./components/ChatBot";
import { Login } from "./components/Login";
import NASAResources from "./components/NASAResources";
import { ResearchGraph } from "./components/ResearchGraph";
import { Dialog } from "./components/workspace/Dialog";
import { ResearchBrief } from "./components/workspace/ResearchBrief";
import { Activity, ResearchProgress } from "./components/workspace/Activity";
import { useResearch } from "./hooks/useResearch";
import {
  API_URL,
  PERSONAS,
  SESSION_EXPIRED_EVENT,
  formatNumber,
  type HistoryItem,
  type Stats,
} from "./types/research";
import { exportPresentation } from "./services/exportBrief";

type View = "research" | "literature" | "graph" | "sources" | "activity";
const NAVIGATION = [
  { id: "research", label: "Research workspace", icon: FlaskConical },
  { id: "literature", label: "Literature", icon: BookOpen },
  { id: "graph", label: "Evidence graph", icon: Network },
  { id: "sources", label: "Data sources", icon: Database },
  { id: "activity", label: "Activity", icon: ActivityIcon },
] as const;
const EXAMPLES = [
  {
    topic: "Bone & muscle",
    question: "How does microgravity affect bone loss in mice?",
  },
  {
    topic: "Radiation biology",
    question: "How does space radiation affect cellular oxidative stress?",
  },
  {
    topic: "Plant physiology",
    question:
      "What are the conflicting findings regarding plant photosynthesis in space?",
  },
];
function ChimeraMark() {
  return (
    <svg viewBox="0 0 36 36" fill="none" aria-hidden="true">
      <circle cx="18" cy="18" r="3.5" fill="currentColor" />
      <ellipse
        cx="18"
        cy="18"
        rx="15"
        ry="6.8"
        stroke="currentColor"
        strokeWidth="1.3"
        transform="rotate(-45 18 18)"
      />
      <ellipse
        cx="18"
        cy="18"
        rx="15"
        ry="6.8"
        stroke="currentColor"
        strokeWidth="1.3"
        transform="rotate(45 18 18)"
      />
      <circle cx="29" cy="7" r="2.5" fill="currentColor" />
    </svg>
  );
}
function download(content: string, filename: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export default function App() {
  const [view, setView] = useState<View>("research");
  const [menuOpen, setMenuOpen] = useState(false);
  const [showLogin, setShowLogin] = useState(false);
  const [showGuide, setShowGuide] = useState(false);
  const [userEmail, setUserEmail] = useState("");
  const [authToken, setAuthToken] = useState("");
  const [stats, setStats] = useState<Stats | null>(null);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [question, setQuestion] = useState("");
  const [persona, setPersona] = useState("Research Scientist");
  const [researchQuestion, setResearchQuestion] = useState("");
  const [researchPersona, setResearchPersona] = useState("Research Scientist");
  const [exportError, setExportError] = useState("");
  const [graphQuery, setGraphQuery] = useState("space biology");
  const [graphDraft, setGraphDraft] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const token = localStorage.getItem("auth_token");
    if (!token) return;
    const abort = new AbortController();
    fetch(`${API_URL}/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: abort.signal,
    })
      .then(async (response) => {
        if (!response.ok) {
          if (response.status === 401 || response.status === 403) {
            localStorage.removeItem("auth_token");
            localStorage.removeItem("user_email");
          }
          return;
        }
        const profile = await response.json();
        setAuthToken(token);
        setUserEmail(profile.email);
        if (PERSONAS.includes(profile.preferred_persona))
          setPersona(profile.preferred_persona);
      })
      .catch(() => {});
    return () => abort.abort();
  }, []);
  useEffect(() => {
    const key = `chimera-history:${userEmail || "guest"}`;
    try {
      const saved = JSON.parse(localStorage.getItem(key) || "[]");
      setHistory(
        Array.isArray(saved)
          ? saved
              .filter(
                (item) =>
                  typeof item.query === "string" &&
                  typeof item.persona === "string",
              )
              .slice(0, 30)
          : [],
      );
    } catch {
      setHistory([]);
    }
    if (!authToken) return;
    const abort = new AbortController();
    fetch(`${API_URL}/api/history`, {
      headers: { Authorization: `Bearer ${authToken}` },
      signal: abort.signal,
    })
      .then(async (response) => {
        if (response.ok) {
          const data = await response.json();
          setHistory(data.items || []);
        }
      })
      .catch(() => {});
    return () => abort.abort();
  }, [userEmail, authToken]);
  useEffect(() => {
    const abort = new AbortController();
    const refresh = async () => {
      try {
        const response = await fetch(`${API_URL}/api/stats`, {
          signal: abort.signal,
        });
        if (!response.ok) throw new Error("Unavailable");
        const data = await response.json();
        setStats(data);
        setConnected(true);
      } catch {
        if (!abort.signal.aborted) setConnected(false);
      }
    };
    void refresh();
    const interval = setInterval(refresh, 15000);
    return () => {
      abort.abort();
      clearInterval(interval);
    };
  }, []);
  useEffect(() => {
    const expire = () => {
      localStorage.removeItem("auth_token");
      localStorage.removeItem("user_email");
      setUserEmail("");
      setAuthToken("");
      setShowLogin(true);
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, expire);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, expire);
  }, []);
  const recordHistory = useCallback(
    (query: string, usedPersona: string) => {
      setHistory((previous) => {
        const items = [
          { query, persona: usedPersona, timestamp: new Date().toISOString() },
          ...previous.filter(
            (item) => item.query !== query || item.persona !== usedPersona,
          ),
        ].slice(0, 30);
        localStorage.setItem(
          `chimera-history:${userEmail || "guest"}`,
          JSON.stringify(items),
        );
        return items;
      });
    },
    [userEmail],
  );
  const research = useResearch(recordHistory);
  const navigate = (next: View) => {
    if (next === "graph" && research.result && researchQuestion) {
      setGraphQuery(researchQuestion);
      setGraphDraft(researchQuestion);
    }
    setView(next);
    setMenuOpen(false);
    window.scrollTo({ top: 0 });
  };
  const start = (query = question, audience = persona) => {
    setResearchQuestion(query);
    setResearchPersona(audience);
    setQuestion(query);
    setPersona(audience);
    setExportError("");
    navigate("research");
    void research.run(query, audience);
  };
  const newResearch = () => {
    research.reset();
    setQuestion("");
    setResearchQuestion("");
    setExportError("");
    navigate("research");
    setTimeout(() => inputRef.current?.focus(), 0);
  };
  const fillExample = (text: string) => {
    setQuestion(text);
    inputRef.current?.focus();
  };
  const signOut = () => {
    localStorage.removeItem("auth_token");
    localStorage.removeItem("user_email");
    setUserEmail("");
    setAuthToken("");
  };
  const onExport = async (
    format: "markdown" | "powerpoint" | "executive" | "email",
  ) => {
    const result = research.result;
    if (!result) return;
    const { brief, evidence, audit } = result;
    if (format === "powerpoint") {
      await exportPresentation(
        researchQuestion,
        researchPersona,
        brief,
        evidence,
      );
      return;
    }
    const sourceText = evidence
      .map(
        (source, index) =>
          `[${index + 1}] ${source.title} (${source.year})${source.pmid ? ` · PMID ${source.pmid}` : ""}\n${source.canonical_url || source.url}`,
      )
      .join("\n\n");
    const findings = `## Consensus findings\n${brief.consensus}\n\n## Differences & limitations\n${brief.contradictions}\n\n## Open questions\n${brief.knowledge_gaps}`;
    const note =
      "AI-assisted research support. Review the original studies before use.";
    const stem = researchQuestion.replace(/[^a-z0-9]+/gi, "_").slice(0, 80);
    if (format === "markdown") {
      const checks =
        audit?.claim_checks
          ?.map(
            (check) =>
              `- ${check.claim_id} / ${check.source_id}: ${check.supported ? "Quote matched" : "Unconfirmed"} — "${check.quote}"`,
          )
          .join("\n") || "No claim checks returned.";
      download(
        `# ${researchQuestion}\n\nAudience: ${researchPersona}\nSource checks: ${audit?.audit_status || "Not reported"}\nConfidence: ${brief.confidence}\n\n${findings}\n\n## Sources\n${sourceText}\n\n## Automated review\n${audit?.reflexion_note || ""}\n\n${checks}\n\n${note}`,
        `${stem}-brief.md`,
        "text/markdown",
      );
    } else if (format === "executive") {
      download(
        `RESEARCH SUMMARY\nProject Chimera\n${new Date().toLocaleDateString()}\nAudience: ${researchPersona}\nQuestion: ${researchQuestion}\n\n${findings.replace(/^## /gm, "")}\n\nSOURCES\n${sourceText}\n\n${note}`,
        `${stem}-summary.txt`,
        "text/plain",
      );
    } else {
      download(
        `MIME-Version: 1.0\r\nContent-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: 8bit\r\nSubject: Research brief: ${researchQuestion.replace(/[\r\n]/g, " ")}\r\n\r\nResearch question: ${researchQuestion}\nAudience: ${researchPersona}\n\n${findings.replace(/^## /gm, "")}\n\nSOURCES\n${sourceText}\n\n${note}`,
        `${stem}-draft.eml`,
        "message/rfc822",
      );
    }
  };
  const navContent = (
    <>
      <div className="brand">
        <span className="brand-mark">
          <ChimeraMark />
        </span>
        <span>
          <strong>CHIMERA</strong>
          <span>SPACE BIOLOGY</span>
        </span>
      </div>
      <button
        className="new-research-button"
        onClick={newResearch}
        disabled={research.running}
      >
        <Plus size={18} />
        New research
      </button>
      <span className="nav-group-label">Workspace</span>
      <nav aria-label="Main navigation">
        {NAVIGATION.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            className={`nav-item ${view === id ? "selected" : ""}`}
            aria-current={view === id ? "page" : undefined}
            onClick={() => navigate(id)}
          >
            <Icon size={18} strokeWidth={1.7} />
            <span>{label}</span>
            {id === "activity" && research.running && (
              <span className="nav-running-dot" />
            )}
          </button>
        ))}
      </nav>
      <div className="sidebar-collection">
        <div className="sidebar-collection-icon">
          <BookOpen size={20} />
        </div>
        <span className="eyebrow">The research library</span>
        <strong>
          {formatNumber(stats?.searchable_publications)}
          <span> searchable papers</span>
        </strong>
        <p>
          Public literature.
          <br />
          Traceable evidence.
        </p>
        <button onClick={() => navigate("sources")}>
          View data sources
          <ArrowUpRight size={14} />
        </button>
      </div>
      <div className="sidebar-footer">
        <button
          onClick={() => {
            setMenuOpen(false);
            setShowGuide(true);
          }}
        >
          <CircleHelp size={17} />
          Workspace guide
          <ArrowUpRight size={14} />
        </button>
        <div className="sidebar-service">
          <i
            className={
              connected === true
                ? "online"
                : connected === false
                  ? "offline"
                  : ""
            }
          />
          <span>
            {connected === true
              ? "Local service connected"
              : connected === false
                ? "Local service unavailable"
                : "Connecting to local service"}
          </span>
        </div>
        <span className="sidebar-version">
          PROJECT CHIMERA · RESEARCH SUPPORT
        </span>
      </div>
    </>
  );
  const hasResult = Boolean(research.result);
  return (
    <div className="workspace-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <aside className="workspace-sidebar">{navContent}</aside>
      <div className="workspace-body">
        <header className="workspace-topbar">
          <div className="topbar-location">
            <button
              className="icon-button mobile-menu-button"
              aria-label="Open navigation"
              onClick={() => setMenuOpen(true)}
            >
              <Menu size={21} />
            </button>
            <span className="topbar-workspace">Workspace</span>
            <span className="breadcrumb-separator">/</span>
            <span>{NAVIGATION.find((item) => item.id === view)?.label}</span>
          </div>
          <div className="topbar-actions">
            <span className="environment-label">
              <span />
              Local workspace
            </span>
            {userEmail ? (
              <details className="account-menu">
                <summary className="account-trigger">
                  <span className="avatar">{userEmail[0].toUpperCase()}</span>
                  <span>{userEmail}</span>
                  <ChevronDown size={14} />
                </summary>
                <div className="account-options">
                  <p>{userEmail}</p>
                  <button onClick={signOut}>
                    <LogOut size={16} />
                    Sign out
                  </button>
                </div>
              </details>
            ) : (
              <button
                className="sign-in-button"
                onClick={() => setShowLogin(true)}
              >
                <UserRound size={16} />
                Sign in
              </button>
            )}
          </div>
        </header>
        <main id="main-content" ref={mainRef} tabIndex={-1}>
          {connected === false && (
            <div className="service-notice" role="status">
              <AlertCircle size={16} />
              <p>
                The research service is unavailable. Reconnect it to create
                briefs or browse the collection. Your browser history is still
                available.
              </p>
            </div>
          )}
          {connected && stats?.llm?.last_generation_error && (
            <div className="service-notice" role="status">
              <AlertCircle size={16} />
              <p>
                The analysis model{" "}
                {stats.llm.model ? `(${stats.llm.model}) ` : ""}is not
                responding: {stats.llm.last_generation_error}. You can still
                browse literature, datasets, and the evidence graph. New briefs
                will list sources without a synthesis until it recovers.
              </p>
            </div>
          )}
          {view === "research" && (
            <div
              className={`page-content research-page ${hasResult ? "has-result" : ""}`}
            >
              {research.error && (
                <div className="notice notice-error" role="alert">
                  <AlertCircle size={18} />
                  <span>{research.error}</span>
                </div>
              )}
              {exportError && (
                <div className="notice notice-error" role="alert">
                  {exportError}
                  <button
                    className="icon-button"
                    aria-label="Dismiss export error"
                    onClick={() => setExportError("")}
                  >
                    <X size={16} />
                  </button>
                </div>
              )}
              {research.running ? (
                <>
                  <header className="page-heading">
                    <div>
                      <span className="eyebrow">
                        Research brief · {researchPersona}
                      </span>
                      <h1 className="running-question">{researchQuestion}</h1>
                    </div>
                  </header>
                  <div className="running-layout">
                    <ResearchProgress
                      logs={research.logs}
                      running
                      startedAt={research.startedAt}
                      onStop={research.stop}
                    />
                    <aside className="running-context">
                      <span className="eyebrow">From question to evidence</span>
                      <h2>Following the evidence.</h2>
                      <p>
                        The brief brings together consensus, conflicting
                        findings, and open questions, with links back to the
                        source studies.
                      </p>
                      <div>
                        <ShieldCheck size={22} />
                        <p>
                          Source identities and supporting quotes are checked
                          before the brief is returned.
                        </p>
                      </div>
                      <button
                        className="text-button"
                        onClick={() => navigate("activity")}
                      >
                        View run activity
                        <ArrowRight size={16} />
                      </button>
                    </aside>
                  </div>
                </>
              ) : research.result ? (
                <ResearchBrief
                  key={`${researchQuestion}:${researchPersona}`}
                  result={research.result}
                  question={researchQuestion}
                  persona={researchPersona}
                  onFollowUp={(text) => start(text)}
                  onExport={onExport}
                  onExportError={setExportError}
                />
              ) : (
                <>
                  <header className="page-heading research-home-heading">
                    <div>
                      <span className="eyebrow">Your research workspace</span>
                      <h1>Space biology research</h1>
                      <p>Trace findings back to the studies behind them.</p>
                    </div>
                    <span className="collection-label">
                      <BookOpen size={15} />
                      Open science, connected
                    </span>
                  </header>
                  {research.stopped && (
                    <div className="notice" role="status">
                      Research stopped. Your question is ready to edit or run
                      again.
                    </div>
                  )}
                  <div className="research-start-layout">
                    <section className="question-composer">
                      <div className="composer-heading">
                        <span className="small-section-number">01 /</span>
                        <h2>Start with a question</h2>
                      </div>
                      <form
                        onSubmit={(event) => {
                          event.preventDefault();
                          start();
                        }}
                      >
                        <label className="sr-only" htmlFor="research-question">
                          Research question
                        </label>
                        <textarea
                          id="research-question"
                          ref={inputRef}
                          value={question}
                          maxLength={2000}
                          onChange={(event) => setQuestion(event.target.value)}
                          placeholder="What would you like to understand about life in space?"
                          onKeyDown={(event) => {
                            if (
                              event.key === "Enter" &&
                              (event.metaKey || event.ctrlKey)
                            ) {
                              event.preventDefault();
                              start();
                            }
                          }}
                          rows={4}
                        />
                        <div className="composer-controls">
                          <label htmlFor="research-audience">
                            <span>Prepare brief for</span>
                            <select
                              id="research-audience"
                              value={persona}
                              onChange={(event) =>
                                setPersona(event.target.value)
                              }
                            >
                              {PERSONAS.map((value) => (
                                <option key={value}>{value}</option>
                              ))}
                            </select>
                          </label>
                          <button
                            className="button button-primary"
                            disabled={!question.trim()}
                            type="submit"
                          >
                            Create research brief
                            <ArrowRight size={17} />
                          </button>
                        </div>
                        <div className="composer-footnote">
                          <span>
                            <ShieldCheck size={14} />
                            Citations & source checks included
                          </span>
                          <span>⌘ / Ctrl + Enter</span>
                        </div>
                      </form>
                      <div className="question-examples">
                        <div className="eyebrow">A few starting points</div>
                        {EXAMPLES.map((example) => (
                          <button
                            key={example.topic}
                            onClick={() => fillExample(example.question)}
                          >
                            <span className="example-topic">
                              {example.topic}
                            </span>
                            <span>{example.question}</span>
                            <ArrowUpRight size={16} />
                          </button>
                        ))}
                      </div>
                    </section>
                    <aside className="collection-overview">
                      <div className="collection-overview-top">
                        <span className="eyebrow">Connected knowledge</span>
                        <span className="collection-overview-index">02 /</span>
                      </div>
                      <h2>
                        A library built for
                        <br />
                        space biology.
                      </h2>
                      <p>
                        Publications, biological relationships, and NASA
                        experiment metadata in one place.
                      </p>
                      <dl>
                        <div>
                          <dt>Searchable publications</dt>
                          <dd>
                            {formatNumber(stats?.searchable_publications)}
                          </dd>
                        </div>
                        <div>
                          <dt>Space biology datasets</dt>
                          <dd>{formatNumber(stats?.dataset_records)}</dd>
                        </div>
                        <div>
                          <dt>Research subjects</dt>
                          <dd>{formatNumber(stats?.unique_subjects)}</dd>
                        </div>
                      </dl>
                      <button
                        className="collection-explore"
                        onClick={() => navigate("literature")}
                      >
                        Explore the collection
                        <ArrowRight size={17} />
                      </button>
                      <div className="collection-provenance">
                        <span>PUBLIC DATA FROM</span>
                        <div>
                          <span>NASA OSDR</span>
                          <span>GeneLab</span>
                          <span>PubMed</span>
                        </div>
                      </div>
                    </aside>
                  </div>
                  <section className="recent-research">
                    <div className="section-heading">
                      <h2>Recent research</h2>
                      <span className="field-hint">
                        {userEmail
                          ? "Your account history"
                          : "Saved in this browser"}
                      </span>
                    </div>
                    {history.length ? (
                      <div className="history-table">
                        {history.slice(0, 5).map((item, index) => (
                          <button
                            key={`${item.query}:${item.persona}:${index}`}
                            onClick={() => start(item.query, item.persona)}
                            title="Reopen research with the same audience"
                          >
                            <FileText size={18} />
                            <span>
                              <strong>{item.query}</strong>
                              <span>{item.persona}</span>
                            </span>
                            <time dateTime={item.timestamp}>
                              {new Date(item.timestamp).toLocaleDateString(
                                undefined,
                                { month: "short", day: "numeric" },
                              )}
                            </time>
                            <ArrowUpRight size={16} />
                          </button>
                        ))}
                      </div>
                    ) : (
                      <div className="history-empty">
                        <span className="history-empty-icon">
                          <FileText size={22} strokeWidth={1.5} />
                        </span>
                        <div>
                          <h3>Your investigation starts here</h3>
                          <p>
                            Completed research will appear here so you can
                            return to a question.
                          </p>
                        </div>
                      </div>
                    )}
                  </section>
                  <footer className="workspace-footnote">
                    <span>Built for careful inquiry.</span>
                    <p>
                      AI-assisted synthesis · Verify findings against original
                      sources.
                    </p>
                  </footer>
                </>
              )}
            </div>
          )}
          {view === "literature" && (
            <CategoryDashboard
              onResearch={(text) => {
                research.reset();
                setQuestion(text);
                navigate("research");
                setTimeout(() => inputRef.current?.focus(), 0);
              }}
            />
          )}
          {view === "sources" && <NASAResources stats={stats} />}
          {view === "graph" && (
            <div className="page-content graph-page">
              <header className="page-heading">
                <div>
                  <span className="eyebrow">Connected evidence</span>
                  <h1>Evidence graph</h1>
                  <p>
                    Explore how publications connect to organisms, stressors,
                    and biological entities.
                  </p>
                </div>
              </header>
              <form
                className="graph-search"
                onSubmit={(event) => {
                  event.preventDefault();
                  setGraphQuery(graphDraft.trim() || "space biology");
                }}
              >
                <label className="search-field">
                  <Search size={18} />
                  <input
                    aria-label="Search evidence graph"
                    placeholder="Search a biological concept, organism, or research question…"
                    value={graphDraft}
                    onChange={(event) => setGraphDraft(event.target.value)}
                    maxLength={2000}
                  />
                </label>
                <button className="button button-primary" type="submit">
                  Explore
                  <ArrowRight size={16} />
                </button>
              </form>
              <ResearchGraph query={graphQuery} />
              <p className="collection-footnote">
                Relationships reflect entity mentions and indexed metadata. They
                do not establish causation.
              </p>
            </div>
          )}
          {view === "activity" && (
            <Activity
              logs={research.logs}
              running={research.running}
              startedAt={research.startedAt}
              stats={stats}
              onStop={research.stop}
            />
          )}
        </main>
        {view === "research" && research.result && (
          <ChatBot
            key={`${userEmail}:${researchQuestion}:${researchPersona}`}
            context={{
              brief: research.result.brief,
              evidence: research.result.evidence,
            }}
            searchQuery={researchQuestion}
            identity={userEmail || "guest"}
          />
        )}
      </div>
      {showLogin && (
        <Dialog
          title="Your research account"
          onClose={() => setShowLogin(false)}
        >
          <Login
            onLoginSuccess={(token, email) => {
              setAuthToken(token);
              setUserEmail(email);
              setShowLogin(false);
            }}
          />
        </Dialog>
      )}
      {menuOpen && (
        <Dialog title="Workspace navigation" onClose={() => setMenuOpen(false)}>
          <div className="mobile-navigation">{navContent}</div>
        </Dialog>
      )}
      {showGuide && (
        <Dialog
          title="Working with Chimera"
          onClose={() => setShowGuide(false)}
        >
          <div className="workspace-guide">
            <p>
              Chimera brings public space biology literature and NASA dataset
              metadata into an evidence-backed research workspace.
            </p>
            <ol>
              <li>
                <Search size={19} />
                <div>
                  <h3>Ask a focused question</h3>
                  <p>
                    Include an organism, exposure, or biological process, then
                    choose who the brief is for.
                  </p>
                </div>
              </li>
              <li>
                <BookOpen size={19} />
                <div>
                  <h3>Read the evidence</h3>
                  <p>
                    Compare consensus, limitations, and open questions. Select a
                    numbered citation to inspect the source excerpt and open the
                    original study.
                  </p>
                </div>
              </li>
              <li>
                <Check size={19} />
                <div>
                  <h3>Review before you use</h3>
                  <p>
                    Open Review & method to inspect automated quote checks and
                    research decisions. Export your brief or ask a follow-up
                    about its sources.
                  </p>
                </div>
              </li>
            </ol>
            <p className="field-hint">
              An independent research tool. Not affiliated with or endorsed by
              NASA. Guest history stays in this browser; signing in enables
              account history.
            </p>
          </div>
        </Dialog>
      )}
    </div>
  );
}
