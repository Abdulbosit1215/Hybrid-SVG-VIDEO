#!/usr/bin/env node
/**
 * Cross-platform npm CLI & MCP launcher for hybrid-svg-video.
 *
 * Resolution order:
 * 1. Local checkout venv/uv (when running inside the git repository)
 * 2. Globally installed `hybrid-video` binary (uv tool install / pip install)
 * 3. On-demand execution via `uvx` from GitHub (zero manual Python install)
 */

import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const REPO_GIT_URL = "git+https://github.com/Abdulbosit1215/Hybrid-SVG-VIDEO.git";
const __dirname = dirname(fileURLToPath(import.meta.url));
const pkgRoot = resolve(__dirname, "..");
const args = process.argv.slice(2);

if (args[0] === "skill-path" || args[0] === "--skill-path") {
  console.log(join(pkgRoot, "skills", "hybrid-svg-video"));
  process.exit(0);
}

function commandExists(cmd) {
  const probe = spawnSync(cmd, ["--version"], {
    stdio: "ignore",
    shell: process.platform === "win32",
  });
  return probe.status === 0;
}

function runAndExit(cmd, cmdArgs) {
  const res = spawnSync(cmd, cmdArgs, {
    stdio: "inherit",
    shell: false,
  });
  if (res.error) {
    console.error(`[hybrid-svg-video] Failed to launch '${cmd}': ${res.error.message}`);
    process.exit(1);
  }
  process.exit(res.status ?? 0);
}

// 1. Local checkout with built .venv binary (fastest, clean stdio for MCP)
const venvBin =
  process.platform === "win32"
    ? join(pkgRoot, ".venv", "Scripts", "hybrid-video.exe")
    : join(pkgRoot, ".venv", "bin", "hybrid-video");
if (existsSync(venvBin)) {
  runAndExit(venvBin, args);
}

// 2. Local checkout with pyproject.toml + uv
if (existsSync(join(pkgRoot, "pyproject.toml")) && commandExists("uv")) {
  runAndExit("uv", ["--directory", pkgRoot, "run", "hybrid-video", ...args]);
}

// 3. Globally installed hybrid-video CLI
if (commandExists("hybrid-video")) {
  runAndExit("hybrid-video", args);
}

// 4. Zero-setup on-demand execution via uvx (includes mcp & studio extras)
if (commandExists("uvx")) {
  runAndExit("uvx", [
    "--from",
    REPO_GIT_URL,
    "--with",
    "mcp",
    "--with",
    "fastapi",
    "--with",
    "uvicorn",
    "hybrid-video",
    ...args,
  ]);
}

console.error(
  [
    "[hybrid-svg-video] Python runtime CLI 'hybrid-video' not found.",
    "Install 'uv' (https://docs.astral.sh/uv/) or install the Python package directly:",
    `  uv tool install "${REPO_GIT_URL}"`,
    `  # or: pip install "${REPO_GIT_URL}"`,
  ].join("\n")
);
process.exit(1);
