# Fieldline

Turns messy FDA infusion pump reports into structured records, with an exact
quote from the report behind each answer.

*In progress. Real results are not published yet; the bundled data is a sample.*

## Run it on your computer

With Docker:

```bash
docker compose up --build
```

Then open http://127.0.0.1:8080. The container downloads nothing while running, and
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
| `fieldline label` | Label reports, or check AI drafts |
| `fieldline evaluate` | Score every system. `--search` scores the search |
| `fieldline export` | Write the website files, only if the scores match the current labels and answers |

## Data

Reports come from [openFDA](https://open.fda.gov/apis/device/event/). They can be
incomplete or unverified, don't prove a device caused harm, and can't be used as failure
rates. Not medical advice. More in the [data card](docs/data-card.md) and
[results](docs/results.md).
