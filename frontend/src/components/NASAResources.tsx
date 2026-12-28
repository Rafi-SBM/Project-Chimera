"use client";
import { useEffect, useState } from "react";
import {
  ArrowUpRight,
  CheckCircle2,
  Database,
  RefreshCw,
  BookOpen,
  Loader2,
} from "lucide-react";
import { API_URL, formatNumber, type Stats } from "../types/research";
import { DatasetBrowser } from "./DatasetBrowser";
interface SourceData {
  last_sync?: string;
  total_records?: number;
  sources: Record<
    string,
    { count: number; catalog_count?: number; status: string }
  >;
  unavailable_sources?: string[];
}
const RESOURCES = [
  {
    name: "Life Sciences Data Archive",
    label: "NASA LSDA",
    description: "Human and animal space life sciences investigations.",
    url: "https://lsda.jsc.nasa.gov/",
  },
  {
    name: "NASA Research Task Book",
    label: "Task Book",
    description:
      "Research projects, progress reports, and publication listings.",
    url: "https://taskbook.nasaprs.com/tbp/welcome.cfm",
  },
  {
    name: "NASA Technical Reports Server",
    label: "NTRS",
    description: "NASA research reports and technical literature.",
    url: "https://ntrs.nasa.gov/",
  },
  {
    name: "ISS National Laboratory",
    label: "ISS National Lab",
    description: "Research and experiments aboard the space station.",
    url: "https://www.issnationallab.org/",
  },
  {
    name: "NASA TechPort",
    label: "TechPort",
    description: "NASA technology development projects and portfolios.",
    url: "https://techport.nasa.gov/",
  },
];
export default function NASAResources({ stats }: { stats: Stats | null }) {
  const [data, setData] = useState<SourceData | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    setError("");
    setLoading(true);
    fetch(`${API_URL}/api/sources`, { signal: abort.signal })
      .then(async (response) => {
        if (!response.ok)
          throw new Error("Source information could not be loaded.");
        setData(await response.json());
      })
      .catch((failure) => {
        if (!abort.signal.aborted) setError(failure.message);
      })
      .finally(() => {
        if (!abort.signal.aborted) setLoading(false);
      });
    return () => abort.abort();
  }, [reload]);
  const refresh = async () => {
    setRefreshing(true);
    setMessage("Checking available NASA connectors. This may take a moment.");
    setError("");
    try {
      const response = await fetch(`${API_URL}/api/sources/refresh`, {
        method: "POST",
      });
      const result = await response.json();
      if (!response.ok)
        throw new Error(
          typeof result.detail === "string"
            ? result.detail
            : "The sources could not be refreshed. Please retry later.",
        );
      setData(result);
      setMessage(
        result.unavailable_sources?.length
          ? "Available connectors refreshed. Some sources could not be reached; previously indexed data remains available."
          : "Source refresh completed. Previously indexed data remains available.",
      );
    } catch (failure) {
      setMessage("");
      setError(
        failure instanceof Error ? failure.message : "Source refresh failed.",
      );
    } finally {
      setRefreshing(false);
    }
  };
  return (
    <div className="page-content sources-page">
      <header className="page-heading">
        <div>
          <span className="eyebrow">Research infrastructure</span>
          <h1>Data sources</h1>
          <p>
            Public science repositories, with a clear record of what is indexed.
          </p>
        </div>
        <button
          className="button button-secondary"
          disabled={refreshing || loading}
          onClick={refresh}
        >
          <RefreshCw size={16} className={refreshing ? "animate-spin" : ""} />
          {refreshing ? "Refreshing…" : "Refresh sources"}
        </button>
      </header>
      {message && (
        <div className="notice" role="status">
          {message}
        </div>
      )}
      {error && (
        <div className="notice notice-error" role="alert">
          {error}
          <button
            className="text-button"
            onClick={() => setReload((value) => value + 1)}
          >
            Retry
          </button>
        </div>
      )}
      <div className="coverage-strip">
        <div>
          <span>Searchable publications</span>
          <strong>{formatNumber(stats?.searchable_publications)}</strong>
        </div>
        <div>
          <span>Space biology datasets</span>
          <strong>{formatNumber(stats?.dataset_records)}</strong>
        </div>
        <div>
          <span>Records held for review</span>
          <strong>{formatNumber(stats?.quarantined_publications)}</strong>
        </div>
      </div>
      <section className="source-collections">
        <div className="section-heading">
          <h2>Indexed collections</h2>
          <span className="field-hint">
            {data?.last_sync
              ? `Last connector refresh ${new Date(data.last_sync).toLocaleString()}`
              : "Refresh time not reported"}
          </span>
        </div>
        {loading && (
          <p className="loading-state" role="status">
            <Loader2 size={20} className="animate-spin" />
            Loading source information…
          </p>
        )}
        <div className="repository-row">
          <div className="repository-icon">
            <Database size={23} />
          </div>
          <div className="repository-description">
            <div className="repository-title">
              <h3>NASA OSDR / GeneLab</h3>
              <span className="status-tag status-neutral">
                {data ? "Indexed" : "Checking"}
              </span>
            </div>
            <p>
              Spaceflight experiments and omics metadata from NASA’s Open
              Science Data Repository. GeneLab is part of the same catalog.
            </p>
            <a
              className="text-button"
              href="https://osdr.nasa.gov/bio/repo/"
              target="_blank"
              rel="noopener noreferrer"
            >
              Open repository
              <ArrowUpRight size={14} />
            </a>
          </div>
          <div className="repository-count">
            <strong>{formatNumber(data?.sources?.osdr?.count)}</strong>
            <span>datasets indexed</span>
          </div>
        </div>
        <div className="repository-row">
          <div className="repository-icon">
            <BookOpen size={23} />
          </div>
          <div className="repository-description">
            <div className="repository-title">
              <h3>PubMed / PubMed Central</h3>
              <span className="status-tag status-neutral">
                {data ? "Indexed" : "Checking"}
              </span>
            </div>
            <p>
              Publication metadata and available source text. Records with
              mismatched publication identities are excluded from synthesis.
            </p>
            <a
              className="text-button"
              href="https://pubmed.ncbi.nlm.nih.gov/"
              target="_blank"
              rel="noopener noreferrer"
            >
              Open PubMed
              <ArrowUpRight size={14} />
            </a>
          </div>
          <div className="repository-count">
            <strong>{formatNumber(data?.sources?.pmc?.count)}</strong>
            <span>records indexed</span>
          </div>
        </div>
        <div className="collection-assurance">
          <CheckCircle2 size={17} />
          <p>
            Publication identities and quote grounding are checked when a brief
            is created. Dataset metadata adds context; it does not establish a
            scientific finding.
          </p>
        </div>
      </section>
      <DatasetBrowser refreshKey={data?.last_sync} />
      <section className="external-resources">
        <div className="section-heading">
          <h2>Further research</h2>
          <span className="field-hint">
            External resources · open in a new tab
          </span>
        </div>
        <div className="external-resource-list">
          {RESOURCES.map((resource) => (
            <a
              href={resource.url}
              key={resource.name}
              target="_blank"
              rel="noopener noreferrer"
            >
              <span className="eyebrow">{resource.label}</span>
              <span>
                <strong>{resource.name}</strong>
                <span>{resource.description}</span>
              </span>
              <ArrowUpRight size={18} />
            </a>
          ))}
        </div>
      </section>
      <p className="collection-footnote">
        Project Chimera is an independent research tool using public data. It is
        not affiliated with or endorsed by NASA.
      </p>
    </div>
  );
}
