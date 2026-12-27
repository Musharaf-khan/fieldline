import { useEffect, useState } from "react";

export type Route =
  | { name: "reports"; query: URLSearchParams }
  | { name: "report"; id: string }
  | { name: "try" }
  | { name: "results" }
  | { name: "board" }
  | { name: "not_found"; path: string };

export function parseHash(hash: string): Route {
  const stripped = hash.startsWith("#") ? hash.slice(1) : hash;
  const qIndex = stripped.indexOf("?");
  const rawPath = qIndex === -1 ? stripped : stripped.slice(0, qIndex);
  const rawSearch = qIndex === -1 ? "" : stripped.slice(qIndex + 1);
  const path = rawPath === "" ? "/" : rawPath;
  const query = new URLSearchParams(rawSearch);

  if (path === "/" || path === "/reports") {
    return { name: "reports", query };
  }
  if (path.startsWith("/reports/")) {
    const id = decodeURIComponent(path.slice("/reports/".length));
    if (/^\d+$/.test(id)) {
      return { name: "report", id };
    }
    return { name: "not_found", path };
  }
  if (path === "/try") {
    return { name: "try" };
  }
  if (path === "/results") {
    return { name: "results" };
  }
  if (path === "/board") {
    return { name: "board" };
  }
  return { name: "not_found", path };
}

export function buildReportsHash(query: URLSearchParams): string {
  const qs = query.toString();
  return qs ? `#/?${qs}` : "#/";
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));

  useEffect(() => {
    const onHashChange = () => {
      setRoute(parseHash(window.location.hash));
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  return route;
}

export function replaceHash(hash: string): void {
  if (window.location.hash === hash) return;
  window.history.replaceState(null, "", hash);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}
