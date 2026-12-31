---
title: Fieldline Live Extraction
emoji: 📋
colorFrom: blue
colorTo: gray
sdk: gradio
sdk_version: 6.34.0
python_version: 3.12.12
app_file: app.py
pinned: false
models:
  - musharafkhan/fieldline-qwen3-1.7b
  - Qwen/Qwen3-1.7B
---

Turns one FDA infusion pump report into a structured record, with quotes checked
against the text. This is the live part of Fieldline. It runs our
[trained model](https://huggingface.co/musharafkhan/fieldline-qwen3-1.7b).

- Don't paste private or patient information.
- The model makes mistakes. Its page says which ones, and how often.
- Not medical advice.
