import { useEffect, useRef, useState } from "react";
import { ExtractionView } from "../components/ExtractionView";
import { runLiveExtraction } from "../lib/live";
import type { Config, LiveResponse } from "../lib/types";

const MIN_CHARS = 20;
const MAX_CHARS = 4000;

interface TryPageProps {
  config: Config;
}

export function TryPage({ config }: TryPageProps) {
  const [text, setText] = useState("");
  const [submittedText, setSubmittedText] = useState<string | null>(null);
  const [result, setResult] = useState<LiveResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [failed, setFailed] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      const active = abortRef.current;
      abortRef.current = null;
      active?.abort();
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
    };
  }, []);

  if (!config.features.live || config.live.kind === "none" || !config.live.url) {
    return (
      <div className="stack-md">
        <h1 className="page-title">Try it</h1>
        <div className="state-box">
          <p>Live extraction is switched off in this deployment.</p>
          <a href="#/">Go to Reports</a>
        </div>
      </div>
    );
  }

  const trimmedLength = text.trim().length;
  const isValidLength = trimmedLength >= MIN_CHARS && text.length <= MAX_CHARS;

  async function handleExtract(e: React.FormEvent) {
    e.preventDefault();
    if (!isValidLength || loading) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setFailed(false);
    setResult(null);
    setSubmittedText(text);
    setElapsedSeconds(0);

    const startedAt = Date.now();
    timerRef.current = window.setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 500);

    try {
      const response = await runLiveExtraction(config, text, controller.signal);
      if (abortRef.current === controller) {
        setResult(response);
      }
    } catch {
      if (abortRef.current === controller) {
        setFailed(true);
      }
    } finally {
      if (timerRef.current !== null) {
        window.clearInterval(timerRef.current);
        timerRef.current = null;
      }
      if (abortRef.current === controller) {
        setLoading(false);
      }
    }
  }

  return (
    <div className="stack-md">
      <div className="page-header">
        <h1 className="page-title">Try it</h1>
      </div>

      <div className="notice notice-warn" role="note">
        Don&apos;t paste private or patient information.
      </div>

      <form className="panel stack-md" onSubmit={(e) => void handleExtract(e)}>
        <div className="filter-group">
          <label htmlFor="live-text">
            Report narrative ({MIN_CHARS} to {MAX_CHARS.toLocaleString()} characters)
          </label>
          <textarea
            id="live-text"
            className="field-textarea"
            style={{ minHeight: 150 }}
            maxLength={MAX_CHARS}
            value={text}
            placeholder="Paste a de-identified medical device report narrative."
            onChange={(e) => setText(e.target.value)}
          />
          <span className="small muted">
            {text.length.toLocaleString()} / {MAX_CHARS.toLocaleString()} characters
            {trimmedLength > 0 && trimmedLength < MIN_CHARS
              ? ` (enter at least ${MIN_CHARS} characters)`
              : ""}
          </span>
        </div>

        <div className="row-wrap">
          <button type="submit" className="btn btn-primary" disabled={!isValidLength || loading}>
            {loading ? "Extracting..." : "Extract"}
          </button>
          {loading && (
            <span className="muted" role="status" aria-live="polite">
              Elapsed time: {elapsedSeconds}s (up to 90s)
            </span>
          )}
        </div>
      </form>

      {failed && (
        <div className="state-box state-box-error" role="alert">
          <p>Live extraction is busy, or you have used up the few free runs each visitor gets. The saved reports still work.</p>
          <a href="#/">Go to Reports</a>
        </div>
      )}

      {!loading && !failed && result && submittedText !== null && (
        <ExtractionView
          narrative={submittedText}
          extraction={result.extraction}
          extractionError={result.extraction_error}
        />
      )}
    </div>
  );
}
