# Promotion Board: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. The owner starts each
> task by name; do that task, then stop.

**Goal:** For each task, show whether our 1.7B model has earned the right to replace the 8B model, and why or why not.

**Architecture:** A small rules engine in Python reads the frozen answers and labels already behind
`results/details.json` and writes `results/board.json`. A separate monitor decides demotions, and a simulated drill
runs it. The site shows both; no rule is repeated in the browser.

**Tech stack:** existing Python package and React site. No new dependency, no GPU, no Kaggle run.

**Spec:** `docs/superpowers/specs/2026-12-27-fieldline-design.md`, "Promotion rules" and stage 2 item 6.

## Global constraints

- **The spec's rules stay as written.** They were fixed before any test score existed. Loosening a floor, margin or
  alarm now, after seeing scores, would make the board worthless.
- Margin: lower end of a one-sided 95% paired interval above -5 points, resampled by `copy_group`.
- Floors: problem codes 85%, component 90%, outcome 95%, cause 90%, quotes that support the answer 95%.
- Valid outputs: at least 99%. A value with fewer than 10 labelled examples is never claimed as proven.
- A check that was not measured counts as not passed, and says "Not checked".
- **No promotion on AI-written labels.** A person must have labelled or checked every report used. Never say one has
  unless the label file says so.
- A person approves every promotion. Demotion is automatic.
- No new scoring run. If labels or answers changed since `details.json` was made, the command stops.
- Simulated data is always labelled "Simulated".

## What the board will say today

Measured on 2026-12-31 on the 100 AI-labelled test reports, before writing any code:

| Task | Our score / floor | Gap to 8B, lower limit | Result |
|---|---|---|---|
| Problem codes | 60% / 85% | 0, about -6 | Not promoted |
| Component | 54% / 90% | -6, about -14 | Not promoted |
| Patient outcome | 84% / 95% | +2, about -3 | Not promoted. Passes the gap check only |
| Cause | 90% / 90% | not judged: 5 examples | Not enough data yet |

- **Nothing is promoted.** Valid outputs are 97%, under the 99% needed, and no label was checked by a person.
- **The 8B model misses the same score floors.** Reaching them needs better models and labels, not only more reports.
- **The alarm is stricter than our model.** More than 5 bad outputs in 100 demotes. Our model's normal output reaches
  7 and 8 in some stretches (the 8B model: 12 and 14). The board shows this as a warning.
- More labels help only outcome. If today's gap is real, 200 reports would pass its gap check about 9 times in 10.

This is the honest result and the point of the project: the gate stops a model that looks ready from its headline scores.

## Review focus

- Labels or answers change after scoring: stop, never show an old board.
- A score exactly on a limit: a floor or 99% passes when equal; the gap must be strictly above -5 points.
- Fewer than 100 outputs so far: the alarm still fires at the 6th bad one.
- The gap runs off the chart (component is -14; the axis stops at -12): the chart must fit its data.
- The board says "reviewed reports" now, which is untrue for AI labels.

---

### Task 1: The rules

**Files:** create `fieldline/promotion.py`, `tests/test_promotion.py`; modify `fieldline/evaluate.py`, `fieldline/schema.py`,
`ui/src/lib/types.ts`, `sample-data/board.json`.

**Produces:**
- `evaluate.bootstrap(..., tail: float = 0.025)` and `difference(..., tail=0.025)`; the board uses `tail=0.05`.
- `schema.Check(name: str, passed: bool | None, detail: str)`; `BoardTask` gains `checks: list[Check]`;
  `Board` gains `labels: LabelCounts | None` and `warning: str | None`.
- `promotion.FLOORS: dict[str, float]`, `MARGIN = -0.05`, `MIN_VALID = 0.99`, `MIN_EXAMPLES = 10`.
- `promotion.judge(task: str, ours: list[Item], reference: list[Item]) -> tuple[Difference | None, list[Check]]`
- `promotion.ready(checks: list[Check]) -> bool`: true only if every `passed is True`.

- [x] Failing tests: `test_every_check_must_pass`, `test_unmeasured_check_blocks`, `test_ai_labels_block`,
  `test_limits_are_exact` (floor met at equality; gap of exactly -0.05 fails), `test_five_stated_causes_is_not_enough`,
  `test_near_copies_count_once`, `test_default_interval_is_unchanged` (existing results stay identical).
- [x] Implement. Checks in order: close to the 8B model, good enough by itself, valid outputs, enough examples, quotes
  support the answer (always `None` for now), labels checked by a person.
- [x] All tests pass. Commit.

### Task 2: The commands

**Files:** modify `fieldline/promotion.py`, `fieldline/cli.py`, `fieldline/export.py`; tests in `test_promotion.py`, `test_export.py`.

**Produces:** `promotion.build(paths: Paths) -> Board`; `fieldline board` writes `results/board.json`;
`fieldline promote TASK --by NAME` appends to `results/decisions.jsonl`; `export` builds the board fresh and sets `features.board`.

- [x] Build the items in the same order as `evaluate` (dataset order), so the board's limits match the published ones.
- [x] Failing tests: `test_board_uses_the_scoring_order`, `test_board_stops_if_labels_changed`, `test_promote_refuses_and_lists_failed_checks` (exit 1, nothing
  written), `test_promote_records_who_and_when` (a made-up project that passes everything), `test_new_model_goes_back_to_shadowing`
  (a decision made for another adapter hash is ignored), `test_export_includes_the_board`.
- [x] Implement, then run `fieldline board` once on the real data and compare with the table above. Commit.

### Task 3: Demotion and the drill

**Files:** create `fieldline/monitor.py`, `tests/test_monitor.py`; modify `cli.py`, `schema.py`.

**Produces:**
- `monitor.Monitor(floor: float)`, with `.see(result: ParseResult) -> str | None` (reason for demotion),
  `.review(ours: list[Item]) -> str | None` and `.confirm_critical(kind: str) -> str`.
- `schema.Drill(sample: Literal[True], runs: list[DrillRun])`; `fieldline drill` writes `results/drill.json`.

The drill starts from real clean answers by our model, treated as correct for the drill only, then injects one fault:

| Fault | Expected |
|---|---|
| Broken JSON | Alarm at the 6th bad output |
| Quotes that aren't in the report | Alarm at the 6th bad output |
| Wrong outcome in perfect format, 1 in 4 | **The alarm stays silent.** Only the review of 50 answers catches it, 91% of the time |
| The same, 1 in 10 | Usually missed: one review catches it 9% of the time |

- [x] Failing tests: `test_sixth_bad_output_demotes_not_fifth`, `test_old_outputs_leave_the_window`,
  `test_well_formed_wrong_answers_pass_the_alarm_but_fail_review`, `test_critical_failure_demotes_at_once`,
  `test_healthy_output_never_demotes`, `test_drill_is_repeatable`.
- [x] Fill `Board.warning`: the most bad outputs in any 100 in a row of our model's real answers, against the limit of 5.
- [x] Implement with seed 20261227. Commit.

### Task 4: The Board page

**Files:** modify `ui/src/pages/BoardPage.tsx`, `ui/src/lib/{types,api}.ts`, `ui/src/index.css`, `docs/ui-spec.md`; tests in `ui/tests/`.

- [x] Failing tests: each card lists its checks as Passed, Not passed or Not checked, in words as well as colour; the axis
  fits a -14 point limit; "test reports" replaces "reviewed reports", with the same AI-label notice as Results;
  the export includes `drill.json`; the rarely wrong run is shown as missed, not hidden; "Inject bad data" shows the drill's steps and is marked "Simulated"; no sideways scroll at 360 px; keyboard only works.
- [x] Top line in plain words, for example: "0 of 4 tasks have earned promotion. The 8B model still answers them."
- [x] Implement, check at 360 and 1280 px in light and dark. Commit.

### Task 5: Publish

- [x] README: a short "Has the small model earned it?" section with a screenshot. `docs/results.md`: the table and the drill.
- [x] Rebuild `build/site`; run every test.
- [ ] **Owner approves**, then update the website and GitHub, and check the public site signed out.

## Not in this plan

- Making the model better. Anything that learns from these test mistakes needs fresh, newly labelled reports.
- Checking labels. `fieldline label` already does this; the board updates itself after `fieldline evaluate` and `fieldline board`.
- Switching which model answers visitors. "Try it" stays a demo of our model.
