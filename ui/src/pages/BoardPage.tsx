import { useCallback, useEffect, useState } from "react";
import { EmptyState, ErrorState, LoadingState } from "../components/StateBox";
import { loadBoard } from "../lib/api";
import { formatPercent, formatPoints, formatTaskStatus } from "../lib/format";
import type { Board, Config, TaskStatus } from "../lib/types";

interface BoardPageProps {
  config: Config;
  onSampleFlag: (source: string, isSample: boolean) => void;
}

const AXIS_MIN = -0.12;
const AXIS_MAX = 0.08;

function toPercent(value: number): number {
  const clamped = Math.max(AXIS_MIN, Math.min(AXIS_MAX, value));
  return ((clamped - AXIS_MIN) / (AXIS_MAX - AXIS_MIN)) * 100;
}

function taskBadgeClass(status: TaskStatus): string {
  if (status === "promoted") return "badge badge-ok";
  if (status === "demoted") return "badge badge-bad";
  return "badge badge-warn";
}

export function BoardPage({ config, onSampleFlag }: BoardPageProps) {
  const [board, setBoard] = useState<Board | null>(null);
  const [loading, setLoading] = useState(config.features.board);
  const [error, setError] = useState<string | null>(null);

  const fetchBoard = useCallback(
    (signal?: AbortSignal) => {
      if (!config.features.board) return;
      setLoading(true);
      setError(null);
      loadBoard(signal)
        .then((data) => {
          setBoard(data);
          onSampleFlag("board", data.sample);
          setLoading(false);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          setError(err instanceof Error ? err.message : "Could not load the task board.");
          setLoading(false);
        });
    },
    [config.features.board, onSampleFlag],
  );

  useEffect(() => {
    if (!config.features.board) return;
    const controller = new AbortController();
    fetchBoard(controller.signal);
    return () => controller.abort();
  }, [config.features.board, fetchBoard]);

  if (!config.features.board) {
    return (
      <div className="stack-md">
        <h1 className="page-title">Board</h1>
        <div className="state-box">
          <p>The task board is switched off in this deployment.</p>
          <a href="#/">Go to Reports</a>
        </div>
      </div>
    );
  }

  if (loading) {
    return <LoadingState message="Loading task board." />;
  }

  if (error || !board) {
    return (
      <ErrorState
        message={error ?? "Could not load the task board."}
        onRetry={() => fetchBoard()}
      />
    );
  }

  if (board.tasks.length === 0) {
    return <EmptyState message="No tasks are listed on the board yet." />;
  }

  return (
    <div className="stack-md">
      <div className="page-header">
        <h1 className="page-title">Board</h1>
      </div>

      <p className="muted" style={{ margin: 0 }}>
        A small model takes over a task only after proving it matches the larger one.
      </p>

      <div className="board-grid">
        {board.tasks.map((task) => {
          const reqPos = toPercent(task.required_low);
          const zeroPos = toPercent(0);
          return (
            <article key={task.id} className="board-card" data-testid={`board-task-${task.id}`}>
              <div className="board-card-head">
                <h2>{task.name}</h2>
                <span className={taskBadgeClass(task.status)}>
                  {formatTaskStatus(task.status)}
                </span>
              </div>

              <div className="small muted">
                {task.candidate} vs. {task.reference} ({task.golden_count} reviewed reports)
              </div>

              {task.difference === null ? (
                <p style={{ margin: 0, fontWeight: 600 }}>Not enough data yet</p>
              ) : (
                <div className="diff-chart">
                  <div className="small">
                    Difference: <strong>{formatPoints(task.difference.value)} points</strong>{" "}
                    (lower limit: <strong>{formatPoints(task.difference.low)} points</strong>;
                    required: <strong>{formatPoints(task.required_low)} points</strong>)
                  </div>
                  <div
                    className="diff-axis"
                    role="img"
                    aria-label={`Score difference ${formatPoints(task.difference.value)} points, lower limit ${formatPoints(task.difference.low)} points, required limit ${formatPoints(task.required_low)} points.`}
                  >
                    <div
                      className="diff-zero"
                      style={{ left: `${zeroPos}%` }}
                      title="0 points (matches reference)"
                    />
                    <div
                      className="diff-required"
                      style={{ left: `${reqPos}%` }}
                      title={`Required limit: ${formatPoints(task.required_low)} points`}
                    />
                    <div
                      className="diff-bar"
                      style={{
                        left: `${Math.min(toPercent(task.difference.low), toPercent(task.difference.value))}%`,
                        width: `${Math.max(
                          1,
                          Math.abs(toPercent(task.difference.value) - toPercent(task.difference.low)),
                        )}%`,
                      }}
                    />
                    <div
                      className="diff-dot"
                      style={{ left: `${toPercent(task.difference.value)}%` }}
                    />
                  </div>
                  <div className="diff-scale mono">
                    <span className="diff-scale-label diff-scale-start">-12</span>
                    <span
                      className="diff-scale-label"
                      style={{ left: `${reqPos}%` }}
                    >
                      {formatPoints(task.required_low)} req
                    </span>
                    <span
                      className="diff-scale-label"
                      style={{ left: `${zeroPos}%` }}
                    >
                      0
                    </span>
                    <span className="diff-scale-label diff-scale-end">+8</span>
                  </div>
                </div>
              )}

              <div className="small">
                Valid output rate:{" "}
                <strong>
                  {task.valid_rate === null ? "Not enough data yet" : formatPercent(task.valid_rate)}
                </strong>
              </div>

              <div className="stack-sm">
                <span className="meta-label">History</span>
                {task.history.length === 0 ? (
                  <p className="small muted" style={{ margin: 0 }}>
                    No status changes yet.
                  </p>
                ) : (
                  <ul className="history-list">
                    {task.history.map((entry, idx) => (
                      <li key={`${entry.at}-${idx}`}>
                        <span className="mono">{entry.at}</span>: {formatTaskStatus(entry.from)}{" "}
                        to {formatTaskStatus(entry.to)} — {entry.reason}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
