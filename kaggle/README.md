# Running the models on Kaggle

You run both models once over 580 reports. It is free and needs no coding.

## Before you start

- Your Kaggle account must be **phone verified** (Settings, Phone Verification).
  Without it, GPUs and internet access are unavailable.
- On your Mac, in the `fieldline` folder, make the upload file:

      .venv/bin/fieldline kaggle-pack

  This writes `build/kaggle.zip`. It holds public report text only.

## 1. Upload the data

1. On kaggle.com choose **Create**, then **New Dataset**.
2. Drag in `build/kaggle.zip`. Name it `fieldline-input`. Keep it **Private**.
3. Choose **Create** and wait until it finishes processing.

## 2. Make the notebook

1. On the dataset page choose **New Notebook**.
2. In the right-hand panel, under **Session options**:
   - **Accelerator:** GPU T4 x2
   - **Internet:** On
3. Replace everything in the first cell with this:

```bash
%%bash
set -e
pip install -q -U "transformers>=4.56" accelerate bitsandbytes
SCRIPT=$(find /kaggle/input -name run_extract.py | head -1)
cd /kaggle/working
python "$SCRIPT" --model small --limit 4 --out trial_small.jsonl
python "$SCRIPT" --model reference --limit 4 --out trial_reference.jsonl
```

4. Run it with the play button. The first run downloads both models.
   **Good result:** both parts end with `Answers: 4`. If you see an error, stop and
   send me the last 20 lines.

## 3. The full run

1. Add a second cell. It runs both models at once, one on each GPU:

```bash
%%bash
SCRIPT=$(find /kaggle/input -name run_extract.py | head -1)
cd /kaggle/working
CUDA_VISIBLE_DEVICES=0 python "$SCRIPT" --model small --out small.jsonl > small.log 2>&1 &
A=$!
CUDA_VISIBLE_DEVICES=1 python "$SCRIPT" --model reference --out reference.jsonl > reference.log 2>&1 &
B=$!
FAILED=0
wait $A || FAILED=1
wait $B || FAILED=1
tail -n 5 small.log reference.log
exit $FAILED
```

2. Choose **Save Version**, then **Save & Run All (Commit)**. You can close the laptop.
3. When it is done, open the saved version, go to **Output**, and download
   `small.jsonl` and `reference.jsonl`.
4. Put both in `fieldline/data/runs/` on your Mac.

**Good result:** each file ends with `Answers: 580` in its log. Some "Problems" are
expected, especially for the small model. That is what we are measuring.

If the run stops early, run it again. Within the same session it continues where it
stopped; a new saved version starts over.
