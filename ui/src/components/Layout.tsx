import type { ReactNode } from "react";
import type { Config } from "../lib/types";
import type { Route } from "../lib/router";

interface LayoutProps {
  config: Config | null;
  route: Route;
  showSampleBanner: boolean;
  snapshotDate: string | null;
  children: ReactNode;
}

export function Layout({
  config,
  route,
  showSampleBanner,
  snapshotDate,
  children,
}: LayoutProps) {
  const showBoard = config?.features.board ?? false;
  const showLive = config?.features.live ?? false;

  const isReports = route.name === "reports" || route.name === "report";

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>

      <header className="site-header">
        <div className="site-header-inner">
          <a className="site-brand" href="#/">
            Fieldline
          </a>
          <nav className="site-nav" aria-label="Main navigation">
            <a href="#/" aria-current={isReports ? "page" : undefined}>
              Reports
            </a>
            <a href="#/results" aria-current={route.name === "results" ? "page" : undefined}>
              Results
            </a>
            {showBoard && (
              <a href="#/board" aria-current={route.name === "board" ? "page" : undefined}>
                Board
              </a>
            )}
            {showLive && (
              <a href="#/try" aria-current={route.name === "try" ? "page" : undefined}>
                Try it
              </a>
            )}
          </nav>
        </div>
      </header>

      {showSampleBanner && (
        <div className="sample-banner" role="status">
          Sample data. These are not real results.
        </div>
      )}

      <main id="main-content" className="site-main">
        {children}
      </main>

      <footer className="site-footer">
        <div className="site-footer-inner">
          <p>
            Based on public FDA reports, which can be incomplete or unverified. Reports do not
            prove a device caused harm, and counts are not failure rates. Not medical advice.
          </p>
          {snapshotDate && <p>Snapshot date: {snapshotDate}</p>}
        </div>
      </footer>
    </div>
  );
}
