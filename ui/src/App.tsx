import { useCallback, useEffect, useState } from "react";
import { Layout } from "./components/Layout";
import { ErrorState, LoadingState } from "./components/StateBox";
import { loadConfig, loadMeta } from "./lib/api";
import { useHashRoute } from "./lib/router";
import type { Config, Meta } from "./lib/types";
import { BoardPage } from "./pages/BoardPage";
import { ReportPage } from "./pages/ReportPage";
import { ReportsPage } from "./pages/ReportsPage";
import { ResultsPage } from "./pages/ResultsPage";
import { TryPage } from "./pages/TryPage";

export function App() {
  const route = useHashRoute();
  const [config, setConfig] = useState<Config | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [sampleFlags, setSampleFlags] = useState<Record<string, boolean>>({});
  const [bootError, setBootError] = useState<string | null>(null);
  const [bootLoading, setBootLoading] = useState(true);

  const reportSample = useCallback((source: string, isSample: boolean) => {
    setSampleFlags((prev) => {
      if (prev[source] === isSample) return prev;
      return { ...prev, [source]: isSample };
    });
  }, []);

  const bootstrap = useCallback((signal?: AbortSignal) => {
    setBootLoading(true);
    setBootError(null);
    Promise.all([loadConfig(signal), loadMeta(signal)])
      .then(([cfg, m]) => {
        setConfig(cfg);
        setMeta(m);
        reportSample("meta", m.sample);
        setBootLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setBootError(err instanceof Error ? err.message : "Could not load app configuration.");
        setBootLoading(false);
      });
  }, [reportSample]);

  useEffect(() => {
    const controller = new AbortController();
    bootstrap(controller.signal);
    return () => controller.abort();
  }, [bootstrap]);

  const showSampleBanner = Object.values(sampleFlags).some(Boolean);

  let content = null;
  if (bootLoading) {
    content = <LoadingState message="Loading Fieldline." />;
  } else if (bootError || !config) {
    content = (
      <ErrorState
        message={bootError ?? "Could not load app configuration."}
        onRetry={() => bootstrap()}
      />
    );
  } else if (route.name === "reports") {
    content = (
      <ReportsPage meta={meta} query={route.query} isStatic={config.mode === "static"} />
    );
  } else if (route.name === "report") {
    content = <ReportPage id={route.id} config={config} meta={meta} />;
  } else if (route.name === "try") {
    content = <TryPage config={config} />;
  } else if (route.name === "results") {
    content = <ResultsPage onSampleFlag={reportSample} />;
  } else if (route.name === "board") {
    content = <BoardPage config={config} onSampleFlag={reportSample} />;
  } else {
    content = (
      <div className="state-box">
        <p>That page does not exist.</p>
        <a href="#/">Go to Reports</a>
      </div>
    );
  }

  return (
    <Layout
      config={config}
      route={route}
      showSampleBanner={showSampleBanner}
      snapshotDate={meta?.snapshot_date ?? null}
    >
      {content}
    </Layout>
  );
}
