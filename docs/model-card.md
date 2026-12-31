---
library_name: peft
base_model: Qwen/Qwen3-1.7B
license: apache-2.0
language: en
pipeline_tag: text-generation
tags: [lora, information-extraction, medical-devices, openfda]
---

# Fieldline Qwen3-1.7B

Reads an FDA infusion pump report and returns a structured record: problem codes, component, patient outcome, cause
and a summary, with an exact quote behind each answer.

It is a LoRA adapter: small extra weights (17.4 million) used on top of
[Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B). It learned from the answers of a larger model, Qwen3-8B.

[Live site](https://huggingface.co/spaces/musharafkhan/fieldline) ·
[Code](https://github.com/Musharaf-khan/fieldline)

**Not for medical, safety or regulatory decisions.** It makes mistakes, including about patient harm.

## Scores

100 test reports from 2022 or later. Ranges are 95% intervals. All models had the same prompt, reports and labels.

| | Problem codes (F1) | Component | Outcome | Exact quotes | Usable answers |
|---|---|---|---|---|---|
| Qwen3-1.7B, untrained | 41% (31 to 51) | 43% (33 to 53) | 47% (37 to 57) | 87% (81 to 92) | 66% (57 to 75) |
| **This model** | 60% (51 to 69) | 54% (45 to 64) | 84% (76 to 91) | 97% (94 to 99) | 97% (93 to 100) |
| Qwen3-8B, 4-bit | 60% (51 to 68) | 60% (50 to 70) | 82% (74 to 89) | 96% (94 to 99) | 99% (97 to 100) |

- **Against the untrained model:** clearly better on all of these except component, where the gain could be chance.
- **Against Qwen3-8B:** no clear gap was found. That does not prove they are equal: 100 reports could hide a
  difference of several points.
- **30 made-up tricky reports:** it passes 17, Qwen3-8B passes 14 and the untrained model 6.
- **Cause:** it scores 90% on saying whether a cause is stated, but that is not a sign of skill. Only 5 of the 100
  reports state one, so always answering "no cause" would score 95%. It found 4 of the 5 and invented 6.

The model was trained once and fixed before it was scored on these reports. Full details:
[results](https://github.com/Musharaf-khan/fieldline/blob/main/docs/results.md).

### How the test labels were made

- **An AI assistant (Claude) wrote all 100 test labels. The scores use those labels alone and include no human check.**
  Treat them as provisional.
- It worked from the report text, without FDA's codes or any scores. It had earlier seen the untrained small model's
  answers to 3 of the reports.
- It marked 57 of the 100 reports as unclear in some way, so some labels are debatable.
- It also wrote the prompt and the made-up reports, so the labels may favour the prompt's way of reading a report.
- The test labels were never used for training.

## Known failures

Seen in its answers to the test reports and the made-up ones:

- **Names a part the report doesn't mention.** This is most of its component mistakes. It often answers "sensor",
  "pump_mechanism" or "tubing_set" when the right answer is "not stated".
- **Rarely uses "Other".** It picks a specific code, or none, for problems outside the list.
- **Overstates harm.** It has called a missed dose, and a worry about air in the line, an injury.
- **Can miss harm.** It read one reported injury as no harm. There were only 5 deaths and 9 injuries in the test, too
  few to trust it on either.
- **Blames the device when it wasn't at fault.** For a made-up patient death with no pump fault, it reported
  "Excess Flow or Over-Infusion". It also reported an alarm that worked correctly as a problem.
- **Mixes up similar codes,** such as "Device Alarm System" and "False Alarm".
- **Misses problems** when a report describes several.
- **Sometimes returns broken JSON,** as in 3 of the 100 test answers. Always check its output before using it.

An exact quote shows where an answer came from. It doesn't prove the answer is right.

## Training data

- **Source:** 4,000 public [openFDA](https://open.fda.gov/apis/device/event/) infusion pump reports from before 2022,
  answered by Qwen3-8B (4-bit).
- **Kept:** 2,128 answers that passed automatic checks: 1,828 to train on and 300 held out. The rest were dropped, for
  example for a quote that isn't in the report. Nothing was repaired.
- **Quality:** the AI assistant read 30 random kept answers and found a clear mistake in 9. The model learned from some
  wrong answers.
- **Kept apart:** no test report, or near-copy of one, was used. The build stops if one appears.
- **Gaps:** only 9% of kept answers state a cause, and some problem codes have very few examples.

More: [training data](https://github.com/Musharaf-khan/fieldline/blob/main/docs/training-data.md).

## Training settings

| | |
|---|---|
| Base model | Qwen3-1.7B, revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e` |
| Method | LoRA on attention and MLP layers: rank 16, alpha 32, dropout 0.05 |
| Learned from | The answer only, not the prompt |
| Length | 2 epochs, 230 steps, 16 examples per step |
| Learning rate | 2e-4, 5% warm-up, then cosine decay |
| Precision | fp16, base weights frozen |
| Held-out loss | 0.588 before, 0.090 after |
| Hardware | One Kaggle T4 GPU, 3.2 hours |
| Software | transformers 5.27.1, peft 0.22.0, accelerate 1.16.0 |
| Seed | 20261227 |
| Weights (SHA-256) | `7929dc7b358b290da170b49d7b2457fe187ab33b2c2048cd9841f9e3cafa693c` |

## How to use it

It needs the exact prompt it was trained with, which is in the Fieldline code:

```bash
pip install torch transformers==5.27.1 peft==0.22.0 git+https://github.com/Musharaf-khan/fieldline
```

```python
import torch
from fieldline.extract import build_messages, parse_output
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

base, revision = "Qwen/Qwen3-1.7B", "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"
tokenizer = AutoTokenizer.from_pretrained(base, revision=revision)
model = AutoModelForCausalLM.from_pretrained(base, revision=revision, dtype=torch.float16, device_map="cuda")
model = PeftModel.from_pretrained(model, "musharafkhan/fieldline-qwen3-1.7b").eval()

report = "IT WAS REPORTED THAT THE PUMP CASE WAS CRACKED. THERE WAS NO PATIENT INVOLVEMENT."
text = tokenizer.apply_chat_template(
    build_messages(report), tokenize=False, add_generation_prompt=True, enable_thinking=False
)
inputs = tokenizer(text, return_tensors="pt").to(model.device)
output = model.generate(**inputs, max_new_tokens=700, do_sample=False)
answer = tokenizer.decode(output[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)

result = parse_output(answer, report)  # rejects bad output and drops quotes that aren't in the report
print(result.extraction or result.error)
```

## Limits

- Made for US FDA infusion pump reports in English. Nothing else was tested.
- FDA reports can be incomplete or wrong. They don't prove a device caused harm, and counts are not failure rates.
- Reports longer than 4,000 characters were not used in training or testing.
- Don't send it private or patient information you aren't allowed to share.
