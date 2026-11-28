#!/usr/bin/env python3
"""Automated phase verification gate for MandiFlow OS."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def run_step(name: str, cmd: list[str], cwd: Path) -> None:
    print(f"\n=== [{name}] {' '.join(cmd)} (cwd={cwd}) ===")
    res = subprocess.run(cmd, cwd=str(cwd))
    if res.returncode != 0:
        print(f"FAILED: {name} exited with code {res.returncode}", file=sys.stderr)
        sys.exit(res.returncode)


def check_staged_safety() -> None:
    res = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    forbidden = (".db", ".db-wal", ".db-shm", ".env", ".gguf", ".onnx", ".pt")
    for path in res.stdout.splitlines():
        if path.endswith(forbidden) and not path.endswith(".env.example"):
            print(f"FORBIDDEN STAGED ARTIFACT: {path}", file=sys.stderr)
            sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", required=True)
    parser.add_argument("--skip-frontend-tests", action="store_true")
    parser.add_argument("--e2e", action="store_true")
    args = parser.parse_args()

    print(f"Running verification gate for {args.phase}...")

    pytest_bin = str(BACKEND / ".venv" / "bin" / "pytest")
    run_step("Backend Pytest (Run 1)", [pytest_bin, "-v"], BACKEND)
    run_step("Backend Pytest (Run 2 - Isolation)", [pytest_bin, "-q"], BACKEND)

    run_step("Frontend Typecheck & Build", ["npm", "run", "build"], FRONTEND)
    run_step("Frontend Lint", ["npm", "run", "lint"], FRONTEND)

    if not args.skip_frontend_tests:
        run_step("Frontend Unit/Component Tests", ["npm", "test", "--", "--run"], FRONTEND)

    if args.e2e:
        run_step("Playwright Browser E2E", ["npx", "playwright", "test"], FRONTEND)

    run_step("Git Whitespace Check", ["git", "diff", "--check"], ROOT)
    check_staged_safety()
    print(f"\nALL CHECKS PASSED FOR {args.phase}.")


if __name__ == "__main__":
    main()
