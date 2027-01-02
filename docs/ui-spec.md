# Fieldline screen spec (for Antigravity)

Build a fast, plain web app in `ui/` that reads JSON and shows it. No backend code.
Work only in `ui/`, on branch `ui`. If the data seems wrong, stop and ask; don't edit it.

## Setup

- Vite, React and TypeScript. No UI kit, state library or server rendering.
- `npm run dev` serves `../sample-data` at `./data/`. `npm run build` writes
  static files to `ui/dist` **without** data; deployment adds `data/` beside them.
- Use relative URLs and hash routes (`#/reports/123`): the app is hosted in a subfolder.
- No analytics, external fonts, or requests to other sites, except the live
  extraction service when it is switched on.

## Data

All files are under `./data/`. The local API serves the same paths.

| File | Contents |
|---|---|
| `config.json` | `mode` ("static" or "local"), `features.board`, `features.live`, `live.kind` ("none", "api", "gradio"), `live.url` |
| `meta.json` | `sample`, `snapshot_date`, `report_count`, allowed codes, components and outcomes |
| `reports.json` | List rows |
| `reports/{id}.json` | One full report |
| `metrics.json` | Scores per system |
| `board.json` | Task status and history. Fetch only when `features.board` is true |
| `drill.json` | The simulated drill. Optional: without it the board hides that part |

Rules:
- `null` for a component or cause means "Not stated". Outcome uses `not_stated`.
- `null` for a score means "Not applicable". Never show it as 0.
- `extraction: null` means the model failed; `extraction_error` says why.
- Quote `start` and `end` are JavaScript string positions, end not included. If
  `narrative.slice(start, end) !== text`, don't highlight; show "Quote could not be located".
- Render all report text as text, never as HTML.

## Every page

- Header: "Fieldline", links to Reports, Results and Board (Board only if enabled).
- If any loaded file has `sample: true`, show a banner: "Sample data. These are not real results."
- Footer: "Based on public FDA reports, which can be incomplete or unverified.
  Reports do not prove a device caused harm, and counts are not failure rates.
  Not medical advice." plus the snapshot date.
- Loading, empty and failed states, each with a plain sentence. Failed has "Try again".

## 1. Reports (`#/`)

- Rows: date, brand, manufacturer, event type, problem codes, review status, snippet.
- Text filter over brand, manufacturer and snippet; dropdowns for problem code and
  review status. Filters live in the URL so a view can be shared.
- Show how many match. 50 rows per page. Nothing matches: "No reports match" and "Clear filters".

## 2. Report (`#/reports/{id}`)

- Left: the full report with quotes highlighted. Right: the extracted record.
- Selecting a field highlights and scrolls to its quote; selecting a quote marks its
  field. Works with mouse and keyboard. Quotes may overlap: the selected one shows on top.
- Show the FDA's own codes separately, labelled "Codes on the FDA report (may be wrong)".
- "Similar reports" with links, or "No similar reports found".
- Failed extraction: "The model did not return a usable answer for this report."
- **Approve** and **Correct**. Correct allows editing codes, component, outcome, cause and a note,
  using the allowed values from `meta.json`.
  - Static mode: save to localStorage, show "Saved in this browser only", offer "Download my corrections" (JSON).
  - Local mode: `POST ./api/corrections`; success is any 2xx. On failure keep the edits and say so.
  - Body: `{report_id, action: "approve"|"correct", changes: {problem_codes?, component?, outcome?, cause?}, note}`.
    `changes` is `{}` for approve. `problem_codes` is a list of names; the rest are a string or null.

## 3. Try it (`#/try`, linked only when `features.live` is true)

- Text box (20 to 4,000 characters), "Extract" button, result in the same layout as the report page.
- `api`: `POST {live.url}` with `{text}`. `gradio`: use `@gradio/client` on the Space `live.url`,
  endpoint `/extract`, one text argument. Both return `{extraction, extraction_error}`.
- Allow 90 seconds, showing elapsed time. On failure or a used-up quota, say so: "Live extraction is
  busy. The saved reports still work." with a link to Reports.
- Warn: "Don't paste private or patient information."

## 4. Results (`#/results`)

- Table: one row per system, one column per score, as a percentage with its range,
  such as "60% (50 to 70)". State `golden_count` and explain each column in one sentence.
- Don't mark a winner when ranges overlap.
- `measured_at: null` means "Not measured yet".

## 5. Board (`#/board`)

- One card per task: name, status (Shadowing, Promoted, Demoted), score difference and
  its lower limit on a line with the required limit (-5 points) marked, every check as Passed, Not passed
  or Not checked with its reason, history. All cards share one scale, which grows to fit the data.
- `difference: null`: "Not enough data yet".
- One sentence: "A small model takes over a task only after proving it matches the larger one."
- Top line: how many tasks were earned and which model answers the rest. Then the label notice and `warning`.
- "Inject bad data" plays `drill.json`, always marked "Simulated". A fault nobody caught is shown as "Not caught".
- Status is always shown in words, not only color.

## Quality bar

- Works from 360 px wide to desktop, by keyboard alone, and in light and dark.
- Text contrast at least 4.5:1. Visible focus. Respects reduced motion.
- Calm working tool: dense, readable, no gradients, glows or marketing copy.

## Tests (Playwright, against the sample data)

1. Filter by "False Alarm": 3 reports. Reloading keeps the filter.
2. Report 10001074: selecting Cause highlights "THE BIOMED FOUND AN ISSUE WITH THE PUMP SENSORS".
3. Report 18423574 shows the failed extraction message.
4. Report 10000617 shows component "Not stated".
5. A correction survives a reload and appears in the download.
6. Local mode with the API returning 500 keeps the edits.
7. Results shows "Not applicable" for the simple classifier's component score.
8. Board shows all three statuses and "Not enough data yet" for Cause.
9. A narrative containing `<img src=x onerror=alert(1)>` appears as plain text.
10. No sideways scrolling at 360 px on any page.

Done when `npm run build` and `npm test` pass and only `ui/` has changed.
