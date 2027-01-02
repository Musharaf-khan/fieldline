import type { Interval, LabelCounts, ReviewStatus, TaskStatus } from "./types";

export function formatCodeOrSnake(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") {
    return "Not stated";
  }
  if (value === "not_stated") {
    return "Not stated";
  }
  const spaced = value.replace(/_/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function formatStatus(status: ReviewStatus): string {
  if (status === "approved") return "Approved";
  if (status === "corrected") return "Corrected";
  return "Pending";
}

export function formatTaskStatus(status: TaskStatus): string {
  if (status === "promoted") return "Promoted";
  if (status === "demoted") return "Demoted";
  return "Shadowing";
}

export function formatPercent(ratio: number): string {
  const pct = Math.round(ratio * 100);
  return `${pct}%`;
}

export function formatInterval(interval: Interval | null): string {
  if (interval === null) {
    return "Not applicable";
  }
  const val = Math.round(interval.value * 100);
  const low = Math.round(interval.low * 100);
  const high = Math.round(interval.high * 100);
  return `${val}% (${low} to ${high})`;
}

export function formatPoints(ratio: number): string {
  const points = Math.round(ratio * 1000) / 10;
  const formatted = Number.isInteger(points) ? String(points) : points.toFixed(1);
  return points > 0 ? `+${formatted}` : formatted;
}

export function intervalsOverlap(a: Interval, b: Interval): boolean {
  return a.low <= b.high && b.low <= a.high;
}

export function describeLabels({ by_hand, checked, ai_only }: LabelCounts): string {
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
