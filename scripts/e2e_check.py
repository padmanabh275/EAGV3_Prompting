"""Chain offline checks: pytest, prefab production build, headless replay agent.

Usage (from ``EAGV3_Prompting``):

    python -m scripts.e2e_check

Requires ``pip install -r requirements.txt``, ``npm install`` inside ``prefab/``,
and ``npm`` on ``PATH``. Exits non-zero on the first failing step.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFAB = ROOT / "prefab"
TRANSCRIPT = ROOT / "examples" / "moisture_sensor_transcript.jsonl"


def _npm_executable() -> str | None:
    """Resolve npm for ``subprocess`` (Windows uses ``npm.cmd``)."""
    return shutil.which("npm.cmd") or shutil.which("npm")


def _run_step(label: str, cmd: list[str], *, cwd: Path) -> int:
    print(f"\n[e2e] {label}\n      {' '.join(cmd)}\n", flush=True)
    return subprocess.call(cmd, cwd=cwd)


def main() -> int:
    npm_exe = _npm_executable()
    if npm_exe is None:
        print("[e2e] ERROR: npm not on PATH. Install Node.js and retry.", flush=True)
        return 1
    if not (PREFAB / "node_modules").is_dir():
        print(
            "[e2e] ERROR: prefab/node_modules missing. Run:\n"
            "      cd prefab && npm install",
            flush=True,
        )
        return 1
    if not TRANSCRIPT.is_file():
        print(f"[e2e] ERROR: replay transcript missing: {TRANSCRIPT}", flush=True)
        return 1

    steps: list[tuple[str, list[str], Path]] = [
        ("pytest", [sys.executable, "-m", "pytest", "tests/", "-q"], ROOT),
        ("prefab npm run build", [npm_exe, "run", "build"], PREFAB),
        (
            "run.py headless replay",
            [
                sys.executable,
                str(ROOT / "run.py"),
                "--no-ui",
                "--no-open",
                "--replay",
                str(TRANSCRIPT),
            ],
            ROOT,
        ),
    ]

    for label, cmd, cwd in steps:
        rc = _run_step(label, cmd, cwd=cwd)
        if rc != 0:
            print(f"\n[e2e] FAILED: {label} (exit {rc})", flush=True)
            return rc

    print("\n[e2e] All checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
