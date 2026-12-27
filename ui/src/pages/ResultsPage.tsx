import { useCallback, useEffect, useState } from "react";
import { EmptyState, ErrorState, LoadingState } from "../components/StateBox";
import { loadMetrics } from "../lib/api";
import { formatInterval, intervalsOverlap } from "../lib/format";
import type { Interval, LabelCounts, Metrics, Scores } from "../lib/types";

interface ResultsPageProps {
  onSampleFlag: (source: string, isSample: boolean) => void;
}

const SCORE_COLUMNS: { key: keyof Scores; label: string; description: string }[] = [
  {
    key: "problem_codes",
    label: "Problem codes",
    description: "How closely extracted problem codes match the test labels.",
  },
  {
    key: "component",
    label: "Component",
    description: "How often the system selects the right device component.",
  },
  {
    key: "outcome",
    label: "Outcome",
    description: "How often the system assigns the right patient outcome.",
  },
  {
    key: "cause_stated",
    label: "Cause stated",
    description: "How often the system tells whether a cause is stated in the report.",
  },
  {
    key: "quote_exact",
    label: "Exact quote",
    description: "How often each quoted passage matches the report text exactly.",
  },
  {
    key: "valid_output",
    label: "Valid output",
    description: "How often the system returns an answer that fits the required structure.",
  },
];

function describeLabels({ by_hand, checked, ai_only }: LabelCounts): string {
  if (by_hand + checked === 0) {
    return "An AI wrote the test labels, and no person has checked them yet. Treat these scores as provisional.";
  }
  const parts = [
    by_hand > 0 ? `${by_hand} labelled by a person` : "",
    checked > 0 ? `${checked} drafted by AI and checked by a person` : "",
    ai_only > 0 ? `${ai_only} labelled by AI only` : "",
  ].filter(Boolean);
  return `Test labels: ${parts.join(", ")}.`;
}

function findClearLeader(metrics: Metrics, key: keyof Scores): string | null {
  const present: { id: string; score: Interval }[] = [];
  for (const sys of metrics.systems) {
    const score = sys.scores[key];
    if (score !== null) {
      present.push({ id: sys.id, score });
    }
  }
  if (present.length < 2) return null;
  present.sort((a, b) => b.score.value - a.score.value);
  const top = present[0];
  const anyOverlap = present.slice(1).some((other) => intervalsOverlap(top.score, other.score));
  return anyOverlap ? null : top.id;
}

export function ResultsPage({ onSampleFlag }: ResultsPageProps) {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchData = useCallback(
    (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      loadMetrics(signal)
        .then((data) => {
          setMetrics(data);
          onSampleFlag("metrics", data.sample);
          setLoading(false);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          setError(err instanceof Error ? err.message : "Could not load results.");
          setLoading(false);
        });
    },
    [onSampleFlag],
  );

  useEffect(() => {
    const controller = new AbortController();
    fetchData(controller.signal);
    return () => controller.abort();
  }, [fetchData]);

  if (loading) {
    return <LoadingState message="Loading results." />;
  }

  if (error || !metrics) {
    return <ErrorState message={error ?? "Could not load results."} onRetry={() => fetchData()} />;
  }

  if (metrics.systems.length === 0) {
    return <EmptyState message="No system results are available yet." />;
  }

  const clearLeaders = new Map<keyof Scores, string | null>();
  for (const col of SCORE_COLUMNS) {
    clearLeaders.set(col.key, findClearLeader(metrics, col.key));
  }

  return (
    <div className="stack-md">
      <div className="page-header">
        <h1 className="page-title">Results</h1>
        <span className="muted">
          Measured on {metrics.golden_count} reports ·{" "}
          {metrics.measured_at ? `Measured on ${metrics.measured_at}` : "Not measured yet"}
        </span>
      </div>

      {metrics.labels && (
        <div className="notice notice-warn" role="note">
          {describeLabels(metrics.labels)}
        </div>
      )}

      <p className="muted" style={{ margin: 0 }}>
        Each score is shown as a percentage with its uncertainty range. When two ranges overlap,
        neither system is marked ahead.
      </p>

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>System</th>
              {SCORE_COLUMNS.map((col) => (
                <th key={col.key}>{col.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {metrics.systems.map((sys) => (
              <tr key={sys.id}>
                <td>
                  <strong>{sys.name}</strong>
                </td>
                {SCORE_COLUMNS.map((col) => {
                  const interval = sys.scores[col.key];
                  const isClearLeader = clearLeaders.get(col.key) === sys.id;
                  return (
                    <td key={col.key} style={{ whiteSpace: "nowrap" }}>
                      {interval === null ? (
                        <span className="muted">Not applicable</span>
                      ) : (
                        <span>
                          {formatInterval(interval)}
                          {isClearLeader && (
                            <span className="badge badge-ok" style={{ marginLeft: 6 }}>
                              Ahead
                            </span>
                          )}
                        </span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <section className="panel" aria-labelledby="glossary-heading">
        <h2 id="glossary-heading" className="panel-title">
          What each column measures
        </h2>
        <ul className="glossary-list">
          {SCORE_COLUMNS.map((col) => (
            <li key={col.key}>
              <strong>{col.label}:</strong> {col.description}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
