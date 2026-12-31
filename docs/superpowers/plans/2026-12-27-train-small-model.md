# Train the Small Model: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. The owner starts each
> task by name; do that task, then stop.

**Goal:** Fine-tune Qwen3-1.7B on answers from Qwen3-8B, and publish how it compares with the untrained model.

**Architecture:** Kaggle run A asks the 8B model to answer 4,000 training reports. Code on the Mac keeps only
answers that pass strict checks. Kaggle run B trains a LoRA adapter and answers the same 580 reports as before.
`fieldline evaluate` adds one row to the results.

**Tech stack:** existing Python package; on Kaggle: transformers, peft, accelerate.

**Spec:** `docs/superpowers/specs/2026-12-27-fieldline-design.md`, stage 2, items 1, 3 and 5.
Later plans: DistilBERT classifier (2), CPU compression (4), promotion board (6).

## Global constraints

- Free services only. No model weights or PyTorch on the Mac (8 GB memory, about 3 GB free disk).
- Train only on the `train` split (before 2022). Never on `golden`, `tune`, `demo` or hard cases.
- **Never train on Claude's test labels** or any commercial model's output. The teacher is Qwen3-8B (Apache 2.0).
- Same prompt (`PROMPT_VERSION = "2"`), same decoding, same 100 test reports and labels as stage 1.
- Choices are made on held-out training reports. The model is frozen before the test set is scored, once.
  Every attempt is logged in `results/attempts.jsonl`.
- Publish the result whatever it is. Test labels stay described as AI-drafted unless a person really checks them.
- Seed 20261227.

## What to expect

- The student copies the teacher, so the teacher's scores (60% codes, 60% component, 82% outcome) are a
  practical ceiling, not a target we can promise.
- Usable answers (66% now) should improve most, because that is mostly learning the format.
- The teacher's mistakes are copied too. Checks catch bad format and false quotes, not wrong judgement.
- With 100 test reports, only differences of roughly 10 points or more will be clear.

## Review focus

1. A test, tune, demo or hard-case report, or a near-copy, reaches the training file: must stop the build.
2. Kaggle stops halfway: both runs must resume without losing or repeating work.
3. The loss covers the prompt as well as the answer: a test checks that prompt tokens are masked.
4. A long report is cut so its answer is lost: such examples are dropped and counted, never cut.
5. The adapter is loaded on the wrong base version: name and revision are saved with it and checked.

---

### Task 1: Choose 4,000 training reports, and fix the split word

**Files:** create `fieldline/distill.py`, `tests/test_distill.py`; modify `fieldline/cli.py`,
`kaggle/run_extract.py`, `kaggle/README.md`, `ui/src/pages/ReportsPage.tsx`.

**Produces:** `choose_reports(rows: list[DatasetRow], count=4000) -> list[DatasetRow]`;
`fieldline teacher-pack` writes `build/teacher.zip`.

- [x] Tests: only `train` rows of 4,000 characters or fewer; same choice every time; at most one report per
  `copy_group`; every injury and death included (1,439); at least 30 per FDA code where that many exist;
  the rest spread evenly over `maker_group`; the pack holds no FDA codes.
- [x] Implement. `run_extract.py` gains `--part 1/2` and `--part 2/2` so each GPU takes half.
- [x] Reports table: "malfunction" must fit on one line at 1280 px; add a Playwright check.
- [x] All tests pass. Commit.
- [x] **Owner:** Kaggle run A. About 2.5 hours, from the measured 3.9 s per report on two GPUs.

### Task 2: Build the training file

**Files:** modify `fieldline/distill.py`, `fieldline/cli.py`, `tests/test_distill.py`; create `docs/training-data.md`.

**Consumes:** `data/runs/teacher-1.jsonl`, `teacher-2.jsonl`.
**Produces:** `clean_answer(raw: str, report: DatasetRow) -> tuple[str | None, str]` (training text, or the reason it was
dropped); `fieldline train-pack` writes `build/train.zip` with `train.jsonl` and `held_out.jsonl` (300 reports).

- [x] Tests, one per reason for dropping: not usable; a quote not in the report; a value with no quote (except
  "not_stated"); a cause that just repeats a problem code.
  Changed after seeing the data: the "NO"/"NOT" rule for injuries was dropped because it removed correct answers;
  stricter outcome, cause and FDA-disagreement rules were added. See `docs/training-data.md`.
- [x] Test: any overlap with other splits by id or `copy_group` raises an error.
- [x] Kept answers are rewritten as clean JSON with the prompt's exact keys.
- [x] Record how many were kept and dropped, by reason and by code. Fewer than 2,000 kept: stop and tell the owner.
- [x] I read 50 random kept answers and report the error rate before any training. Commit.

### Task 3: Training script

**Files:** create `kaggle/train.py`, `tests/test_train.py`; modify `kaggle/README.md`, `kaggle/run_extract.py`.

**Produces:** `encode(tokenizer, narrative, answer, limit) -> dict | None`; an `adapter/` folder with `base.json`
(name, revision, prompt version, data hash); `run_extract.py --model trained --adapter PATH`.

- [x] Tests with a small stand-in tokenizer: prompt tokens have label -100, answer and end tokens do not;
  over-long examples return None; a wrong base revision is refused.
- [x] Settings: LoRA rank 16, alpha 32, dropout 0.05 on attention and MLP layers; learning rate 2e-4 with
  warm-up and cosine decay; 2 epochs; effective batch 16; fp16; gradient checkpointing.
  Plain LoRA, not QLoRA: the 1.7B model fits on a T4 without 4-bit loss.
- [x] Saves and checks six times per run (230 steps in all) and resumes. Keeps the checkpoint with the lowest held-out loss.
- [x] **Owner:** a 10-minute Kaggle trial (100 examples, one pass of 7 steps). It prints speed, memory and an estimated
  total. Over 8 hours: cut the data or epochs before the full run.
- [x] Commit.

### Task 4: Full run and scores

**Files:** modify `fieldline/evaluate.py`, `fieldline/schema.py`, `fieldline/export.py`, `ui/src/lib/types.ts`,
`docs/results.md`, `README.md`, tests.

- [x] **Owner:** Kaggle run B: train, then answer all 580 reports in the same run, to save the owner a step.
- [x] Freeze the adapter: save its hash in `results/`. Check usable answers on the 50 `tune` reports before scoring
  any test report.
- [x] Tests: `evaluate` works with and without a trained run; it reports trained minus untrained for each score,
  with a paired 95% interval resampled by `copy_group`.
- [x] Score once. Publish the table, the paired differences and the hard cases passed, better or worse.
- [x] Commit.

### Task 5: Publish

**Files:** create `docs/model-card.md`; modify `space/app.py`, `space/README.md`, `docs/deploy.md`.

- [ ] Model card: teacher and base, data source and counts, settings, scores, known failures, how the test labels
  were made, not for medical use.
- [ ] "Try it" uses the trained model only if it beats the untrained one on usable answers and is not clearly
  worse on any other score.
- [ ] **Owner approves**, then publish the adapter, update both Spaces and GitHub, and check the public site signed out.
