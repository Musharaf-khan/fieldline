# Results

## Extraction

Made by `fieldline evaluate --ai-labels` on 100 test reports, 2026-12-27. Full output:
`results/details.json`. Ranges are 95% intervals.

| System | Problem codes (F1) | Same, without "Other" | Component | Outcome | Cause stated | Exact quotes | Usable answers |
|---|---|---|---|---|---|---|---|
| Always answer "Other" | 14% | n/a | n/a | n/a | n/a | n/a | n/a |
| Simple classifier | 31% (23 to 38) | 29% | n/a | n/a | n/a | n/a | n/a |
| Qwen3-1.7B, untrained | 41% (31 to 51) | 43% | 43% (33 to 53) | 47% (37 to 57) | 60% (50 to 69) | 87% (81 to 92) | 66% (57 to 75) |
| Qwen3-8B, 4-bit | 60% (51 to 68) | 64% | 60% (50 to 70) | 82% (74 to 89) | 81% (73 to 88) | 96% (94 to 99) | 99% (97 to 100) |

An unusable answer counts as wrong everywhere except the quote score, which covers only
the quotes a model gave.

| Hard cases passed | |
|---|---|
| Qwen3-1.7B | 6 of 30 |
| Qwen3-8B | 14 of 30 |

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
  found 1 of the 9 injuries, the reference model 7.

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
