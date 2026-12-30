# Training data for the small model

**Source.** 4,000 FDA reports from before 2022, answered by Qwen3-8B (4-bit, prompt version 2). They include every
injury and death report available for training, and at least 30 per FDA problem code where that many exist.
None is a test, practice, website or hard-case report, or a near-copy of one. The build stops if one appears.

**Kept: 2,128 of 4,000.** 1,828 to train on, 300 held out to choose the best checkpoint.

| Dropped because | Answers |
|---|---|
| A quote isn't in the report | 484 |
| The quote doesn't show the stated outcome | 409 |
| The cause is only a code, part or outcome name | 301 |
| No outcome given, but FDA lists an injury or death | 188 |
| No problem found, and the report doesn't rule one out | 140 |
| The cause repeats the problem | 137 |
| Not usable (bad JSON or a value that isn't allowed) | 98 |
| Too much flow where FDA says too little, or the reverse | 41 |
| The cause is only suspected | 38 |
| An answer has no quote | 33 |
| No harm, but FDA lists a death | 3 |

Each answer is counted once, under the first rule it fails. Answers are dropped, never repaired. FDA's fields can
veto an answer but never replace one.

## How good are the kept answers?

An AI assistant (Claude) read random samples beside their reports. No person has checked them.

| Sample | Answers with at least one clear mistake |
|---|---|
| 50, before the last rules were added | 21 (42%) |
| 30 new ones, after | 9 (30%) |

These samples are small, so the true rates could be quite different. Most remaining mistakes are wrong problem
codes, such as calling an unspecified fault a break. The small model will learn some of these mistakes too.

## Known gaps

- **Few causes.** Only 182 kept answers (9%) state a cause, so the trained model may miss real ones.
- **Few reports with no problem.** Only 14 kept answers list none.
- **Rare codes.** Several codes have only 10 to 21 examples. "Deformation Due to Compressive Stress" and
  "Premature Discharge of Battery" have one each, too few to learn from.
- **Older reports.** Training reports end in 2021; test reports start in 2022.

Rebuild with `fieldline train-pack`.
