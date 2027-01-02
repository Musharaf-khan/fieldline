import { useCallback, useEffect, useState } from "react";
import { EmptyState, ErrorState, LoadingState } from "../components/StateBox";
import { Drill } from "../components/Drill";
import { loadBoard, loadDrill } from "../lib/api";
import { describeLabels, formatPoints, formatTaskStatus } from "../lib/format";
import type { Board, Check, Config, Drill as DrillData, TaskStatus } from "../lib/types";

interface BoardPageProps {
  config: Config;
  onSampleFlag: (source: string, isSample: boolean) => void;
}

/** One scale for every card, so they can be compared. It grows in steps of 2 points to fit the data. */
function axisFor(board: Board): { min: number; max: number } {
  const gaps = board.tasks.flatMap((task) => (task.difference ? [task.difference] : []));
  return {
    min: Math.min(-0.12, ...gaps.map((gap) => Math.floor((gap.low - 0.01) * 50) / 50)),
    max: Math.max(0.08, ...gaps.map((gap) => Math.ceil((gap.value + 0.01) * 50) / 50)),
  };
}

function summarize(board: Board): string {
  const total = board.tasks.length;
  const earned = board.tasks.filter((task) => task.status === "promoted").length;
  const reference = board.tasks[0]?.reference ?? "The larger model";
  if (earned === total) return `All ${total} tasks have earned promotion.`;
  const rest = earned === 0 ? "them all" : "the rest";
  return `${earned} of ${total} tasks ${earned === 1 ? "has" : "have"} earned promotion. ${reference} still answers ${rest}.`;
}

function checkWord(check: Check): { word: string; style: string } {
  if (check.passed === null) return { word: "Not checked", style: "badge badge-warn" };
  return check.passed
    ? { word: "Passed", style: "badge badge-ok" }
    : { word: "Not passed", style: "badge badge-bad" };
}

function taskBadgeClass(status: TaskStatus): string {
  if (status === "promoted") return "badge badge-ok";
  if (status === "demoted") return "badge badge-bad";
  return "badge badge-warn";
}

export function BoardPage({ config, onSampleFlag }: BoardPageProps) {
  const [board, setBoard] = useState<Board | null>(null);
  const [drill, setDrill] = useState<DrillData | null>(null);
  const [loading, setLoading] = useState(config.features.board);
  const [error, setError] = useState<string | null>(null);

  const fetchBoard = useCallback(
    (signal?: AbortSignal) => {
      if (!config.features.board) return;
      setLoading(true);
      setError(null);
      // The drill is an extra: without its file, the board still works.
      loadDrill(signal)
        .then(setDrill)
        .catch(() => undefined);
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

  const axis = axisFor(board);
  const toPercent = (value: number) => ((value - axis.min) / (axis.max - axis.min)) * 100;

  return (
    <div className="stack-md">
      <div className="page-header">
        <h1 className="page-title">Board</h1>
      </div>

      <p className="board-summary">{summarize(board)}</p>
      <p className="muted" style={{ margin: 0 }}>
        A small model takes over a task only after proving it matches the larger one. It must pass every check, and then
        a person must approve it.
      </p>

      {board.labels && (
        <div className="notice notice-warn" role="note">
          {describeLabels(board.labels)}
        </div>
      )}
      {board.warning && (
        <div className="notice notice-bad" role="note">
          {board.warning}
        </div>
      )}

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
                {task.candidate} vs. {task.reference} ({task.golden_count} test reports)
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
                    <span className="diff-scale-label diff-scale-start">{Math.round(axis.min * 100)}</span>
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
                    <span className="diff-scale-label diff-scale-end">+{Math.round(axis.max * 100)}</span>
                  </div>
                </div>
              )}

              <ul className="check-list">
                {task.checks.map((check) => {
                  const { word, style } = checkWord(check);
                  return (
                    <li key={check.name}>
                      <div className="check-head">
                        <span>{check.name}</span>
                        <span className={style}>{word}</span>
                      </div>
                      {check.detail.length > 110 ? (
                        <details className="small muted">
                          <summary>Some answers have too few examples</summary>
                          {check.detail}
                        </details>
                      ) : (
                        <div className="small muted">{check.detail}</div>
                      )}
                    </li>
                  );
                })}
              </ul>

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
                        to {formatTaskStatus(entry.to)}. {entry.reason}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </article>
          );
        })}
      </div>

      {drill && <Drill drill={drill} reference={board.tasks[0]?.reference ?? "the larger model"} />}
    </div>
  );
}
