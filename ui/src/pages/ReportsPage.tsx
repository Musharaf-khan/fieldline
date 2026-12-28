import { useCallback, useEffect, useMemo, useState } from "react";
import { SemanticSearch } from "../components/SemanticSearch";
import { EmptyState, ErrorState, LoadingState } from "../components/StateBox";
import { loadReports } from "../lib/api";
import { formatStatus } from "../lib/format";
import { buildReportsHash, replaceHash, saveLastReportsHash } from "../lib/router";
import { readSavedCorrections } from "../lib/storage";
import type { Meta, ReportRow, ReviewStatus } from "../lib/types";

const PAGE_SIZE = 50;

interface ReportsPageProps {
  meta: Meta | null;
  query: URLSearchParams;
  isStatic: boolean;
}

function statusBadgeClass(status: ReviewStatus): string {
  if (status === "approved") return "badge badge-ok";
  if (status === "corrected") return "badge badge-info";
  return "badge badge-warn";
}

export function ReportsPage({ meta, query, isStatic }: ReportsPageProps) {
  const [reports, setReports] = useState<ReportRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const searchText = query.get("q") ?? "";
  const selectedCode = query.get("code") ?? "";
  const selectedStatus = query.get("status") ?? "";
  const rawPage = Number.parseInt(query.get("page") ?? "1", 10);
  const currentPage = Number.isFinite(rawPage) && rawPage >= 1 ? rawPage : 1;

  const fetchList = useCallback((signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    loadReports(signal)
      .then((rows) => {
        setReports(rows);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Could not load reports.");
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    saveLastReportsHash(buildReportsHash(query));
  }, [query]);

  useEffect(() => {
    const controller = new AbortController();
    fetchList(controller.signal);
    return () => controller.abort();
  }, [fetchList]);

  const savedMap = useMemo(() => (isStatic ? readSavedCorrections() : {}), [isStatic, reports]);

  const effectiveReports = useMemo(() => {
    if (!reports) return [];
    return reports.map((r) => {
      const saved = savedMap[r.id];
      if (!saved) return r;
      return {
        ...r,
        review_status: (saved.action === "approve" ? "approved" : "corrected") as ReviewStatus,
      };
    });
  }, [reports, savedMap]);

  const codeOptions = useMemo(() => {
    const set = new Set<string>(meta?.code_list ?? []);
    for (const r of effectiveReports) {
      for (const c of r.problem_codes) set.add(c);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [meta, effectiveReports]);

  const filtered = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return effectiveReports.filter((row) => {
      if (selectedCode && !row.problem_codes.includes(selectedCode)) {
        return false;
      }
      if (selectedStatus && row.review_status !== selectedStatus) {
        return false;
      }
      if (q) {
        const hay = `${row.brand} ${row.manufacturer} ${row.snippet}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [effectiveReports, searchText, selectedCode, selectedStatus]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const startIdx = (safePage - 1) * PAGE_SIZE;
  const pageRows = filtered.slice(startIdx, startIdx + PAGE_SIZE);

  function updateParams(patch: Record<string, string>) {
    const next = new URLSearchParams(query.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (!v) next.delete(k);
      else next.set(k, v);
    }
    replaceHash(buildReportsHash(next));
  }

  function clearFilters() {
    replaceHash("#/");
  }

  const hasFilters = Boolean(searchText.trim() || selectedCode || selectedStatus);

  return (
    <div className="stack-md">
      <div className="page-header">
        <h1 className="page-title">Reports</h1>
        {!loading && !error && reports && (
          <span className="muted" data-testid="match-count">
            {filtered.length === reports.length
              ? `${filtered.length} ${filtered.length === 1 ? "report" : "reports"}`
              : `${filtered.length} of ${reports.length} reports match`}
          </span>
        )}
      </div>

      {!isStatic && <SemanticSearch />}

      <form
        className="filters-bar"
        aria-label="Filter reports"
        onSubmit={(e) => e.preventDefault()}
      >
        <div className="filter-group">
          <label htmlFor="filter-q">Search brand, manufacturer, or snippet</label>
          <input
            id="filter-q"
            type="search"
            className="field-input"
            value={searchText}
            placeholder="e.g. Baxter, Alaris, air-in-line"
            onChange={(e) => updateParams({ q: e.target.value, page: "" })}
          />
        </div>

        <div className="filter-group">
          <label htmlFor="filter-code">Problem code</label>
          <select
            id="filter-code"
            className="field-select"
            value={selectedCode}
            onChange={(e) => updateParams({ code: e.target.value, page: "" })}
          >
            <option value="">All codes</option>
            {codeOptions.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        </div>

        <div className="filter-group">
          <label htmlFor="filter-status">Review status</label>
          <select
            id="filter-status"
            className="field-select"
            value={selectedStatus}
            onChange={(e) => updateParams({ status: e.target.value, page: "" })}
          >
            <option value="">All statuses</option>
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="corrected">Corrected</option>
          </select>
        </div>

        <div>
          <button
            type="button"
            className="btn"
            onClick={clearFilters}
            disabled={!hasFilters}
          >
            Clear filters
          </button>
        </div>
      </form>

      {loading && <LoadingState message="Loading reports." />}

      {!loading && error && (
        <ErrorState message={error} onRetry={() => fetchList()} />
      )}

      {!loading && !error && filtered.length === 0 && (
        <EmptyState
          message="No reports match"
          actionLabel="Clear filters"
          onAction={clearFilters}
        />
      )}

      {!loading && !error && filtered.length > 0 && (
        <>
          <div className="table-wrap reports-desktop">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Brand</th>
                  <th>Manufacturer</th>
                  <th>Event type</th>
                  <th>Problem codes</th>
                  <th>Status</th>
                  <th>Snippet</th>
                </tr>
              </thead>
              <tbody>
                {pageRows.map((row) => (
                  <tr key={row.id} data-testid="report-row">
                    <td className="mono" style={{ whiteSpace: "nowrap" }}>
                      <a href={`#/reports/${encodeURIComponent(row.id)}`}>{row.date_received}</a>
                    </td>
                    <td>
                      <a href={`#/reports/${encodeURIComponent(row.id)}`}>{row.brand}</a>
                    </td>
                    <td>{row.manufacturer}</td>
                    <td style={{ whiteSpace: "nowrap" }}>{row.event_type}</td>
                    <td>
                      {row.problem_codes.length === 0 ? (
                        <span className="muted">None</span>
                      ) : (
                        <div className="code-list-inline">
                          {row.problem_codes.map((code) => (
                            <span key={code} className="badge badge-warn">
                              {code}
                            </span>
                          ))}
                        </div>
                      )}
                    </td>
                    <td>
                      <span className={statusBadgeClass(row.review_status)}>
                        {formatStatus(row.review_status)}
                      </span>
                    </td>
                    <td>{row.snippet}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="reports-mobile" aria-label="Reports list">
            {pageRows.map((row) => (
              <article key={row.id} className="report-card">
                <div className="report-card-top">
                  <a href={`#/reports/${encodeURIComponent(row.id)}`} style={{ fontWeight: 700 }}>
                    {row.brand}
                  </a>
                  <span className={statusBadgeClass(row.review_status)}>
                    {formatStatus(row.review_status)}
                  </span>
                </div>
                <div className="small muted">
                  <span className="mono">{row.date_received}</span> · {row.manufacturer} ·{" "}
                  {row.event_type}
                </div>
                <div className="code-list-inline">
                  {row.problem_codes.length === 0 ? (
                    <span className="small muted">No problem codes</span>
                  ) : (
                    row.problem_codes.map((code) => (
                      <span key={code} className="badge badge-warn">
                        {code}
                      </span>
                    ))
                  )}
                </div>
                <div>{row.snippet}</div>
              </article>
            ))}
          </div>

          {totalPages > 1 && (
            <nav className="pagination" aria-label="Pagination">
              <span className="small muted">
                Page {safePage} of {totalPages} (showing {startIdx + 1}–
                {Math.min(startIdx + PAGE_SIZE, filtered.length)} of {filtered.length})
              </span>
              <div className="row-wrap">
                <button
                  type="button"
                  className="btn"
                  disabled={safePage <= 1}
                  onClick={() => updateParams({ page: String(safePage - 1) })}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={safePage >= totalPages}
                  onClick={() => updateParams({ page: String(safePage + 1) })}
                >
                  Next
                </button>
              </div>
            </nav>
          )}
        </>
      )}
    </div>
  );
}
