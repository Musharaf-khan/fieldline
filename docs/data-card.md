# Data card

Source: openFDA device event API, downloaded 2026-12-27. Public data. Reports can be
incomplete, unverified or wrong, and counts are not failure rates.

## Sample

Infusion pumps (product code FRN), excluding Medtronic, received 2012 to 2025.
The full set is 1,646,105 reports. We took one page of up to 100 consecutive reports,
at a seeded random offset, for each of 56 quarters and 5 manufacturer groups.
Offsets stop at 25,000, so later reports in very large quarters can't be picked.
The sample is balanced on purpose and does not reflect how common anything is.

| | Reports |
|---|---|
| Downloaded | 24,504 |
| **Kept** | **24,333** |
| Rejected: under 40 characters | 155 |
| Rejected: no event description | 15 |
| Rejected: duplicate id | 1 |

Under 28,000 because Smiths and Hospira/ICU filed fewer than 100 reports in some quarters.

| Group | Kept | Rejected (short or empty) | Distinct texts, ignoring digits |
|---|---|---|---|
| Baxter | 5,598 | 2 | 3,641 |
| CareFusion | 5,541 | 59 | 3,890 |
| Other makers | 5,509 | 91 | 4,223 |
| Smiths | 4,315 | 16 | 3,415 |
| Hospira/ICU | 3,370 | 2 | 2,912 |

| Year | Kept | Rejected | | Year | Kept | Rejected |
|---|---|---|---|---|---|---|
| 2012 | 1,698 | 19 | | 2019 | 1,702 | 5 |
| 2013 | 1,690 | 21 | | 2020 | 1,658 | 35 |
| 2014 | 1,665 | 54 | | 2021 | 1,700 | 21 |
| 2015 | 1,544 | 6 | | 2022 | 1,848 | 2 |
| 2016 | 1,530 | 0 | | 2023 | 1,915 | 1 |
| 2017 | 1,754 | 3 | | 2024 | 1,966 | 0 |
| 2018 | 1,664 | 2 | | 2025 | 1,999 | 1 |

(The duplicate is not in the group and year columns.)

Event types: 22,332 malfunction, 1,617 injury, 228 death, 24 other, 132 unknown.
Length: median 243 characters, 95% under 1,167, longest 21,852. 29 exceed 4,000.

## Known problems

- **Copied text.** 18,031 texts are distinct once digits are ignored. One maintenance
  template appears 561 times. Task 3 handles this.
- **"Other" is very common.** The owner reviewed this on 2026-12-27 and kept the
  current 24 codes plus "Other". Code scores must therefore always be shown with and
  without "Other", so a model can't look good just by guessing it. The list was chosen from raw FDA totals, which one
  manufacturer dominates. Here 12,320 reports include "Other" and 9,680 have only
  "Other". Of reports with a useful code, 48% are fully covered by the list.
- **FDA codes overlap and get retired.** There are 338 distinct codes. "Device
  Inoperable" and "Device Operates Differently Than Expected" never appear after 2018,
  so a split by date would test on codes that training used differently.
- 813 reports have no useful code. They can't train the code classifier.

## Splits (Task 3)

Copies are collapsed to one report each, keeping the oldest and the number of copies.
467 manufacturer spellings become a few dozen names. 24,333 reports become 16,488.

| Split | Reports | Use |
|---|---|---|
| Train | 11,155 | Received before 2022 |
| Golden | 200 | Final scoring. The first 100 are labelled by a person: some from scratch, most by checking an AI draft |
| Tune | 50 | Prompt and threshold changes, labelled by hand if time allows |
| Demo | 300 | Shown on the public site |
| Spare | 4,783 | Fresh reports if the golden set is ever compromised |

Everything except Train was received in 2022 or later.

- **Copies:** same words in the same order, ignoring digits, at 80% or more
  (5-word shingles). A group never spans two splits.
- **Near-training check:** 490 later reports share at least 80% of their distinct words
  with a training report. They stay in Spare and are never used for scoring or demo.
  This makes the golden set a little harder than everyday reports.
- **Unseen makers:** nearly every maker filed before 2022, so we keep Fresenius Kabi and
  Zyno Medical out of training altogether. The golden set has 15 reports from unseen
  makers, enough for a rough signal only.
- **Balance:** 250 reports to label are spread over maker groups and codes. 50 of them are
  injuries or deaths; without this rule only 6 were. The set does not reflect how
  common anything is.
- Reports over 4,000 characters are not used for labelling or demo.

## Limits to remember

- Every code except "Other" has 15 or fewer golden examples by FDA label, so scores for
  single codes will be rough. "Other" has 86.
- **FDA codes often reflect a later inspection, not the text.** In training data, only
  about 6 in 10 reports coded "Corroded" or "Contamination" mention anything like it.
  A model reading the text can't learn those reliably. Our labels follow the text only.
