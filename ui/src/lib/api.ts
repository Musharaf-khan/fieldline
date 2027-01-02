import type {
  Board,
  Config,
  Correction,
  Drill,
  Meta,
  Metrics,
  ReportDetail,
  ReportRow,
  SearchHit,
} from "./types";

async function fetchJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, { signal, cache: "no-store" });
  if (!res.ok) {
    throw new Error(`Could not load ${path} (status ${res.status}).`);
  }
  return (await res.json()) as T;
}

export function loadConfig(signal?: AbortSignal): Promise<Config> {
  return fetchJson<Config>("./data/config.json", signal);
}

export function loadMeta(signal?: AbortSignal): Promise<Meta> {
  return fetchJson<Meta>("./data/meta.json", signal);
}

export function loadReports(signal?: AbortSignal): Promise<ReportRow[]> {
  return fetchJson<ReportRow[]>("./data/reports.json", signal);
}

export function loadReport(id: string, signal?: AbortSignal): Promise<ReportDetail> {
  return fetchJson<ReportDetail>(`./data/reports/${encodeURIComponent(id)}.json`, signal);
}

export function loadMetrics(signal?: AbortSignal): Promise<Metrics> {
  return fetchJson<Metrics>("./data/metrics.json", signal);
}

export function loadBoard(signal?: AbortSignal): Promise<Board> {
  return fetchJson<Board>("./data/board.json", signal);
}

export function loadDrill(signal?: AbortSignal): Promise<Drill> {
  return fetchJson<Drill>("./data/drill.json", signal);
}

export function searchReportsByMeaning(query: string, signal?: AbortSignal): Promise<SearchHit[]> {
  const clamped = query.slice(0, 500);
  return fetchJson<SearchHit[]>(`./api/search?q=${encodeURIComponent(clamped)}`, signal);
}

export async function postCorrection(correction: Correction): Promise<void> {
  const res = await fetch("./api/corrections", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(correction),
  });
  if (!res.ok) {
    throw new Error(`Server returned status ${res.status}.`);
  }
}
