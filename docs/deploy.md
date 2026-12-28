# Putting Fieldline online

Nothing here runs by itself. Each step needs the owner's go-ahead.

## Before you start

- The live service needs a Hugging Face account that is **over 30 days old with a
  verified email**. Younger accounts can publish the main site with live extraction off.
- `fieldline evaluate` has run (with `--ai-labels` while no person has checked the labels).

## 1. Live service (Gradio Space, ZeroGPU)

1. `fieldline space-pack` writes `build/space`.
2. Create a Space: SDK Gradio, hardware ZeroGPU.
3. Upload everything inside `build/space`, keeping the `fieldline` folder.
4. When it says Running, paste a practice report on its page and compare the answer
   with the saved one.

## 2. Main site (Static Space)

1. `fieldline export --live-url https://OWNER-SPACE.hf.space`, or leave out
   `--live-url` to switch live extraction off.
2. Build the screen: `cd ui && npm ci && npm run build`.
3. Upload the contents of `ui/dist`, with `site/data` as its `data` folder and `space/site/README.md`
   beside `index.html`. Use `hf upload`: dragging files into the browser flattens folders.

## 3. Check

- Open the public link signed out, on a computer and on a phone.
- Pause the live Space. Saved reports must still work, and "Try it" must say it is busy.

## Limits (Hugging Face docs, checked 2026-12-27)

- Signed-out visitors get 2 minutes of GPU time a day, free accounts 5.
- There is also an undocumented "runs limit". In our test, a signed-out visitor was stopped after 3 runs.
- Free accounts can host 2 ZeroGPU Spaces.
- The first request after a quiet period can be slow or fail. The screen says so.
