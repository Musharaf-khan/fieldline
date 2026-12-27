import type { Extraction, Quote } from "./types";

export type FieldId = string;

export interface QuoteEntry {
  fieldId: FieldId;
  label: string;
  quote: Quote;
  valid: boolean;
}

export interface TextSegment {
  start: number;
  end: number;
  text: string;
  fieldIds: FieldId[];
}

export function isQuoteValid(narrative: string, quote: Quote | null): quote is Quote {
  if (!quote) return false;
  if (quote.start < 0 || quote.end <= quote.start || quote.end > narrative.length) {
    return false;
  }
  return narrative.slice(quote.start, quote.end) === quote.text;
}

export function collectQuoteEntries(narrative: string, extraction: Extraction): QuoteEntry[] {
  const entries: QuoteEntry[] = [];

  extraction.problem_codes.forEach((item, index) => {
    if (item.quote) {
      entries.push({
        fieldId: `problem_code:${index}`,
        label: item.code,
        quote: item.quote,
        valid: isQuoteValid(narrative, item.quote),
      });
    }
  });

  if (extraction.component.quote) {
    entries.push({
      fieldId: "component",
      label: "Component",
      quote: extraction.component.quote,
      valid: isQuoteValid(narrative, extraction.component.quote),
    });
  }

  if (extraction.outcome.quote) {
    entries.push({
      fieldId: "outcome",
      label: "Outcome",
      quote: extraction.outcome.quote,
      valid: isQuoteValid(narrative, extraction.outcome.quote),
    });
  }

  if (extraction.cause.quote) {
    entries.push({
      fieldId: "cause",
      label: "Cause",
      quote: extraction.cause.quote,
      valid: isQuoteValid(narrative, extraction.cause.quote),
    });
  }

  return entries;
}

export function buildSegments(narrative: string, entries: QuoteEntry[]): TextSegment[] {
  const validEntries = entries.filter((e) => e.valid);
  if (validEntries.length === 0) {
    return [{ start: 0, end: narrative.length, text: narrative, fieldIds: [] }];
  }

  const points = new Set<number>([0, narrative.length]);
  for (const entry of validEntries) {
    points.add(entry.quote.start);
    points.add(entry.quote.end);
  }
  const sorted = Array.from(points).sort((a, b) => a - b);

  const segments: TextSegment[] = [];
  for (let i = 0; i < sorted.length - 1; i += 1) {
    const start = sorted[i];
    const end = sorted[i + 1];
    if (start >= end) continue;
    const fieldIds = validEntries
      .filter((e) => e.quote.start <= start && e.quote.end >= end)
      .map((e) => e.fieldId);
    segments.push({
      start,
      end,
      text: narrative.slice(start, end),
      fieldIds,
    });
  }
  return segments;
}
