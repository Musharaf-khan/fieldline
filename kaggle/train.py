"""Fine-tune Qwen3-1.7B on the big model's checked answers, on one Kaggle GPU.

    python train.py --trial            # about 10 minutes: checks memory and estimates the full run
    python train.py --out trained      # the full run; start it again to continue after a stop

It trains a LoRA adapter: small extra weights, with the original model left unchanged.
"""

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_extract  # noqa: E402
from fieldline.extract import PROMPT_VERSION, build_messages  # noqa: E402

SEED = 20261227
LIMIT = 4096  # tokens; longer examples are dropped, never cut
EPOCHS = 2
BATCH = 16  # examples per step, sent one at a time so nothing needs padding
CHECKS = 6  # about how often the held-out loss is measured in a full run
TRIAL, TRIAL_LONGEST, TRIAL_HELD_OUT = 100, 16, 20
LORA = {
    "r": 16, "lora_alpha": 32, "lora_dropout": 0.05,
    "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
}
LEARNING_RATE = 2e-4


def encode(tokenizer, narrative: str, answer: str, limit: int = LIMIT) -> dict | None:
    """Token ids and labels. Only the answer and its end mark are learned, not the prompt."""
    prompt = tokenizer(run_extract.prompt_text(tokenizer, build_messages(narrative)), add_special_tokens=False)
    reply = tokenizer(answer + tokenizer.eos_token, add_special_tokens=False)["input_ids"]
    ids = prompt["input_ids"] + reply
    if len(ids) > limit:
        return None
    return {"input_ids": ids, "labels": [-100] * len(prompt["input_ids"]) + reply, "answer_tokens": len(reply)}


def trial_rows(rows: list[dict]) -> list[dict]:
    """The longest examples, which need the most memory, and a random mix of the others."""
    ordered = sorted(rows, key=lambda r: (len(r["narrative"]) + len(r["answer"]), r["id"]))
    longest, others = ordered[-TRIAL_LONGEST:], ordered[:-TRIAL_LONGEST]
    return longest + random.Random(SEED).sample(others, min(len(others), TRIAL - TRIAL_LONGEST))


def estimate_hours(tokens: int, tokens_per_second: float, held_out: int, check_seconds: float) -> float:
    return (tokens * EPOCHS / tokens_per_second + CHECKS * held_out * check_seconds) / 3600


def read(name: str) -> list[dict]:
    return [json.loads(line) for line in (HERE / name).open()]


def collate(batch: list[dict]) -> dict:
    import torch

    (row,) = batch
    return {
        "input_ids": torch.tensor([row["input_ids"]]),
        "attention_mask": torch.ones(1, len(row["input_ids"]), dtype=torch.long),
        "labels": torch.tensor([row["labels"]]),
        # Scores for every prompt token would fill the GPU. One extra position predicts the first answer token.
        "logits_to_keep": row["answer_tokens"] + 1,
    }


def answer_loss(outputs, labels, num_items_in_batch=None):
    import torch.nn.functional as F

    scores = outputs.logits[:, :-1].float()
    wanted = labels[:, -scores.shape[1] :]
    total = F.cross_entropy(scores.flatten(0, 1), wanted.flatten(), ignore_index=-100, reduction="sum")
    return total / (num_items_in_batch if num_items_in_batch is not None else (wanted != -100).sum())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial", action="store_true", help="a short run on 100 examples")
    parser.add_argument("--out", type=Path, help="folder for the adapter; default is trial or trained")
    args = parser.parse_args()
    out = args.out or Path("trial" if args.trial else "trained")

    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainerCallback, TrainingArguments
    from transformers.trainer_utils import get_last_checkpoint

    if not torch.cuda.is_available():
        sys.exit("No GPU found. In Kaggle, set Accelerator to GPU T4 x2 and run again.")
    base = run_extract.MODELS["small"]
    tokenizer = AutoTokenizer.from_pretrained(base.name, revision=base.revision)
    rows, held_out = read("train.jsonl"), read("held_out.jsonl")
    everything = [encode(tokenizer, r["narrative"], r["answer"]) for r in rows]
    checks = [encode(tokenizer, r["narrative"], r["answer"]) for r in held_out]
    print(f"Too long and dropped: {everything.count(None)} to train on, {checks.count(None)} held out", flush=True)
    everything, checks = [e for e in everything if e], [e for e in checks if e]
    examples = everything
    if args.trial:
        examples = [e for r in trial_rows(rows) if (e := encode(tokenizer, r["narrative"], r["answer"]))]
    all_checks, checks = len(checks), checks[:TRIAL_HELD_OUT] if args.trial else checks
    print(f"{len(examples)} to train on, {len(checks)} held out", flush=True)

    torch.manual_seed(SEED)
    network = AutoModelForCausalLM.from_pretrained(
        base.name, revision=base.revision, dtype=torch.float16, device_map={"": 0}
    )
    network.config.use_cache = False
    # The frozen weights stay in half precision; peft keeps the new ones in full precision, as fp16 needs.
    network = get_peft_model(network, LoraConfig(task_type="CAUSAL_LM", **LORA))
    network.print_trainable_parameters()

    data = hashlib.sha256((HERE / "train.jsonl").read_bytes() + (HERE / "held_out.jsonl").read_bytes()).hexdigest()
    work = out / f"checkpoints-{data[:8]}"
    every = 0.999 if args.trial else 1 / CHECKS  # a share of all steps
    settings = TrainingArguments(
        output_dir=str(work), seed=SEED, report_to="none", remove_unused_columns=False,
        num_train_epochs=1 if args.trial else EPOCHS, learning_rate=LEARNING_RATE, lr_scheduler_type="cosine",
        warmup_steps=0.05, per_device_train_batch_size=1, per_device_eval_batch_size=1,
        gradient_accumulation_steps=BATCH, fp16=True, gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False}, logging_steps=1 if args.trial else 5,
        eval_strategy="steps", eval_steps=every, save_strategy="steps", save_steps=every, save_total_limit=2,
        prediction_loss_only=True, load_best_model_at_end=True, metric_for_best_model="eval_loss",
        greater_is_better=False, disable_tqdm=True, label_names=["labels"],
    )

    class Clock(TrainerCallback):
        seconds = 0.0

        def on_step_begin(self, *_, **__):
            self.start = time.perf_counter()

        def on_step_end(self, *_, **__):
            torch.cuda.synchronize()
            self.seconds += time.perf_counter() - self.start

    clock = Clock()
    trainer = Trainer(
        model=network, args=settings, data_collator=collate, train_dataset=examples, eval_dataset=checks,
        compute_loss_func=answer_loss, callbacks=[clock],
    )
    before = trainer.evaluate()
    print(f"Held-out loss before training: {before['eval_loss']:.4f}", flush=True)
    unfinished = work.exists() and not args.trial  # a trial always starts afresh, so its timing is right
    trainer.train(resume_from_checkpoint=get_last_checkpoint(str(work)) if unfinished else None)
    after = trainer.evaluate()
    print(f"Held-out loss after training, best checkpoint: {after['eval_loss']:.4f}")

    adapter = out / "adapter"
    trainer.save_model(str(adapter))
    weights = hashlib.sha256((adapter / "adapter_model.safetensors").read_bytes()).hexdigest()
    (adapter / "base.json").write_text(json.dumps({
        "base_name": base.name, "base_revision": base.revision, "prompt_version": PROMPT_VERSION,
        "adapter_sha256": weights, "data_sha256": data, "trial": args.trial,
        "examples": len(examples), "held_out": len(checks), "steps": trainer.state.global_step,
        "loss_before": before["eval_loss"], "loss_after": after["eval_loss"],
        "settings": {"epochs": settings.num_train_epochs, "learning_rate": LEARNING_RATE, "batch": BATCH, **LORA},
    }, indent=2) + "\n")
    print(f"Saved {adapter}  {weights[:12]}")
    used, size = torch.cuda.max_memory_allocated() / 2**30, torch.cuda.get_device_properties(0).total_memory / 2**30
    print(f"Most GPU memory used: {used:.1f} of {size:.1f} GB")
    if args.trial:
        speed = sum(len(e["input_ids"]) for e in examples) / clock.seconds
        total = sum(len(e["input_ids"]) for e in everything)
        hours = estimate_hours(total, speed, all_checks, after["eval_runtime"] / len(checks))
        print(f"Speed: {speed:.0f} tokens a second. The full run should take about {hours:.1f} hours.")


if __name__ == "__main__":
    main()
