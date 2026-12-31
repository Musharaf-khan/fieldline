"""Live extraction for the Fieldline site: one report in, one checked record out.

Runs as a free Hugging Face ZeroGPU Space. It uses the same prompt, model version and
checks as the saved results. Reports are not stored.
"""

import os

from fieldline.extract import build_messages, parse_output
from run_extract import MODELS, answer_batch

MIN_CHARS, MAX_CHARS = 20, 4000  # the screen has the same limits
ADAPTER = "musharafkhan/fieldline-qwen3-1.7b"  # our trained weights, added on top of the base model
ADAPTER_REVISION = "20504b93d2c6e34072c403c6f1d00da37c1692b9"  # holds exactly the weights that were scored
GPU_SECONDS = 30  # signed-out visitors get 2 minutes of GPU a day, so don't reserve more than needed


def answer(text: str | None, generate) -> dict:
    if not text or len(text.strip()) < MIN_CHARS or len(text) > MAX_CHARS:
        raise ValueError(f"Paste a report of {MIN_CHARS} to {MAX_CHARS:,} characters.")
    result = parse_output(generate([build_messages(text)])[0], text)
    return {
        "extraction": result.extraction.model_dump() if result.extraction else None,
        "extraction_error": result.error,
    }


def page(generate):
    import gradio as gr

    def extract(text):
        try:
            return answer(text, generate)
        except ValueError as error:
            raise gr.Error(str(error)) from error

    return gr.Interface(
        extract,
        gr.Textbox(label="Report text", lines=8, max_length=MAX_CHARS),
        gr.JSON(label="Record"),
        title="Fieldline: live extraction",
        description="Turns an infusion pump report into a structured record. "
        "Don't paste private or patient information. Not medical advice.",
        api_name="extract",
        flagging_mode="never",
    ).queue(max_size=20)


def main() -> None:
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
    import spaces  # must come before torch
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    base = MODELS["small"]
    tokenizer = AutoTokenizer.from_pretrained(base.name, revision=base.revision, padding_side="left")
    network = AutoModelForCausalLM.from_pretrained(base.name, revision=base.revision, dtype=torch.float16)
    # The free GPU isn't attached yet, so load on the CPU first.
    network = PeftModel.from_pretrained(network, ADAPTER, revision=ADAPTER_REVISION, torch_device="cpu")
    network = network.to("cuda").eval()

    @spaces.GPU(duration=GPU_SECONDS)
    def generate(batch):
        return answer_batch(tokenizer, network, batch)

    page(generate).launch(ssr_mode=False)


if __name__ == "__main__":
    main()
