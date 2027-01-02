# Fieldline

Turns messy FDA infusion pump reports into structured records, with an exact
quote from the report behind each answer.

**[Open the live site](https://huggingface.co/spaces/musharafkhan/fieldline)**: 300 real reports, the results, a promotion
board, and a "Try it" page that runs our [trained model](https://huggingface.co/musharafkhan/fieldline-qwen3-1.7b). Free
hosting allows each visitor only a few live runs; the rest always works.

![A report beside its extracted record, with quotes underlined in the text](docs/images/report.png)

Every answer links to the words it came from, so a reviewer can check it in seconds.
Here, "No harm" is a mistake: its quote doesn't support it.

## Results

100 test reports. Ranges are 95% intervals.

| | Problem codes (F1) | Component | Patient outcome | Quotes that match exactly | Usable answers |
|---|---|---|---|---|---|
| Simple classifier | 31% (23 to 38) | n/a | n/a | n/a | n/a |
| Small model, untrained (Qwen3-1.7B) | 41% (31 to 51) | 43% (33 to 53) | 47% (37 to 57) | 87% (81 to 92) | 66% (57 to 75) |
| **Small model, after our training** | **60% (51 to 69)** | **54% (45 to 64)** | **84% (76 to 91)** | **97% (94 to 99)** | **97% (93 to 100)** |
| Reference model (Qwen3-8B) | 60% (51 to 68) | 60% (50 to 70) | 82% (74 to 89) | 96% (94 to 99) | 99% (97 to 100) |

**Training worked.** We fine-tuned the 1.7B model on 1,828 checked answers from the 8B model, on one free Kaggle GPU.
Problem codes rose 19 points and patient outcome 37. We found no clear gap to the 8B model on any score in this table,
though 100 reports could hide a difference of several points. How: [training data](docs/training-data.md).

**A known failure.** One report says a patient was found to have an air bubble in the heart
after an infusion, and never says the pump malfunctioned. The reference model still
reported "Excess Flow or Over-Infusion". On 30 made-up tricky reports, the trained model
passes 17, the reference model 14 and the untrained model 6. More in [results](docs/results.md).

## Has the small model earned it?

Not yet, and the project says so itself. Before any model was scored, we fixed what the small model must prove before it
takes over a task from the 8B model. On average scores it looks ready. **The board promotes 0 of 4 tasks.**

![The promotion board: four tasks, none promoted, each with the checks it passed and failed](docs/images/board.png)

Patient outcome comes closest. It is close enough to the 8B model, but scores 84% where 95% is needed, and only 97% of
answers are usable where 99% is needed. The 8B model misses the same score targets.

**We also test the safety checks.** A simulated drill damages good answers on purpose:

| Damage | What happened |
|---|---|
| Broken answers or made-up quotes, 1 in 4 | The automatic alarm caught them at the 6th bad answer |
| Wrong answers that look right, 1 in 4 | The alarm saw nothing. A review of 50 random answers caught them |
| Wrong answers that look right, 1 in 10 | **Not caught.** One review finds this 9% of the time |

All the rules and results: [promotion](docs/results.md#promotion).

## How it works

1. **Data:** 24,333 public FDA reports, cleaned, with near-copies grouped so none appears
   in both training and testing.
2. **Extraction:** a language model returns problem codes, component, patient outcome and
   cause, each with a quote. Code checks the answer. Invented categories are rejected, and
   quotes that aren't in the report are dropped.
3. **Search:** keywords and embeddings combined, then reranked. It says when there isn't
   enough evidence.
4. **Evaluation:** one command scores every system. The site can't be built if the labels
   or answers changed after scoring.
5. **Review:** people approve or correct records on screen.
6. **Training:** the large model answers older reports, code drops doubtful answers, and the small model learns from
   the rest with LoRA.
7. **Promotion:** six checks decide whether the small model may take over a task. A person approves it, and bad answers
   undo it automatically.

## Run it on your computer

With Docker:

```bash
docker compose up --build
```

Then open http://127.0.0.1:8080. It starts with 9 sample reports. The container downloads nothing while running, and
only this computer can open it.

Without Docker (Python 3.11+ and Node 22):

```bash
pip install -e . && (cd ui && npm ci && npm run build) && fieldline serve
```

The first search downloads two small models (about 150 MB) to `~/.cache/fieldline`.

### Settings

| Setting | What it does |
|---|---|
| `MODEL_URL` | Turns on "Try it". Any OpenAI-compatible address, such as `http://127.0.0.1:11434/v1` for Ollama |
| `MODEL_NAME`, `MODEL_API_KEY` | The model to ask for, and its key if it needs one |
| `LOCAL_ONLY=1` | Refuses to start if `MODEL_URL` is not on this computer, and never downloads models. On by default in Docker |

In Docker, a model running on your own computer is outside the container. To use it, set
`LOCAL_ONLY=0` and `MODEL_URL=http://host.docker.internal:11434/v1`.

Corrections are saved in `data/corrections.jsonl` (in Docker, the `state` volume). They
never change the test labels or train a model without review.

## Commands

| Command | What it does |
|---|---|
| `fieldline ingest`, `dataset` | Download the reports, then group copies and split them |
| `fieldline kaggle-pack` | Pack reports for the model run ([guide](kaggle/README.md)) |
| `fieldline teacher-pack`, `train-pack` | Pack reports for the large model to answer, then clean its answers for training |
| `fieldline label` | Label reports, or check AI drafts |
| `fieldline evaluate` | Score every system. `--ai-labels` uses AI drafts where no person has checked. `--search` scores the search |
| `fieldline board` | Judge whether the small model has earned each task |
| `fieldline drill` | Simulate bad answers and show which safety check catches them |
| `fieldline promote` | Approve it for a task. Refused unless every check passes |
| `fieldline export` | Write the website files, only if the scores match the current labels and answers |

## Data

Reports come from [openFDA](https://open.fda.gov/apis/device/event/). They can be
incomplete or unverified, don't prove a device caused harm, and can't be used as failure
rates. Not medical advice. More in the [data card](docs/data-card.md) and
[results](docs/results.md).

## License

[Apache 2.0](LICENSE), for the code and the trained model. FDA reports are public data.
