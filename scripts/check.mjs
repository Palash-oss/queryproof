// Runs the same linting, type checks and tests as CI, side by side.
// Each step's output is printed when it finishes, so steps don't mix.
import { spawn } from "node:child_process";

const steps = [
  ["backend", "uv run ruff check ."],
  ["backend", "uv run ruff format --check ."],
  ["backend", "uv run mypy"],
  ["backend", "uv run pytest -n 4 --dist loadfile"],
  ["frontend", "npm run lint"],
  ["frontend", "npm test"],
  ["frontend", "npm run build"], // Checks types first.
];

function run([cwd, command]) {
  return new Promise((resolve) => {
    const step = spawn(command, { cwd, shell: true });
    let output = "";
    step.stdout.on("data", (text) => (output += text));
    step.stderr.on("data", (text) => (output += text));
    step.on("close", (code) => {
      console.log(`\n${code === 0 ? "ok" : "FAILED"}  ${cwd}: ${command}\n${output}`);
      resolve(code === 0);
    });
  });
}

const results = await Promise.all(steps.map(run));
const failed = steps.filter((_, i) => !results[i]);
for (const [cwd, command] of failed) console.error(`FAILED  ${cwd}: ${command}`);
if (failed.length === 0) console.log("Every check passed.");
process.exit(failed.length === 0 ? 0 : 1);
