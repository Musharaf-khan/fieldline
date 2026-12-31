# Results

## Extraction

Made by `fieldline evaluate --ai-labels` on 100 test reports, 2026-12-31. Full output:
`results/details.json`. Ranges are 95% intervals.

| System | Problem codes (F1) | Same, without "Other" | Component | Outcome | Cause stated | Exact quotes | Usable answers |
|---|---|---|---|---|---|---|---|
| Always answer "Other" | 14% | n/a | n/a | n/a | n/a | n/a | n/a |
| Simple classifier | 31% (23 to 38) | 29% | n/a | n/a | n/a | n/a | n/a |
| Qwen3-1.7B, untrained | 41% (31 to 51) | 43% | 43% (33 to 53) | 47% (37 to 57) | 60% (50 to 69) | 87% (81 to 92) | 66% (57 to 75) |
| **Qwen3-1.7B, after our training** | **60% (51 to 69)** | 63% | 54% (45 to 64) | **84% (76 to 91)** | 90% (84 to 95) | 97% (94 to 99) | 97% (93 to 100) |
| Qwen3-8B, 4-bit | 60% (51 to 68) | 64% | 60% (50 to 70) | 82% (74 to 89) | 81% (73 to 88) | 96% (94 to 99) | 99% (97 to 100) |

An unusable answer counts as wrong everywhere except the quote score, which covers only
the quotes a model gave.

| Hard cases passed | |
|---|---|
| Qwen3-1.7B | 6 of 30 |
| **Qwen3-1.7B, after our training** | **17 of 30** |
| Qwen3-8B | 14 of 30 |

### What training changed

Each row compares two models on the same 100 reports, in percentage points with 95% intervals.

| | Trained minus untrained | Trained minus Qwen3-8B |
|---|---|---|
| Problem codes | **+19 (11 to 27)** | 0 (-7 to 8) |
| Component | +11 (-1 to 23) | -6 (-15 to 3) |
| Outcome | **+37 (27 to 47)** | +2 (-4 to 8) |
| Cause stated | **+30 (20 to 40)** | +9 (1 to 17) |
| Exact quotes | **+10 (4 to 16)** | 0 (-4 to 4) |
| Usable answers | **+31 (22 to 40)** | -2 (-6 to 2) |

- Training clearly improved everything except component, where the gain could be chance.
- We found no clear gap between the trained model and the model about five times its size that taught it, except on
  cause. That is not proof they are equal: 100 reports could hide a gap of several points.
- **Ignore the cause score as a sign of skill.** Only 5 of the 100 reports state a cause, so always answering "no
  cause" would score 95%, more than any model here. The trained model found 4 of the 5 and invented 6; Qwen3-8B found
  all 5 and invented 18; the untrained model found none and invented 4.
- The model was trained once, on 1,828 checked answers from Qwen3-8B to reports from before 2022. It was fixed before
  this scoring, and scored once. How the training answers were made, and their mistakes: [training data](training-data.md).

### Limits

- **An AI assistant (Claude) wrote all 100 test labels, and no person has checked them.**
  It worked from the report text, without FDA codes or scores. It had earlier seen the
  small model's answers to 3 of these reports in a screenshot. 57 of the 100 carry a note saying the report was unclear, so some labels are debatable.
- The same assistant wrote the prompt and the hard cases, so its labels may favour the
  prompt's way of reading a report. The project owner approved the hard cases.
- The prompt was fixed before the test reports were labelled and has not changed since.
- The simple classifier learned from FDA codes, which often reflect a later inspection
  instead of the text. That puts it at a disadvantage here.
- Deaths (5) and injuries (9) are few, so scores for them are rough. The small model
  found 1 of the 9 injuries before training and 7 after, the same as the reference model.

## Search

Made by `fieldline evaluate --search` on 5,083 reports that are not in the
training, tuning or test sets. Full output: `results/search.json`.

| Method | Recall at 5 |
|---|---|
| Keywords | 0.38 |
| Meaning (embeddings) | 0.41 |
| Both combined | 0.45 |
| **Combined, then reranked (used)** | **0.54** |

Recall at 5 is the share of the top five places filled with good matches,
averaged over 27 searches.

| Is there enough evidence to answer? | First 30 searches (used to pick the cut-off) | 10 new searches |
|---|---|---|
| Real searches answered | 22 of 22 | 5 of 5 |
| Off-topic searches rejected | 7 of 8 | 4 of 5 |

Similar reports: 76% of matches share an FDA problem code with the report,
against 20% for reports picked at random ("Other" is left out of both).

### Limits

- The searches and the patterns that decide a good match were written by an AI
  assistant, before it saw any results. No person has judged the matches.
- The patterns are strict and mark some good matches wrong, so recall is
  probably higher than shown. 27 searches is a small number.
- FDA codes can be wrong, so sharing a code is only a rough sign of similarity.
- The cut-off for similar reports was picked on the same collection it is scored on.
