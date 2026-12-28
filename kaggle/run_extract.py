"""Run one model over the reports on a Kaggle GPU. Safe to stop and start again.

    python run_extract.py --model small --out /kaggle/working/small.jsonl
"""

import argparse
import json
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fieldline.extract import PROMPT_VERSION, build_messages, parse_output  # noqa: E402

MAX_NEW_TOKENS = 700


@dataclass(frozen=True)
class Model:
    name: str
    revision: str
    four_bit: bool
    batch_size: int


MODELS = {
    "small": Model("Qwen/Qwen3-1.7B", "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e", False, 16),
    "reference": Model("Qwen/Qwen3-8B", "b968826d9c46dd6066d109eabc6255188de91218", True, 8),
}


def finished_rows(out: Path, model: Model) -> list[dict]:
    """Rows already done with this exact model and prompt. A half-written last line is dropped."""
    rows = []
    for line in out.read_text().splitlines() if out.exists() else []:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("prompt_version") == PROMPT_VERSION and row.get("revision") == model.revision:
            rows.append(row)
    return rows


def run(rows: list[dict], generate, out: Path, model_key: str, batch_size: int) -> None:
    model = MODELS[model_key]
    done = finished_rows(out, model)
    partial = out.with_suffix(".part")
    partial.write_text("".join(json.dumps(r) + "\n" for r in done))
    partial.replace(out)
    seen = {r["id"] for r in done}
    todo = sorted((r for r in rows if r["id"] not in seen), key=lambda r: len(r["narrative"]))
    print(f"{len(done)} already done, {len(todo)} to do", flush=True)
    with out.open("a") as f:
        for i in range(0, len(todo), batch_size):
            batch = todo[i : i + batch_size]
            start = time.perf_counter()
            answers = generate([build_messages(r["narrative"]) for r in batch])
            each = round((time.perf_counter() - start) * 1000 / len(batch))
            for row, raw in zip(batch, answers, strict=True):
                f.write(json.dumps({
                    "id": row["id"], "model": model.name, "revision": model.revision,
                    "prompt_version": PROMPT_VERSION, "raw": raw, "latency_ms": each,
                }) + "\n")
            f.flush()
            print(f"{i + len(batch)}/{len(todo)}  {each} ms per report", flush=True)


def answer_batch(tokenizer, network, batch: list[list[dict]]) -> list[str]:
    """The live demo uses this too, so its answers match the measured ones."""
    import torch

    texts = [
        tokenizer.apply_chat_template(m, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        for m in batch
    ]
    inputs = tokenizer(texts, return_tensors="pt", padding=True).to(network.device)
    with torch.inference_mode():
        output = network.generate(
            **inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False,
            temperature=None, top_p=None, top_k=None,
        )
    return tokenizer.batch_decode(output[:, inputs["input_ids"].shape[1] :], skip_special_tokens=True)


def load(model: Model):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    if not torch.cuda.is_available():
        sys.exit("No GPU found. In Kaggle, set Accelerator to GPU T4 x2 and run again.")
    tokenizer = AutoTokenizer.from_pretrained(model.name, revision=model.revision, padding_side="left")
    options = {}
    if model.four_bit:
        options["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16
        )
    network = AutoModelForCausalLM.from_pretrained(
        model.name, revision=model.revision, dtype=torch.float16, device_map={"": 0}, **options
    ).eval()

    return lambda batch: answer_batch(tokenizer, network, batch)


def choose(rows: list[dict], chosen: str | None, ids: str | None, limit: int | None) -> list[dict]:
    if chosen:
        rows = [r for r in rows if r["set"] == chosen]
    if ids:
        rows = [r for r in rows if r["id"] in set(ids.split(","))]
    return rows[:limit]


def take_part(rows: list[dict], part: str | None) -> list[dict]:
    """Share the reports between GPUs. Dealing them out by length gives each the same work."""
    if not part:
        return rows
    number, _, total = part.partition("/")
    if not (number.isdigit() and total.isdigit() and 1 <= int(number) <= int(total)):
        raise ValueError(f"part must look like 1/2, not {part}")
    return sorted(rows, key=lambda r: len(r["narrative"]))[int(number) - 1 :: int(total)]


def report(rows: list[dict], out: Path) -> None:
    narratives = {r["id"]: r["narrative"] for r in rows}
    results = [parse_output(r["raw"], narratives[r["id"]]) for r in map(json.loads, out.open()) if r["id"] in narratives]
    offered = sum(r.quotes_total for r in results)
    print(f"Answers: {len(results)}. Problems: {dict(Counter(r.error for r in results if r.error)) or 'none'}")
    for reason, count in Counter(r.detail for r in results if r.error).most_common(15):
        print(f"  {count} x {reason[:160]}")
    print(f"Quotes that match the report exactly: {sum(r.quotes_found for r in results)} of {offered}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--input", type=Path, default=Path(__file__).resolve().parent / "input.jsonl")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--set", choices=("golden", "tune", "demo", "hard", "train"), help="only this set; use tune for trials")
    parser.add_argument("--ids", help="comma-separated report ids; default is all")
    parser.add_argument("--limit", type=int, help="only the first N reports, for a quick trial")
    parser.add_argument("--part", help="1/2 or 2/2, to share the reports between two GPUs")
    args = parser.parse_args()
    rows = take_part([json.loads(line) for line in args.input.open()], args.part)
    rows = choose(rows, args.set, args.ids, args.limit)
    model = MODELS[args.model]
    run(rows, load(model), args.out, args.model, model.batch_size)
    report(rows, args.out)


if __name__ == "__main__":
    main()
