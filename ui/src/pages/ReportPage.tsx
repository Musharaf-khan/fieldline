import { useCallback, useEffect, useState } from "react";
import { ExtractionView } from "../components/ExtractionView";
import { ErrorState, LoadingState } from "../components/StateBox";
import { loadReport, postCorrection } from "../lib/api";
import { formatCodeOrSnake, formatStatus } from "../lib/format";
import {
  downloadCorrections,
  readSavedCorrections,
  saveLocalCorrection,
  type SavedCorrectionMap,
} from "../lib/storage";
import type {
  Config,
  Correction,
  CorrectionChanges,
  Meta,
  ReportDetail,
  ReviewStatus,
} from "../lib/types";

interface ReportPageProps {
  id: string;
  config: Config;
  meta: Meta | null;
}

function sameStringList(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const sa = [...a].sort();
  const sb = [...b].sort();
  return sa.every((val, i) => val === sb[i]);
}

function statusBadgeClass(status: ReviewStatus): string {
  if (status === "approved") return "badge badge-ok";
  if (status === "corrected") return "badge badge-info";
  return "badge badge-warn";
}

function initialFormValues(report: ReportDetail, existing: Correction | undefined) {
  const baseCodes = report.extraction
    ? report.extraction.problem_codes.map((p) => p.code)
    : [];
  const baseComponent = report.extraction ? report.extraction.component.value : null;
  const baseOutcome = report.extraction ? report.extraction.outcome.value : "not_stated";
  const baseCause = report.extraction ? report.extraction.cause.value : null;

  return {
    codes:
      existing && existing.changes.problem_codes !== undefined
        ? existing.changes.problem_codes
        : baseCodes,
    component:
      existing && existing.changes.component !== undefined
        ? existing.changes.component ?? ""
        : baseComponent ?? "",
    outcome:
      existing && existing.changes.outcome !== undefined
        ? existing.changes.outcome
        : baseOutcome,
    cause:
      existing && existing.changes.cause !== undefined
        ? existing.changes.cause ?? ""
        : baseCause ?? "",
    note: existing ? existing.note : "",
  };
}

export function ReportPage({ id, config, meta }: ReportPageProps) {
  const [report, setReport] = useState<ReportDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [savedMap, setSavedMap] = useState<SavedCorrectionMap>(() =>
    config.mode === "static" ? readSavedCorrections() : {},
  );
  const [editing, setEditing] = useState(false);
  const [codes, setCodes] = useState<string[]>([]);
  const [component, setComponent] = useState("");
  const [outcome, setOutcome] = useState("not_stated");
  const [cause, setCause] = useState("");
  const [note, setNote] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "bad"; text: string } | null>(null);

  const fetchDetail = useCallback(
    (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      setFeedback(null);
      setEditing(false);
      loadReport(id, signal)
        .then((data) => {
          setReport(data);
          const localMap = config.mode === "static" ? readSavedCorrections() : {};
          setSavedMap(localMap);
          const init = initialFormValues(data, localMap[data.id]);
          setCodes(init.codes);
          setComponent(init.component);
          setOutcome(init.outcome);
          setCause(init.cause);
          setNote(init.note);
          setLoading(false);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          setError(err instanceof Error ? err.message : "Could not load this report.");
          setLoading(false);
        });
    },
    [id, config.mode],
  );

  useEffect(() => {
    const controller = new AbortController();
    fetchDetail(controller.signal);
    return () => controller.abort();
  }, [fetchDetail]);

  if (loading) {
    return <LoadingState message="Loading report." />;
  }

  if (error || !report) {
    return <ErrorState message={error ?? "Report not found."} onRetry={() => fetchDetail()} />;
  }

  const savedCorrection = config.mode === "static" ? savedMap[report.id] : undefined;
  const effectiveStatus: ReviewStatus = savedCorrection
    ? savedCorrection.action === "approve"
      ? "approved"
      : "corrected"
    : report.review_status;

  function toggleCode(code: string) {
    setCodes((prev) =>
      prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code],
    );
  }

  async function submitAction(action: "approve" | "correct") {
    if (!report) return;
    setSubmitting(true);
    setFeedback(null);

    const changes: CorrectionChanges = {};
    if (action === "correct") {
      const baseCodes = report.extraction
        ? report.extraction.problem_codes.map((p) => p.code)
        : [];
      const baseComponent = report.extraction ? report.extraction.component.value : null;
      const baseOutcome = report.extraction ? report.extraction.outcome.value : "not_stated";
      const baseCause = report.extraction ? report.extraction.cause.value : null;

      const nextComponent = component === "" ? null : component;
      const nextCause = cause.trim() === "" ? null : cause.trim();

      if (!sameStringList(codes, baseCodes)) {
        changes.problem_codes = [...codes];
      }
      if (nextComponent !== baseComponent) {
        changes.component = nextComponent;
      }
      if (outcome !== baseOutcome) {
        changes.outcome = outcome;
      }
      if (nextCause !== baseCause) {
        changes.cause = nextCause;
      }
    }

    const payload: Correction = {
      report_id: report.id,
      action,
      changes,
      note: action === "approve" ? note.trim() : note.trim(),
    };

    if (config.mode === "static") {
      const nextMap = saveLocalCorrection(payload);
      setSavedMap(nextMap);
      setEditing(false);
      setSubmitting(false);
      setFeedback({
        kind: "ok",
        text: "Saved in this browser only.",
      });
      return;
    }

    try {
      await postCorrection(payload);
      setEditing(false);
      setFeedback({
        kind: "ok",
        text: action === "approve" ? "Approval saved." : "Correction saved.",
      });
    } catch (err: unknown) {
      // Keep the user's edits open so nothing is lost.
      setFeedback({
        kind: "bad",
        text: `Could not save your changes to the server. Your edits are still here. ${
          err instanceof Error ? err.message : ""
        }`.trim(),
      });
    } finally {
      setSubmitting(false);
    }
  }

  const allCodes = meta?.code_list ?? [];
  const allComponents = meta?.components ?? [];
  const allOutcomes = meta?.outcomes ?? ["death", "injury", "no_harm", "no_patient_involved", "not_stated"];
  const savedCount = Object.keys(savedMap).length;

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <p className="small" style={{ margin: "0 0 4px 0" }}>
            <a href="#/">Back to Reports</a>
          </p>
          <h1 className="page-title">
            Report {report.id} — {report.brand}
          </h1>
        </div>
        <span className={statusBadgeClass(effectiveStatus)}>
          {formatStatus(effectiveStatus)}
        </span>
      </div>

      <div className="meta-grid">
        <div className="meta-item">
          <span className="meta-label">Date received</span>
          <span className="mono">{report.date_received}</span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Report number</span>
          <span className="mono">{report.report_number}</span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Manufacturer</span>
          <span>{report.manufacturer}</span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Event type</span>
          <span>{report.event_type}</span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Model</span>
          <span>{report.model}</span>
        </div>
      </div>

      <ExtractionView
        narrative={report.narrative}
        extraction={report.extraction}
        extractionError={report.extraction_error}
      />

      <div className="section-stack">
        <section className="panel" aria-labelledby="review-heading">
          <h2 id="review-heading" className="panel-title">
            Review this extraction
          </h2>

          {savedCorrection && (
            <div className="notice notice-warn" style={{ marginBottom: 10 }}>
              <strong>Saved in this browser only.</strong>{" "}
              {savedCorrection.action === "approve" ? "Approved" : "Corrected"}
              {savedCorrection.note ? ` — Note: ${savedCorrection.note}` : ""}
              {savedCorrection.changes.problem_codes !== undefined && (
                <div className="small">
                  Problem codes:{" "}
                  {savedCorrection.changes.problem_codes.length > 0
                    ? savedCorrection.changes.problem_codes.join(", ")
                    : "None"}
                </div>
              )}
              {savedCorrection.changes.component !== undefined && (
                <div className="small">
                  Component: {formatCodeOrSnake(savedCorrection.changes.component)}
                </div>
              )}
              {savedCorrection.changes.outcome !== undefined && (
                <div className="small">
                  Outcome: {formatCodeOrSnake(savedCorrection.changes.outcome)}
                </div>
              )}
              {savedCorrection.changes.cause !== undefined && (
                <div className="small">
                  Cause: {savedCorrection.changes.cause ?? "Not stated"}
                </div>
              )}
            </div>
          )}

          {feedback && (
            <div
              className={`notice ${feedback.kind === "ok" ? "notice-ok" : "notice-bad"}`}
              role={feedback.kind === "bad" ? "alert" : "status"}
              style={{ marginBottom: 10 }}
            >
              {feedback.text}
            </div>
          )}

          <div className="detail-actions">
            <button
              type="button"
              className="btn btn-primary"
              disabled={submitting}
              onClick={() => void submitAction("approve")}
            >
              Approve
            </button>
            <button
              type="button"
              className="btn"
              disabled={submitting}
              aria-expanded={editing}
              onClick={() => setEditing((prev) => !prev)}
            >
              {editing ? "Close correction form" : "Correct"}
            </button>
            {config.mode === "static" && savedCount > 0 && (
              <button
                type="button"
                className="btn"
                onClick={() => downloadCorrections(savedMap)}
              >
                Download my corrections ({savedCount})
              </button>
            )}
          </div>

          {editing && (
            <form
              className="correction-form"
              onSubmit={(e) => {
                e.preventDefault();
                void submitAction("correct");
              }}
            >
              <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
                <legend className="meta-label" style={{ marginBottom: 6 }}>
                  Problem codes
                </legend>
                <div className="checkbox-grid">
                  {allCodes.map((code) => (
                    <label key={code} className="checkbox-item">
                      <input
                        type="checkbox"
                        checked={codes.includes(code)}
                        onChange={() => toggleCode(code)}
                      />
                      <span>{code}</span>
                    </label>
                  ))}
                </div>
              </fieldset>

              <div className="filter-group">
                <label htmlFor="edit-component">Component</label>
                <select
                  id="edit-component"
                  className="field-select"
                  value={component}
                  onChange={(e) => setComponent(e.target.value)}
                >
                  <option value="">Not stated</option>
                  {allComponents.map((c) => (
                    <option key={c} value={c}>
                      {formatCodeOrSnake(c)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="filter-group">
                <label htmlFor="edit-outcome">Outcome</label>
                <select
                  id="edit-outcome"
                  className="field-select"
                  value={outcome}
                  onChange={(e) => setOutcome(e.target.value)}
                >
                  {allOutcomes.map((o) => (
                    <option key={o} value={o}>
                      {formatCodeOrSnake(o)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="filter-group">
                <label htmlFor="edit-cause">Cause (leave blank if not stated)</label>
                <input
                  id="edit-cause"
                  type="text"
                  className="field-input"
                  maxLength={500}
                  value={cause}
                  placeholder="Not stated"
                  onChange={(e) => setCause(e.target.value)}
                />
              </div>

              <div className="filter-group">
                <label htmlFor="edit-note">Note</label>
                <textarea
                  id="edit-note"
                  className="field-textarea"
                  maxLength={2000}
                  value={note}
                  placeholder="Explain why you changed these fields."
                  onChange={(e) => setNote(e.target.value)}
                />
              </div>

              <div className="row-wrap">
                <button type="submit" className="btn btn-primary" disabled={submitting}>
                  Save correction
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={submitting}
                  onClick={() => setEditing(false)}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
        </section>

        <section className="panel" aria-labelledby="fda-codes-heading">
          <h2 id="fda-codes-heading" className="panel-title">
            Codes on the FDA report (may be wrong)
          </h2>
          {report.fda_problem_codes.length === 0 ? (
            <p className="muted" style={{ margin: 0 }}>
              No codes listed on the FDA report.
            </p>
          ) : (
            <div className="code-list-inline">
              {report.fda_problem_codes.map((code) => (
                <span key={code} className="badge badge-warn">
                  {code}
                </span>
              ))}
            </div>
          )}
        </section>

        <section className="panel" aria-labelledby="similar-heading">
          <h2 id="similar-heading" className="panel-title">
            Similar reports
          </h2>
          {report.similar.length === 0 ? (
            <p className="muted" style={{ margin: 0 }}>
              No similar reports found
            </p>
          ) : (
            <ul className="history-list">
              {report.similar.map((sim) => (
                <li key={sim.id}>
                  <a href={`#/reports/${encodeURIComponent(sim.id)}`}>Report {sim.id}</a>{" "}
                  <span className="muted">(similarity {Math.round(sim.score * 100)}%)</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
