# Fieldline: design

Status: approved 2026-12-27, then corrected the same day after a closer look at the data. "Fieldline" is a working name.

## What it is and why

Fieldline reads messy FDA reports about medical device failures and turns each
into a structured record, with quotes from the report as evidence. A small model
we train ourselves shadows a larger reference model and takes over a task only
after proving it is good enough. It loses the task automatically if quality drops.

Purpose: one live, honest flagship project for AI, NLP, LLM and forward deployed
engineer applications. A recruiter should get it in 30 seconds; an engineer
should still respect it after 30 minutes in the repo.

## Goals

- A public live demo and a one-command local install.
- A model we fine-tuned, compared with its untrained version and a reference model.
- Every score reproducible from the repo.
- A live board showing each task as shadowing, promoted or demoted.

## Non-goals

- Medical advice, or claims that a device is unsafe or caused an injury.
- Computer vision, or training a model from scratch.
- Real-time monitoring. We work from a dated snapshot.

## What would make it a failure

- Invented or cherry-picked numbers.
- Code its owner can't explain in an interview.
- A demo that breaks when a free API hits its limit.

## Data (checked live 2026-12-27, openFDA updated 2026-12-09)

- **Scope: product code FRN, infusion pumps, excluding Medtronic**, whose FRN
  reports are mostly insulin pump reservoirs. Reports from 2012 to 2025.
- That is about 1.65 million reports. (An earlier count of 211,000 was wrong: it
  covered only one generic name.) There are 721 recall records for FRN.
- One company, CareFusion, filed most of them, and 2022 alone has about 886,000.
  So we take a balanced sample of up to 28,000 across quarters and manufacturers.
- Useful fields: narrative sections, event type, problem codes, brand,
  manufacturer, date received. Recalls add firm, reason, root cause and dates.

Known problems and how we handle them:

| Problem | Handling |
|---|---|
| Many narratives are near-identical templates | Group near-copies; a group never spans train and test |
| Some sections are boilerplate ("evaluation not yet complete") | Keep the event description; tag or drop boilerplate |
| Problem codes come from reporters and can be wrong or vague | Use for training only; score against human-checked labels |
| A report can have several or repeated codes | Remove repeats; treat as multi-label |
| Recalls are not directly linked to reports | Match by product code, firm and dates; publish the matching rule |
| Bulk filing creates huge spikes, as in 2022 | Never read a spike as a safety signal by itself; the stage 3 backtest must handle this or be dropped |
| Report counts are not failure rates | Say so in the app; never show rates or compare brand safety |

**Splits:** train on older reports, test on newer ones. Also report a separate
score for manufacturers never seen in training.

**Golden set:** about 200 reports, sampled across codes, manufacturers and
difficulty, each checked by the owner. AI may suggest labels but never decides them.
Another 50 are used for tuning, so the golden set stays untouched.

## The output record

- problem codes (24 common ones, plus "Other")
- component involved, from a fixed list, or "not stated"
- patient outcome, or "not stated"
- cause, or "not stated"
- an exact quote supporting each answer
- a one-sentence summary

## Stages

### Stage 1: live v1, no training
1. Downloader and cleaner, with rejected rows kept and counted.
2. Near-copy grouping and company name matching.
3. Search: keywords plus embeddings, then reranking, with cited results or
   "not enough evidence".
4. Extraction with an untrained small model and a reference model.
5. Simple classifier baseline (TF-IDF with logistic regression).
6. Evaluation command and results table.
7. Analyst screen: report, highlighted quotes, approve or correct.
8. Public deployment (see Hosting).

**Done when:** a stranger can open the link and use it, and one command
reproduces the results table.

### Stage 2: our trained model and the promotion board
1. Fine-tune Qwen3-1.7B with QLoRA on a free Kaggle GPU.
2. Fine-tune a small DistilBERT-style classifier on the problem codes.
3. Compare: simple classifier, fine-tuned classifier, untrained, trained, reference.
4. Compress it to run on CPU and measure what that costs in quality and speed.
5. Publish the model and its model card on Hugging Face.
6. Promotion engine, board, and an "inject bad data" button.

**Done when:** the full comparison is published, even if our model loses.

### Stage 3: extras, each optional
1. Recall backtest: would a rise in reports have shown before the recall?
   Report false alarms, misses and lead time, not only hits. Each simulated date
   may use only reports received by then: no later revisions or recall notices.
   Describe it as retrospective signal detection, never as predicting recalls.
2. Investigation agent: searches, compares reports and drafts a cited brief
   for human approval, with a step limit. One agent, not several. Its tools
   (search, fetch evidence, check an extraction, submit for review) are also
   offered through an MCP server.
3. DPO, once there are enough real corrections.
4. GRPO with automatic rewards, if a short trial shows the free GPU can do it.
   A valid code or a real quote is not enough to earn reward: the code must match
   the label and the quote must support the answer. Test for reward gaming.
5. A pilot with a few real testers, measuring time per report with and without
   Fieldline.

## Promotion rules

Each task is judged separately. Scores are defined in the stage 1 plan, Task 6.

- **Shadowing:** the reference model answers; ours runs alongside and is scored.
- **Promoted** only if all of these hold on the golden set:
  1. **Close to the reference:** the lower end of a one-sided 95% paired bootstrap
     interval for (our score minus reference score) is above -5 points. Resample
     near-copy groups, not single reports. With 200 cases this is strict.
  2. **Good enough by itself:** the score meets a fixed floor. Starting points:
     problem codes 85% micro F1, component 90%, outcome 95%, cause 90%,
     quotes that support the answer 95%.
  3. **Valid:** at least 99% of outputs seen on the golden set are valid. This is
     an observed rate: even 200 out of 200 only shows about 98.5% with confidence.
  4. **Enough examples:** rare codes are listed with their counts, and none with
     fewer than 10 examples is claimed as proven.
- **Demoted at once** if any of these happens:
  - more than 5 of the latest 100 outputs are invalid or misquote the source;
  - a reviewer confirms a critical failure: an invented injury or outcome, a guess
    stated as a confirmed cause, the wrong device blamed, or instructions inside a
    report being followed;
  - in a review of 50 random outputs from every 500, scored the same way as at
    promotion, the 95% upper limit falls below the floor.
- The gap between 1% invalid at promotion and 5% at demotion is deliberate. A model
  with a true 1% rate would otherwise be demoted by chance.
- After demotion or any model change, the task goes back to shadowing.
- A person approves every promotion. Demotion is automatic.
- The "inject bad data" demo must include wrong answers in valid format, not only
  broken output.

**Keeping the test honest:** floors may be adjusted using tuning reports only, and are
fixed before the first golden-set run. Each candidate model is frozen before it is
scored, and every attempt is logged and published. If golden-set mistakes influence
a later model, its promotion needs fresh, newly labelled reports.

**Hard cases:** 30 written scenarios (negation, several devices, pending
investigations, misleading quotes, embedded instructions and so on) are scored
separately and always labelled as synthetic. The record describes the main device
reported; problems with other devices belong in the summary.

## Approaches considered

1. **Fieldline plus promotion board (chosen).** Real public data, clear stakes,
   automatic checks. Cost: noisy codes and templated text.
2. **Understudy on bank complaints.** Same engine, less gripping story.
3. **ResolveForge, incident response.** Better for agent and infrastructure
   roles, but we would have to create the data. The owner is targeting broad AI,
   NLP and forward deployed roles.

## Technical choices (ours to change)

- Python, FastAPI, SQLite for storage and keyword search, a local embedding model.
- Reference model: Qwen3-8B, compressed, run on Kaggle like the small one. It is
  free, repeatable and openly licensed. Beating it is easier than beating a
  frontier model, so say which model it is wherever scores appear.
- The owner's Mac has 8 GB memory and little free disk, so models run on Kaggle
  and Docker images are built by GitHub.
- One Docker container for local installs. The simplest screen that does the job, in `ui/`.
- Two modes: **hybrid** may call a hosted reference model; **local-only** makes
  no outside calls, enforced by a test. Only local-only may be called air-gapped.
- Training labels come from FDA codes and an openly licensed model, filtered by
  automatic checks. We don't train on a commercial API's output, since
  provider terms may forbid it.
- Report text is treated as untrusted: it can't trigger tools or change settings.
- Visitor corrections are stored separately and never train a model unreviewed.
- Keys live in environment variables or host secrets, never in the repo.

## Hosting (Hugging Face docs, checked 2026-12-27)

New Docker Spaces need a paid plan, so the public demo has two free parts:

- **Static Space:** the analyst screen and board, reading saved results. It keeps
  working even if everything else is down. Visitor corrections stay in their browser.
- **Gradio Space on ZeroGPU:** live extraction. Free accounts in good standing can
  host up to two. If its quota runs out, the screen says so and shows saved results.

The full app, with its database and correction queue, is the one-command local
install. Because of this, the screen must work from saved files as well as the API.

## Who does what

| Who | Work |
|---|---|
| Claude | Pipeline, search, evaluation, training code, API, promotion engine, tests, deployment setup |
| Antigravity | `ui/` only, on its own branch, against the written API spec |
| ChatGPT | Design review, hard test case ideas, README and demo script critique |
| Owner | Accounts, starting training runs, checking labels, approving promotions and releases |

## Risks

- **Free GPU or hosting limits change.** Recheck before relying on them;
  training must resume from checkpoints.
- **Our model doesn't beat the simple classifier on codes.** Publish it, and use
  the model for extraction and quotes, where a classifier can't compete.
- **Labelling takes longer than hoped.** Launch v1 with 100 checked reports,
  clearly stated, then finish the set before any promotion decision.
