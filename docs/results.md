# Results

Extraction scores will be added here once a person has checked all 100 test labels.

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
