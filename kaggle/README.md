# Running the models on Kaggle

You run both models once over 580 reports. It is free and needs no coding.

## Before you start

- Your Kaggle account must be **phone verified** (Settings, Phone Verification).
  Without it, GPUs and internet access are unavailable.
- If the prompt changed, delete the old Kaggle dataset first, so the old files aren't used.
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
CUDA_VISIBLE_DEVICES=0 python "$SCRIPT" --model small --set tune --out trial_small.jsonl > a.log 2>&1 &
CUDA_VISIBLE_DEVICES=1 python "$SCRIPT" --model reference --set tune --out trial_reference.jsonl > b.log 2>&1 &
wait
tail -n 20 a.log b.log
```

4. Run it with the play button. The first run downloads both models.
   It uses only the 50 practice reports, so the test set stays unseen.
   **Good result:** both show `Answers: 50`, and the reference model has few problems.
   If you see an error, stop and send me the output.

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

# Training answers from the big model

The big model answers 4,000 older reports. The small model will learn from the good answers.
It takes about 2.5 hours and none of the test reports are in it.

1. On your Mac: `.venv/bin/fieldline teacher-pack`. This writes `build/teacher.zip`.
2. On Kaggle: **Create**, **New Dataset**, drag in `teacher.zip`, name it `fieldline-teacher`, keep it **Private**.
3. On that dataset's page choose **New Notebook**. Set **Accelerator** to GPU T4 x2 and **Internet** to On.
4. Replace the first cell with this. Each GPU takes half of the reports:

```bash
%%bash
set -e
pip install -q -U "transformers>=4.56" accelerate bitsandbytes
SCRIPT=$(find /kaggle/input -path "*fieldline-teacher*" -name run_extract.py | head -1)
cd /kaggle/working
CUDA_VISIBLE_DEVICES=0 python "$SCRIPT" --model reference --set train --part 1/2 --out teacher-1.jsonl > teacher-1.log 2>&1 &
A=$!
CUDA_VISIBLE_DEVICES=1 python "$SCRIPT" --model reference --set train --part 2/2 --out teacher-2.jsonl > teacher-2.log 2>&1 &
B=$!
FAILED=0
wait $A || FAILED=1
wait $B || FAILED=1
tail -n 20 teacher-1.log teacher-2.log
exit $FAILED
```

5. Choose **Save Version**, then **Save & Run All (Commit)**. You can close the laptop.
6. When it is done, download `teacher-1.jsonl` and `teacher-2.jsonl` from **Output** into `data/runs/`.

**Good result:** both logs say `Answers: 2000`.

# Training the small model

1. On your Mac: `.venv/bin/fieldline train-pack`. This writes `build/train.zip`.
2. On Kaggle: **Create**, **New Dataset**, drag in `train.zip`, name it `fieldline-train`, keep it **Private**.
3. On that dataset's page choose **New Notebook**. Set **Accelerator** to GPU T4 x2 and **Internet** to On.

## The 10-minute trial

Put this in the first cell and press play. It trains on 100 examples, then checks that the result can be loaded:

```bash
%%bash
set -e
pip install -q transformers==5.27.1 peft==0.22.0 accelerate==1.16.0
DIR=$(dirname "$(find /kaggle/input -path "*fieldline-train*" -name train.py | head -1)")
cd /kaggle/working
export CUDA_VISIBLE_DEVICES=0
python "$DIR/train.py" --trial > trial.log 2>&1 || { tail -n 40 trial.log; exit 1; }
tail -n 40 trial.log
python "$DIR/run_extract.py" --model trained --adapter trial/adapter --set tune --limit 8 --out trial.jsonl
```

**Good result:** it ends with `Answers: 8`, and above that it estimates how long the full run takes.
The loss after training should be lower than before. This trial model is thrown away.

## The full run

Replace the cell with this, then choose **Save Version**, **Save & Run All (Commit)**. It takes about 3.5 to 4 hours.
It trains the model, then answers the same 580 reports as the other models:

```bash
%%bash
set -e
pip install -q transformers==5.27.1 peft==0.22.0 accelerate==1.16.0
DIR=$(dirname "$(find /kaggle/input -path "*fieldline-train*" -name train.py | head -1)")
cd /kaggle/working
export CUDA_VISIBLE_DEVICES=0
python "$DIR/train.py" --out trained > train.log 2>&1 || { tail -n 40 train.log; exit 1; }
rm -rf trained/checkpoints-*
python -c "import shutil; shutil.make_archive('adapter', 'zip', 'trained/adapter')"
grep -E "loss|Saved|memory" train.log
python "$DIR/run_extract.py" --model trained --adapter trained/adapter --out trained.jsonl > answers.log 2>&1 || echo "ANSWERS FAILED"
tail -n 20 answers.log
```

Download `trained.jsonl` and `adapter.zip` from **Output**.
