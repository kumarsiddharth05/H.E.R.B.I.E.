import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { delimiter, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const pythonPath = process.platform === "win32" ? ["Scripts", "python.exe"] : ["bin", "python"];
const python = [".venv-verify", ".venv"]
  .map(environment => join(root, environment, ...pythonPath))
  .find(existsSync);

if (!python) {
  console.error("No local Python environment found. Follow the Python setup in README.md.");
  process.exitCode = 1;
} else {
  const child = spawn(python, process.argv.slice(2), {
    cwd: root,
    env: {
      ...process.env,
      PYTHONPATH: [join(root, "src"), process.env.PYTHONPATH].filter(Boolean).join(delimiter),
    },
    stdio: "inherit",
  });
  child.on("error", error => {
    console.error(`Could not launch the project Python interpreter (${error.code}).`);
    process.exitCode = 1;
  });
  child.on("exit", (code, signal) => {
    process.exitCode = code ?? (signal === "SIGINT" ? 130 : signal === "SIGTERM" ? 143 : 1);
  });
}
