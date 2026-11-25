import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const WEB_ROOT = path.resolve(__dirname, "web");
const MODULES_ROOT = path.resolve(__dirname, "modules");
const PUBLIC_ROOT = path.resolve(__dirname, "public");

const PORT = Number(
  process.env.RESONANCE_DEV_PORT ||
    (process.env.PORT && process.env.PORT !== "8080" ? process.env.PORT : "3000")
);
const HOST = process.env.HOST || "0.0.0.0";

const SERVICE_TARGETS = {
  bot: process.env.BOT_BASE_URL || "http://127.0.0.1:8443",
  agent: process.env.AGENT_BASE_URL || "http://127.0.0.1:8444",
  videology: process.env.VIDEOLOGY_BASE_URL || "http://127.0.0.1:8445",
};

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".ttf": "font/ttf",
  ".wav": "audio/wav",
  ".mp3": "audio/mpeg",
  ".ogg": "audio/ogg",
  ".wasm": "application/wasm",
};

function resolveSafePath(baseDir, relPath) {
  const clean = relPath.replace(/^\/+/, "");
  const resolved = path.resolve(baseDir, clean);
  if (resolved !== baseDir && !resolved.startsWith(baseDir + path.sep)) {
    return null;
  }
  return resolved;
}

function sendFile(res, filePath, method = "GET") {
  const ext = path.extname(filePath).toLowerCase();
  const mime = MIME_TYPES[ext] || "application/octet-stream";
  const headers = {
    "Content-Type": mime,
    "Cache-Control": "no-cache, no-store, must-revalidate",
    Pragma: "no-cache",
    Expires: "0",
  };
  res.writeHead(200, headers);
  if (method === "HEAD") {
    res.end();
    return;
  }
  const stream = fs.createReadStream(filePath);
  stream.on("error", () => {
    if (!res.headersSent) {
      res.writeHead(500, { "Content-Type": "text/plain; charset=utf-8" });
    }
    res.end("Failed to read file");
  });
  stream.pipe(res);
}

function proxyRequest(req, res, service, upstreamPath) {
  const targetBase = SERVICE_TARGETS[service];
  if (!targetBase) {
    res.writeHead(404, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ detail: `Unknown service '${service}'` }));
    return;
  }
  let targetUrl;
  try {
    targetUrl = new URL(upstreamPath, targetBase.endsWith("/") ? targetBase : `${targetBase}/`);
  } catch {
    res.writeHead(400, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ detail: "Invalid proxy URL" }));
    return;
  }

  const headers = { ...req.headers };
  delete headers.host;
  delete headers.connection;

  const proxyReq = http.request(
    targetUrl,
    {
      method: req.method,
      headers,
      timeout: 5000,
    },
    (proxyRes) => {
      res.writeHead(proxyRes.statusCode || 502, proxyRes.headers);
      proxyRes.pipe(res);
    }
  );

  proxyReq.on("error", (err) => {
    if (!res.headersSent) {
      res.writeHead(502, { "Content-Type": "application/json; charset=utf-8" });
    }
    res.end(JSON.stringify({ detail: `${service} service unreachable (${err.message})` }));
  });

  proxyReq.on("timeout", () => {
    proxyReq.destroy(new Error("Upstream timeout"));
  });

  req.pipe(proxyReq);
}

const server = http.createServer((req, res) => {
  const rawUrl = req.url || "/";
  const parsed = new URL(rawUrl, `http://127.0.0.1:${PORT}`);
  const pathname = decodeURIComponent(parsed.pathname);
  const method = req.method || "GET";

  // Unified gateway probe endpoint (reports standalone Python gateway absent in preview mode)
  if (pathname === "/api/shell/status") {
    res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ gateway: false }));
    return;
  }

  // Proxy /proxy/{service}/... and /api/{service}/... to local backends if active
  const proxyMatch = pathname.match(/^\/proxy\/(bot|agent|videology)(\/.*)?$/);
  if (proxyMatch) {
    const sub = (proxyMatch[2] || "/") + (parsed.search || "");
    proxyRequest(req, res, proxyMatch[1], sub);
    return;
  }

  const apiCompatMatch = pathname.match(/^\/api\/(bot|agent|videology)(\/.*)?$/);
  if (apiCompatMatch) {
    const sub = `/api${apiCompatMatch[2] || "/"}` + (parsed.search || "");
    proxyRequest(req, res, apiCompatMatch[1], sub);
    return;
  }

  if (method !== "GET" && method !== "HEAD") {
    res.writeHead(405, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Method Not Allowed");
    return;
  }

  let candidate = null;
  if (pathname.startsWith("/modules/")) {
    candidate = resolveSafePath(MODULES_ROOT, pathname.slice("/modules/".length));
  } else if (pathname.startsWith("/public/")) {
    candidate = resolveSafePath(PUBLIC_ROOT, pathname.slice("/public/".length));
  } else {
    const rel = pathname === "/" ? "index.html" : pathname;
    candidate = resolveSafePath(WEB_ROOT, rel);
  }

  if (!candidate) {
    res.writeHead(403, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Forbidden");
    return;
  }

  fs.stat(candidate, (err, stats) => {
    if (!err && stats.isDirectory()) {
      const idx = path.join(candidate, "index.html");
      if (fs.existsSync(idx)) {
        sendFile(res, idx, method);
        return;
      }
    }
    if (!err && stats.isFile()) {
      sendFile(res, candidate, method);
      return;
    }
    if (!pathname.startsWith("/modules/") && !pathname.startsWith("/api/") && !path.extname(pathname)) {
      const fallback = path.join(WEB_ROOT, "index.html");
      if (fs.existsSync(fallback)) {
        sendFile(res, fallback, method);
        return;
      }
    }
    res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Not Found");
  });
});

server.listen(PORT, HOST, () => {
  console.log(`Resonance Web Shell dev server listening on http://${HOST}:${PORT}`);
});
