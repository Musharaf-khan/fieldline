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
  - Qwen/Qwen3-1.7B
---

Turns one FDA infusion pump report into a structured record, with quotes checked
against the text. This is the live part of Fieldline.

- Don't paste private or patient information.
- The small model makes mistakes. Fieldline publishes how often.
- Not medical advice.
