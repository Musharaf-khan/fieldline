export type Mode = "static" | "local";
export type ReviewStatus = "pending" | "approved" | "corrected";
export type TaskStatus = "shadowing" | "promoted" | "demoted";
export type LiveKind = "none" | "api" | "gradio";

export interface Config {
  mode: Mode;
  features: {
    board: boolean;
    live: boolean;
  };
  live: {
    kind: LiveKind;
    url: string | null;
  };
}

export interface Meta {
  sample: boolean;
  snapshot_date: string;
  report_count: number;
  code_list: string[];
  components: string[];
  outcomes: string[];
}

export interface Quote {
  text: string;
  start: number;
  end: number;
}

export interface CodeFinding {
  code: string;
  quote: Quote | null;
}

export interface Finding {
  value: string | null;
  quote: Quote | null;
}

export interface OutcomeFinding {
  value: string;
  quote: Quote | null;
}

export interface Extraction {
  problem_codes: CodeFinding[];
  component: Finding;
  outcome: OutcomeFinding;
  cause: Finding;
  summary: string;
}

export interface ReportRow {
  id: string;
  date_received: string;
  manufacturer: string;
  brand: string;
  event_type: string;
  review_status: ReviewStatus;
  problem_codes: string[];
  snippet: string;
}

export interface SimilarReport {
  id: string;
  score: number;
}

export interface SearchHit {
  id: string;
  score: number;
  snippet: string;
}

export interface ReportDetail extends ReportRow {
  report_number: string;
  narrative: string;
  fda_problem_codes: string[];
  extraction: Extraction | null;
  extraction_error: string | null;
  model: string;
  similar: SimilarReport[];
}

export interface Interval {
  value: number;
  low: number;
  high: number;
}

export interface Scores {
  problem_codes: Interval | null;
  component: Interval | null;
  outcome: Interval | null;
  cause_stated: Interval | null;
  quote_exact: Interval | null;
  valid_output: Interval | null;
}

export interface SystemResult {
  id: string;
  name: string;
  kind: "baseline" | "small" | "trained" | "reference";
  scores: Scores;
}

export interface LabelCounts {
  by_hand: number;
  checked: number;
  ai_only: number;
}

export interface Metrics {
  sample: boolean;
  golden_count: number;
  labels?: LabelCounts | null;
  measured_at: string | null;
  systems: SystemResult[];
}

export interface Difference {
  value: number;
  low: number;
}

export interface StatusChange {
  at: string;
  from: TaskStatus;
  to: TaskStatus;
  reason: string;
}

export interface Check {
  name: string;
  passed: boolean | null;
  detail: string;
}

export interface BoardTask {
  id: string;
  name: string;
  status: TaskStatus;
  candidate: string;
  reference: string;
  golden_count: number;
  difference: Difference | null;
  required_low: number;
  valid_rate: number | null;
  checks: Check[];
  history: StatusChange[];
}

export interface Board {
  sample: boolean;
  labels?: LabelCounts | null;
  warning?: string | null;
  tasks: BoardTask[];
}

export interface DrillRun {
  id: string;
  name: string;
  answers: number;
  every: number | null;
  fault_starts: number | null;
  injected: number;
  seen_by_alarm: number;
  caught_by: "alarm" | "review" | null;
  caught_at: number | null;
  bad_at_catch: number | null;
  reason: string | null;
  catch_chance: number | null;
}

export interface Drill {
  sample: true;
  task: string;
  review_fails_at: number;
  runs: DrillRun[];
}

export interface CorrectionChanges {
  problem_codes?: string[];
  component?: string | null;
  outcome?: string;
  cause?: string | null;
}

export interface Correction {
  report_id: string;
  action: "approve" | "correct";
  changes: CorrectionChanges;
  note: string;
}

export interface LiveResponse {
  extraction: Extraction | null;
  extraction_error: string | null;
}
