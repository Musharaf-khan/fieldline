import fs from "node:fs";
import path from "node:path";
import type { IncomingMessage, ServerResponse } from "node:http";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const SAMPLE_DATA_DIR = path.resolve(__dirname, "../sample-data");

function mimeTypeFor(filePath: string): string {
  if (filePath.endsWith(".json")) return "application/json; charset=utf-8";
  if (filePath.endsWith(".txt")) return "text/plain; charset=utf-8";
  return "application/octet-stream";
}

function serveSampleData(): Plugin {
  return {
    name: "serve-sample-data",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((req: IncomingMessage, res: ServerResponse, next: () => void) => {
        const rawUrl = req.url ?? "";
        const pathname = rawUrl.split("?")[0] ?? "";
        const marker = "/data/";
        const idx = pathname.indexOf(marker);
        if (idx === -1) {
          next();
          return;
        }
        const relPath = decodeURIComponent(pathname.slice(idx + marker.length));
        if (!relPath || relPath.includes("\0")) {
          res.statusCode = 400;
          res.end("Invalid path");
          return;
        }
        const target = path.resolve(SAMPLE_DATA_DIR, relPath);
        if (!target.startsWith(SAMPLE_DATA_DIR + path.sep)) {
          res.statusCode = 403;
          res.end("Forbidden");
          return;
        }
        fs.stat(target, (err, stats) => {
          if (err || !stats.isFile()) {
            res.statusCode = 404;
            res.setHeader("Content-Type", "application/json; charset=utf-8");
            res.end(JSON.stringify({ error: "Not found" }));
            return;
          }
          res.statusCode = 200;
          res.setHeader("Content-Type", mimeTypeFor(target));
          res.setHeader("Cache-Control", "no-store");
          fs.createReadStream(target).pipe(res);
        });
      });
    },
  };
}

export default defineConfig({
  base: "./",
  plugins: [react(), serveSampleData()],
  build: {
    outDir: "dist",
    emptyOutDir: true,
    copyPublicDir: false,
  },
});
