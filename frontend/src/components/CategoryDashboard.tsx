"use client";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Loader2,
  Search,
  RefreshCw,
  ChevronLeft,
} from "lucide-react";
import { API_URL, formatNumber } from "../types/research";
interface Category {
  name: string;
  count: number;
}
interface Publication {
  title: string;
  year?: string;
  url: string;
}
export function CategoryDashboard({
  onResearch,
}: {
  onResearch: (question: string) => void;
}) {
  const [categories, setCategories] = useState<Category[]>([]);
  const [total, setTotal] = useState<number>();
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 25;
  const [publications, setPublications] = useState<Publication[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    setLoading(true);
    setError("");
    fetch(
      `${API_URL}${selected ? `/api/categories/${encodeURIComponent(selected)}/publications` : "/api/categories"}`,
      { signal: abort.signal },
    )
      .then(async (response) => {
        if (!response.ok)
          throw new Error(
            "The literature collection could not be loaded. Please retry.",
          );
        const data = await response.json();
        if (selected) setPublications(data.publications || []);
        else {
          setCategories(data.categories || []);
          setTotal(data.total_publications);
        }
      })
      .catch((failure) => {
        if (!abort.signal.aborted) setError(failure.message);
      })
      .finally(() => {
        if (!abort.signal.aborted) setLoading(false);
      });
    return () => abort.abort();
  }, [selected, reload]);
  const visibleCategories = categories.filter((category) =>
    category.name.toLowerCase().includes(filter.toLowerCase()),
  );
  const visiblePapers = publications.filter((paper) =>
    `${paper.title} ${paper.year || ""}`
      .toLowerCase()
      .includes(filter.toLowerCase()),
  );
  return (
    <div className="page-content literature-page">
      <header className="page-heading">
        <div>
          <span className="eyebrow">Literature collection</span>
          <h1>{selected || "Explore the literature"}</h1>
          <p>
            {selected
              ? "Publications indexed under this research domain."
              : "Browse the studies behind the research. Start with a biological domain."}
          </p>
        </div>
        <button
          className="button button-secondary"
          onClick={() => {
            setLoading(true);
            setReload((value) => value + 1);
          }}
          disabled={loading}
        >
          <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          Refresh
        </button>
      </header>
      {selected && (
        <button
          className="text-button back-link"
          onClick={() => {
            setLoading(true);
            setSelected("");
            setFilter("");
            setPage(1);
          }}
        >
          <ChevronLeft size={16} />
          All research domains
        </button>
      )}
      <div className="collection-toolbar">
        <label className="search-field">
          <Search size={18} />
          <input
            aria-label={
              selected ? "Filter publications" : "Find a research domain"
            }
            value={filter}
            onChange={(event) => {
              setFilter(event.target.value);
              setPage(1);
            }}
            placeholder={
              selected ? "Filter by title or year…" : "Find a research domain…"
            }
          />
        </label>
        <span className="field-hint">
          {selected
            ? `${visiblePapers.length} publications`
            : `${formatNumber(total)} indexed records · ${categories.length} domains`}
        </span>
      </div>
      {error && (
        <div className="notice notice-error" role="alert">
          {error}
        </div>
      )}
      {loading ? (
        <div className="loading-state" role="status">
          <Loader2 size={22} className="animate-spin" />
          Loading the collection…
        </div>
      ) : selected ? (
        <>
          <div className="publication-table">
            <div className="table-heading">
              <span>Publication</span>
              <span>Year</span>
              <span className="sr-only">Open</span>
            </div>
            {visiblePapers
              .slice((page - 1) * pageSize, page * pageSize)
              .map((paper, index) => (
                <a
                  className="publication-row"
                  key={`${paper.url}-${index}`}
                  href={paper.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <span>
                    <FileLabel number={(page - 1) * pageSize + index + 1} />
                    {paper.title}
                  </span>
                  <span>{paper.year || "—"}</span>
                  <ArrowUpRight size={17} />
                </a>
              ))}
            {!visiblePapers.length && (
              <div className="empty-state">
                <BookOpen size={26} />
                <h2>No publications found</h2>
                <p>Try a different title or year.</p>
              </div>
            )}
          </div>
          {visiblePapers.length > pageSize && (
            <div className="collection-pagination">
              <span>
                Showing {(page - 1) * pageSize + 1}–
                {Math.min(page * pageSize, visiblePapers.length)} of{" "}
                {visiblePapers.length.toLocaleString()}
              </span>
              <div>
                <button
                  className="button button-secondary"
                  disabled={page === 1}
                  onClick={() => setPage((value) => value - 1)}
                >
                  Previous
                </button>
                <span>
                  Page {page} of {Math.ceil(visiblePapers.length / pageSize)}
                </span>
                <button
                  className="button button-secondary"
                  disabled={page * pageSize >= visiblePapers.length}
                  onClick={() => setPage((value) => value + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          )}
          <div className="collection-footer">
            <p>
              These records belong to the indexed collection. Eligibility for
              synthesis depends on source verification.
            </p>
            <button
              className="button button-secondary"
              onClick={() =>
                onResearch(
                  `What are the consensus findings and knowledge gaps in ${selected.toLowerCase()} during spaceflight?`,
                )
              }
            >
              Research this domain
              <ArrowRight size={16} />
            </button>
          </div>
        </>
      ) : (
        <>
          <div className="domain-grid">
            {visibleCategories.map((category, index) => (
              <button
                className="domain-item"
                key={category.name}
                onClick={() => {
                  setLoading(true);
                  setSelected(category.name);
                  setFilter("");
                  setPage(1);
                }}
              >
                <span className="domain-index">
                  {(index + 1).toString().padStart(2, "0")}
                </span>
                <span className="domain-body">
                  <h2>{category.name}</h2>
                  <span>{category.count.toLocaleString()} publications</span>
                </span>
                <ArrowRight size={18} />
              </button>
            ))}
          </div>
          {!visibleCategories.length && (
            <div className="empty-state">
              <Search size={26} />
              <h2>No matching domains</h2>
              <p>Try a broader research term.</p>
            </div>
          )}
          <p className="collection-footnote">
            A publication may appear in more than one research domain.
          </p>
        </>
      )}
    </div>
  );
}
function FileLabel({ number }: { number: number }) {
  return (
    <span className="row-number">{number.toString().padStart(2, "0")}</span>
  );
}
