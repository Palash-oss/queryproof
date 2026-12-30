// Starts the backend and the frontend together. Ctrl+C stops both.
import { spawn, spawnSync } from "node:child_process";

function install(command, cwd) {
  const { status } = spawnSync(command, { cwd, stdio: "inherit", shell: true });
  if (status !== 0) {
    console.error(`\n"${command}" failed in ${cwd}. You need Node 24 and uv (https://docs.astral.sh/uv/).`);
    process.exit(1);
  }
}

install("uv sync", "backend");
install("npm install --no-audit --no-fund", "frontend");

const servers = [
  spawn("uv run uvicorn queryproof.api:app --reload --port 8000", { cwd: "backend", stdio: "inherit", shell: true }),
  spawn("npm run dev", { cwd: "frontend", stdio: "inherit", shell: true }),
];

let stopping = false;
function stop(code) {
  if (stopping) return;
  stopping = true;
  for (const server of servers) {
    if (server.exitCode !== null) continue;
    // On Windows, kill() ends only the shell and leaves the server running.
    if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(server.pid), "/t", "/f"]);
    else server.kill();
  }
  process.exit(code);
}

for (const server of servers) server.on("exit", (code) => stop(code ?? 1));
process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));

console.log("\nQueryProof opens at http://127.0.0.1:5180\n");
