import { useMemo, useRef, useState } from "react";
import { formatCodeOrSnake } from "../lib/format";
import { buildSegments, collectQuoteEntries, isQuoteValid } from "../lib/quotes";
import type { Extraction, Quote } from "../lib/types";

interface ExtractionViewProps {
  narrative: string;
  extraction: Extraction | null;
  extractionError: string | null;
}

interface FieldItem {
  id: string;
  label: string;
  value: string;
  quote: Quote | null;
  quoteValid: boolean;
}

export function ExtractionView({
  narrative,
  extraction,
  extractionError,
}: ExtractionViewProps) {
  const [selectedField, setSelectedField] = useState<string | null>(null);
  const quoteRefs = useRef<Record<string, HTMLElement | null>>({});
  const fieldRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const quoteEntries = useMemo(
    () => (extraction ? collectQuoteEntries(narrative, extraction) : []),
    [narrative, extraction],
  );

  const segments = useMemo(
    () => buildSegments(narrative, quoteEntries),
    [narrative, quoteEntries],
  );

  const fieldItems = useMemo<FieldItem[]>(() => {
    if (!extraction) return [];
    const items: FieldItem[] = [];

    if (extraction.problem_codes.length === 0) {
      items.push({
        id: "problem_code:none",
        label: "Problem codes",
        value: "None extracted",
        quote: null,
        quoteValid: false,
      });
    } else {
      extraction.problem_codes.forEach((pc, idx) => {
        items.push({
          id: `problem_code:${idx}`,
          label: "Problem code",
          value: pc.code,
          quote: pc.quote,
          quoteValid: isQuoteValid(narrative, pc.quote),
        });
      });
    }

    items.push({
      id: "component",
      label: "Component",
      value: formatCodeOrSnake(extraction.component.value),
      quote: extraction.component.quote,
      quoteValid: isQuoteValid(narrative, extraction.component.quote),
    });

    items.push({
      id: "outcome",
      label: "Outcome",
      value: formatCodeOrSnake(extraction.outcome.value),
      quote: extraction.outcome.quote,
      quoteValid: isQuoteValid(narrative, extraction.outcome.quote),
    });

    items.push({
      id: "cause",
      label: "Cause",
      value: extraction.cause.value ?? "Not stated",
      quote: extraction.cause.quote,
      quoteValid: isQuoteValid(narrative, extraction.cause.quote),
    });

    return items;
  }, [narrative, extraction]);

  function selectField(fieldId: string, scrollTarget: "quote" | "field") {
    setSelectedField(fieldId);
    if (scrollTarget === "quote") {
      const target = quoteRefs.current[fieldId];
      if (target) {
        target.scrollIntoView({ behavior: "auto", block: "nearest" });
      }
    } else {
      const target = fieldRefs.current[fieldId];
      if (target) {
        target.scrollIntoView({ behavior: "auto", block: "nearest" });
      }
    }
  }

  function handleSegmentActivate(fieldIds: string[]) {
    if (fieldIds.length === 0) return;
    if (fieldIds.length === 1) {
      selectField(fieldIds[0], "field");
      return;
    }
    // Cycle through overlapping quotes when clicking the same overlapping span.
    const currentIndex = selectedField ? fieldIds.indexOf(selectedField) : -1;
    const nextId = fieldIds[(currentIndex + 1) % fieldIds.length];
    selectField(nextId, "field");
  }

  const firstSegmentForField = new Map<string, number>();
  segments.forEach((seg, idx) => {
    for (const fid of seg.fieldIds) {
      if (!firstSegmentForField.has(fid)) {
        firstSegmentForField.set(fid, idx);
      }
    }
  });

  return (
    <div className="split-layout">
      <section className="panel" aria-labelledby="narrative-heading">
        <h2 id="narrative-heading" className="panel-title">
          Report text
        </h2>
        <p className="narrative-text" data-testid="report-narrative">
          {segments.map((seg, idx) => {
            if (seg.fieldIds.length === 0) {
              return <span key={`${seg.start}-${seg.end}`}>{seg.text}</span>;
            }
            const isActive = selectedField !== null && seg.fieldIds.includes(selectedField);
            const hasOverlap = seg.fieldIds.length > 1;
            const classes = [
              "quote-span",
              hasOverlap ? "quote-span-overlap" : "",
              isActive ? "quote-span-active" : "",
            ]
              .filter(Boolean)
              .join(" ");

            const activeLabel = fieldItems
              .filter((f) => seg.fieldIds.includes(f.id))
              .map((f) => f.label)
              .join(", ");

            return (
              <mark
                key={`${seg.start}-${seg.end}`}
                role="button"
                tabIndex={0}
                className={classes}
                aria-pressed={isActive}
                aria-label={`Quote for ${activeLabel}: ${seg.text}`}
                data-field-ids={seg.fieldIds.join(",")}
                data-active={isActive ? "true" : "false"}
                ref={(el) => {
                  for (const fid of seg.fieldIds) {
                    if (firstSegmentForField.get(fid) === idx) {
                      quoteRefs.current[fid] = el;
                    }
                  }
                }}
                onClick={() => handleSegmentActivate(seg.fieldIds)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    handleSegmentActivate(seg.fieldIds);
                  }
                }}
              >
                {seg.text}
              </mark>
            );
          })}
        </p>
      </section>

      <section className="panel" aria-labelledby="extracted-heading">
        <h2 id="extracted-heading" className="panel-title">
          Extracted record
        </h2>

        {extraction === null ? (
          <div className="notice notice-bad" role="status">
            <p style={{ margin: 0 }}>
              The model did not return a usable answer for this report.
            </p>
            {extractionError && (
              <p className="small" style={{ margin: "6px 0 0 0" }}>
                Error: {extractionError}
              </p>
            )}
          </div>
        ) : (
          <div className="stack-md">
            {extraction.summary && (
              <div>
                <span className="meta-label">Summary</span>
                <p style={{ margin: "2px 0 0 0" }}>{extraction.summary}</p>
              </div>
            )}

            <div className="extraction-list" role="list">
              {fieldItems.map((item) => {
                const isActive = selectedField === item.id;
                const hasUnlocatedQuote = item.quote !== null && !item.quoteValid;
                return (
                  <div key={item.id} role="listitem">
                    <button
                      type="button"
                      className={`finding-row${isActive ? " finding-row-active" : ""}`}
                      aria-pressed={isActive}
                      ref={(el) => {
                        fieldRefs.current[item.id] = el;
                      }}
                      onClick={() => selectField(item.id, "quote")}
                    >
                      <span className="finding-label">{item.label}</span>
                      <span className="finding-value">{item.value}</span>
                      {item.quote && item.quoteValid && (
                        <span className="finding-quote">“{item.quote.text}”</span>
                      )}
                      {hasUnlocatedQuote && (
                        <span className="finding-quote">Quote could not be located</span>
                      )}
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
