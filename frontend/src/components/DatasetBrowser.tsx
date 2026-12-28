import { useEffect, useState } from "react";
import { ArrowUpRight, Database, Loader2, Search } from "lucide-react";
import { API_URL } from "../types/research";

interface Dataset {
  accession: string;
  title: string;
  description: string;
  project_type: string;
  url: string;
  organisms: string[];
  materials: string[];
  missions: string[];
  factors: string[];
  assays: string[];
}
interface DatasetPage {
  total: number;
  organisms: Array<{ name: string; count: number }>;
  items: Dataset[];
}
const PAGE_SIZE = 20;

export function DatasetBrowser({ refreshKey }: { refreshKey?: string }) {
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [organism, setOrganism] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<DatasetPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    const params = new URLSearchParams({
      query,
      organism,
      page: String(page),
      page_size: String(PAGE_SIZE),
    });
    setLoading(true);
    setError("");
    fetch(`${API_URL}/api/datasets?${params}`, { signal: abort.signal })
      .then(async (response) => {
        if (!response.ok)
          throw new Error("Datasets could not be loaded. Please retry.");
        setData(await response.json());
      })
      .catch((failure) => {
        if (!abort.signal.aborted) setError(failure.message);
      })
      .finally(() => {
        if (!abort.signal.aborted) setLoading(false);
      });
    return () => abort.abort();
  }, [query, organism, page, reload, refreshKey]);
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE));
  return (
    <section className="dataset-browser">
      <div className="section-heading">
        <h2>Browse NASA datasets</h2>
        <span className="field-hint" role="status">
          {loading
            ? "Searching…"
            : data
              ? `${data.total.toLocaleString()} datasets`
              : ""}
        </span>
      </div>
      <form
        className="collection-toolbar"
        onSubmit={(event) => {
          event.preventDefault();
          setQuery(draft.trim());
          setOrganism("");
          setPage(1);
        }}
      >
        <label className="search-field">
          <Search size={18} />
          <input
            aria-label="Search NASA datasets"
            placeholder="Topic, organism, mission, or accession…"
            value={draft}
            maxLength={300}
            onChange={(event) => setDraft(event.target.value)}
          />
        </label>
        <button className="button button-secondary" type="submit">
          Search
        </button>
        <label className="dataset-filter">
          <span>Organism</span>
          <select
            value={organism}
            onChange={(event) => {
              setOrganism(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All organisms</option>
            {data?.organisms.map((item) => (
              <option key={item.name} value={item.name}>
                {item.name} ({item.count})
              </option>
            ))}
          </select>
        </label>
      </form>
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
      {!data && loading && (
        <p className="loading-state">
          <Loader2 size={20} className="animate-spin" />
          Loading datasets…
        </p>
      )}
      {data && (
        <div className="dataset-list" aria-busy={loading}>
          {data.items.map((item) => (
            <details key={item.accession}>
              <summary>
                <span className="dataset-accession">{item.accession}</span>
                <span className="dataset-title">
                  <strong>{item.title}</strong>
                  <span>
                    {[item.organisms.slice(0, 3).join(", "), item.missions[0]]
                      .filter(Boolean)
                      .join(" · ") || "Details not reported"}
                  </span>
                </span>
              </summary>
              <div className="dataset-detail">
                <p>
                  {item.description ||
                    "No description is available in the indexed metadata."}
                </p>
                <dl>
                  {(
                    [
                      ["Assays", item.assays],
                      ["Factors", item.factors],
                      ["Material", item.materials],
                      ["Mission", item.missions],
                      ["Project type", [item.project_type]],
                    ] as const
                  )
                    .filter(([, values]) => values.some(Boolean))
                    .map(([label, values]) => (
                      <div key={label}>
                        <dt>{label}</dt>
                        <dd>{values.join(", ")}</dd>
                      </div>
                    ))}
                </dl>
                <a
                  className="text-button"
                  href={item.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Open {item.accession} in NASA OSDR
                  <ArrowUpRight size={14} />
                </a>
              </div>
            </details>
          ))}
          {!data.items.length && !loading && (
            <div className="empty-state">
              <Database size={26} />
              <h3>No matching datasets</h3>
              <p>Every search word must match. Try fewer or broader terms.</p>
            </div>
          )}
        </div>
      )}
      {data && data.total > PAGE_SIZE && (
        <div className="collection-pagination">
          <span>
            Showing {(page - 1) * PAGE_SIZE + 1}–
            {Math.min(page * PAGE_SIZE, data.total)} of{" "}
            {data.total.toLocaleString()}
          </span>
          <div>
            <button
              className="button button-secondary"
              disabled={page === 1 || loading}
              onClick={() => setPage((value) => value - 1)}
            >
              Previous
            </button>
            <span>
              Page {page} of {pages}
            </span>
            <button
              className="button button-secondary"
              disabled={page >= pages || loading}
              onClick={() => setPage((value) => value + 1)}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
