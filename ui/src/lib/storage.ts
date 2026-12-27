import type { Correction } from "./types";

const STORAGE_KEY = "fieldline_corrections_v1";

export type SavedCorrectionMap = Record<string, Correction>;

export function readSavedCorrections(): SavedCorrectionMap {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return {};
    }
    return parsed as SavedCorrectionMap;
  } catch {
    return {};
  }
}

export function saveLocalCorrection(correction: Correction): SavedCorrectionMap {
  const current = readSavedCorrections();
  const next: SavedCorrectionMap = {
    ...current,
    [correction.report_id]: correction,
  };
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Storage quota or privacy mode; caller still keeps in-memory feedback.
  }
  return next;
}

export function downloadCorrections(corrections: SavedCorrectionMap): void {
  const list = Object.values(corrections);
  const blob = new Blob([JSON.stringify(list, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "fieldline-corrections.json";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
