import type { Config, LiveResponse } from "./types";

const LIVE_TIMEOUT_MS = 90_000;

export async function runLiveExtraction(
  config: Config,
  text: string,
  signal?: AbortSignal,
): Promise<LiveResponse> {
  if (!config.live.url) {
    throw new Error("Live extraction URL is not configured.");
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(new Error("timeout")), LIVE_TIMEOUT_MS);
  const onParentAbort = () => controller.abort(signal?.reason);
  signal?.addEventListener("abort", onParentAbort, { once: true });

  try {
    if (config.live.kind === "api") {
      const res = await fetch(config.live.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
        signal: controller.signal,
      });
      if (!res.ok) {
        throw new Error(`Live service returned status ${res.status}.`);
      }
      const data = (await res.json()) as LiveResponse;
      return {
        extraction: data.extraction ?? null,
        extraction_error: data.extraction_error ?? null,
      };
    }

    if (config.live.kind === "gradio") {
      const { Client } = await import("@gradio/client");
      const client = await Client.connect(config.live.url);
      const result = await client.predict("/extract", [text]);
      const payload = Array.isArray(result.data) ? result.data[0] : result.data;
      const parsed =
        typeof payload === "string" ? (JSON.parse(payload) as LiveResponse) : (payload as LiveResponse);
      return {
        extraction: parsed?.extraction ?? null,
        extraction_error: parsed?.extraction_error ?? null,
      };
    }

    throw new Error("Live extraction is not enabled.");
  } finally {
    window.clearTimeout(timer);
    signal?.removeEventListener("abort", onParentAbort);
  }
}
