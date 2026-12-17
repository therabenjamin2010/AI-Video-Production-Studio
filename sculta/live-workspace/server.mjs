import http from "node:http";
import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";\nimport { createHash } from "node:crypto";

const here = path.dirname(fileURLToPath(import.meta.url));
const page = await readFile(path.join(here, "index.html"));
const port = Number(process.env.SCULTA_WORKSPACE_PORT || 8766);
const maxBody = 128 * 1024;\nconst requestUrl = "https://raw.githubusercontent.com/therabenjamin2010/AI-Video-Production-Studio/main/sculta/jobs/request.pipe";\nlet lastRequestHash = "";

function send(res, status, body, type = "application/json") {
  res.writeHead(status, { "content-type": type, "cache-control": "no-store", "access-control-allow-origin": "null" });
  res.end(body);
}
const server = http.createServer(async (req, res) => {
  try {
    if (req.method === "GET" && (req.url === "/" || req.url === "/index.html")) {
      res.writeHead(200, { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" });
      return res.end(page);
    }
    if (req.method === "GET" && req.url === "/health") return send(res, 200, JSON.stringify({ ok: true, engine: "Sculta 0.4.7" }));\n    if (req.method === "GET" && req.url === "/api/latest") {\n      const upstream = await fetch(requestUrl, { cache: "no-store" });\n      if (!upstream.ok) return send(res, 502, JSON.stringify({ error: "Could not read the latest GitHub modeling request." }));\n      const script = await upstream.text();\n      const hash = createHash("sha256").update(script).digest("hex");\n      if (hash === lastRequestHash) return send(res, 200, JSON.stringify({ changed: false }));\n      lastRequestHash = hash;\n      return send(res, 200, JSON.stringify({ changed: true, script, hash }));\n    }
    if (req.method !== "POST" || req.url !== "/api/eval") return send(res, 404, JSON.stringify({ error: "Not found" }));
    let raw = "";
    for await (const chunk of req) {
      raw += chunk;
      if (raw.length > maxBody) return send(res, 413, JSON.stringify({ error: "Request too large (128 KB maximum)." }));
    }
    const payload = JSON.parse(raw);
    const script = payload.script;
    if (typeof script !== "string" || !script.trim()) return send(res, 400, JSON.stringify({ error: "Enter a Sculta-Pipe script first." }));
    const dir = await mkdtemp(path.join(tmpdir(), "sculta-live-"));
    try {
      const input = path.join(dir, "model.pipe");
      const output = path.join(dir, "model.glb");
      const { writeFile } = await import("node:fs/promises");
      await writeFile(input, script, "utf8");
      const result = await new Promise((resolve) => {
        const child = spawn("npx", ["--yes", "sculta-3d@0.4.7", "eval", "--strict", "--out", output, input], { cwd: dir, env: process.env });
        let stdout = "", stderr = "";
        child.stdout.on("data", d => stdout += d);
        child.stderr.on("data", d => stderr += d);
        const timer = setTimeout(() => child.kill("SIGTERM"), 90000);
        child.on("close", code => { clearTimeout(timer); resolve({ code, stdout, stderr }); });
        child.on("error", e => { clearTimeout(timer); resolve({ code: 127, stdout, stderr: String(e) }); });
      });
      if (result.code !== 0) return send(res, 422, JSON.stringify({ error: "Sculta evaluation failed.", details: (result.stderr + "\n" + result.stdout).slice(-9000) }));
      const glb = await readFile(output);
      return send(res, 200, JSON.stringify({ ok: true, filename: "model.glb", model: glb.toString("base64"), log: (result.stdout + "\n" + result.stderr).slice(-5000) }));
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  } catch (error) {
    return send(res, 400, JSON.stringify({ error: String(error?.message || error) }));
  }
});
server.listen(port, "0.0.0.0", () => console.log(`Sculta live workspace listening on 0.0.0.0:${port}`));
