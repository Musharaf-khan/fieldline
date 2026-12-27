import { useEffect, useRef, useState } from "react";
import { searchReportsByMeaning } from "../lib/api";
import type { SearchHit } from "../lib/types";

const MAX_QUERY_CHARS = 500;

export function SemanticSearch() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchHit[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      const active = abortRef.current;
      abortRef.current = null;
      active?.abort();
    };
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = query.trim().slice(0, MAX_QUERY_CHARS);
    if (!trimmed) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    setResults(null);

    try {
      const hits = await searchReportsByMeaning(trimmed, controller.signal);
      if (abortRef.current === controller) {
        setResults(hits);
      }
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (abortRef.current === controller) {
        setError("Search is not available right now.");
      }
    } finally {
      if (abortRef.current === controller) {
        setLoading(false);
      }
    }
  }

  return (
    <section className="panel stack-md" aria-labelledby="semantic-search-heading">
      <form
        className="stack-sm"
        onSubmit={(e) => void handleSubmit(e)}
        aria-labelledby="semantic-search-heading"
      >
        <label htmlFor="semantic-search-input" id="semantic-search-heading" className="panel-title">
          Search by meaning
        </label>
        <div className="row-wrap" style={{ alignItems: "stretch" }}>
          <input
            id="semantic-search-input"
            type="search"
            className="field-input"
            style={{ flex: "1 1 220px" }}
            maxLength={MAX_QUERY_CHARS}
            value={query}
            placeholder="Describe a device issue in plain words"
            onChange={(e) => setQuery(e.target.value)}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading || query.trim().length === 0}
          >
            {loading ? "Searching..." : "Search"}
          </button>
        </div>
        <span className="small muted">
          {query.length} / {MAX_QUERY_CHARS} characters. The first search can take several seconds.
        </span>
      </form>

      {loading && (
        <div className="state-box" role="status" aria-live="polite">
          <p>Searching by meaning. The first search can take several seconds.</p>
        </div>
      )}

      {!loading && error && (
        <div className="state-box state-box-error" role="alert">
          <p>{error}</p>
        </div>
      )}

      {!loading && !error && results !== null && results.length === 0 && (
        <div className="state-box" role="status">
          <p>Not enough evidence to answer.</p>
        </div>
      )}

      {!loading && !error && results !== null && results.length > 0 && (
        <ul className="stack-sm" style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {results.map((hit) => (
            <li key={hit.id} className="report-card" data-testid="semantic-result">
              <div>
                <a href={`#/reports/${encodeURIComponent(hit.id)}`} style={{ fontWeight: 700 }}>
                  Report {hit.id}
                </a>
              </div>
              <div>{hit.snippet}</div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
