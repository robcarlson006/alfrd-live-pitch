#!/usr/bin/env python3
"""Stress orchestrator: pull origin/main -> run full suite + seeded synthetic stress -> repeat.

    python3 scripts/stress_loop.py                 # loop until a failure (or Ctrl-C)
    python3 scripts/stress_loop.py --once --cases 200

Works in a detached worktree at .stress/wt so your own checkout is never touched. Each pass
uses a fresh seed, so even an unchanged main gets new synthetic data. The stress tests are
copied from this checkout, so you can extend them before they land on main.
Results: .stress/runs.jsonl; full pytest output of a failing pass: .stress/fail-<sha>-<seed>.log
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".stress"
WT = STATE / "wt"
VENV = STATE / "venv"
PY = VENV / "bin" / "python"
STRESS_TEST = ROOT / "tests" / "test_stress_synthetic.py"
REQUIREMENTS = ROOT / "requirements.txt"


def sh(*cmd: str, cwd: Path = ROOT, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, check=True, text=True, **kw)


def ensure_venv() -> None:
    if PY.exists():
        return
    if shutil.which("uv"):
        sh("uv", "venv", "-q", str(VENV))
        sh("uv", "pip", "install", "-q", "--python", str(PY), "-r", str(REQUIREMENTS))
    else:
        sh(sys.executable, "-m", "venv", str(VENV))
        sh(str(PY), "-m", "pip", "install", "-q", "-r", str(REQUIREMENTS))


def pull(branch: str) -> str:
    sh("git", "fetch", "-q", "origin", branch)
    if not WT.exists():
        sh("git", "worktree", "add", "-q", "--detach", str(WT), f"origin/{branch}")
    sh("git", "checkout", "-q", "--force", "--detach", f"origin/{branch}", cwd=WT)
    sh("git", "clean", "-qfdx", cwd=WT)  # drop last pass's copied test + caches
    shutil.copy2(STRESS_TEST, WT / "tests" / STRESS_TEST.name)
    return sh("git", "rev-parse", "--short", "HEAD", cwd=WT, capture_output=True).stdout.strip()


def log_print(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {msg}", flush=True)


def notify(topic: str | None, title: str, body: str, ok: bool) -> None:
    if not topic:
        return
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode(), method="POST",
                                 headers={"Title": title, "Priority": "default" if ok else "urgent",
                                          "Tags": "white_check_mark" if ok else "rotating_light"})
    try:
        urllib.request.urlopen(req, timeout=10).close()
    except OSError as e:  # a notification hiccup must never stop the loop
        log_print(f"ntfy failed: {e}")


def run_pass(sha: str, seed: int, cases: int, topic: str | None = None) -> bool:
    env = {**os.environ, "STRESS_SEED": str(seed), "STRESS_CASES": str(cases)}
    for k in ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "N8N_WEBHOOK_URL"):
        env.pop(k, None)  # never hit real integrations from a stress loop
    start = time.monotonic()
    log_print(f"START {sha} seed={seed} cases={cases}")
    # Stream pytest's per-file progress live and keep a copy for the failure log.
    proc = subprocess.Popen([str(PY), "-m", "pytest", "-p", "no:cacheprovider", "--no-header", "-p", "no:warnings", "tests"],
                            cwd=WT, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = []
    for line in proc.stdout:
        print("  " + line, end="", flush=True)
        lines.append(line)
    ok = proc.wait() == 0
    output = "".join(lines)
    summary = (output.strip().splitlines() or ["(no output)"])[-1].strip("= ")
    record = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": sha, "seed": seed,
              "cases": cases, "ok": ok, "seconds": round(time.monotonic() - start, 1), "summary": summary}
    with (STATE / "runs.jsonl").open("a") as f:
        f.write(json.dumps(record) + "\n")
    print(f"[{record['at']}] {sha} seed={seed} {'PASS' if ok else 'FAIL'} {summary} ({record['seconds']}s)", flush=True)
    failed = [l.strip() for l in lines if l.startswith(("FAILED", "ERROR"))]
    body = (f"commit {sha}  seed {seed}  cases {cases}\n{summary}\n{record['seconds']}s"
            + ("\n\n" + "\n".join(failed[:15]) if failed else "")
            + (f"\n\nrepro: STRESS_SEED={seed} STRESS_CASES={cases} pytest tests/test_stress_synthetic.py" if not ok else ""))
    notify(topic, f"Stress {'PASS' if ok else 'FAIL'} {sha}", body, ok)
    if not ok:
        log = STATE / f"fail-{sha}-{seed}.log"
        log.write_text(output)
        print(f"  output: {log}\n  repro:  STRESS_SEED={seed} STRESS_CASES={cases} "
              f"python -m pytest tests/test_stress_synthetic.py", flush=True)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--branch", default="main")
    ap.add_argument("--cases", type=int, default=50, help="synthetic cases per test (default 50)")
    ap.add_argument("--interval", type=int, default=60, help="seconds to wait between passes (default 60)")
    ap.add_argument("--ntfy", default=os.environ.get("NTFY_TOPIC"),
                    help="ntfy.sh topic to push each pass result to (or set NTFY_TOPIC)")
    ap.add_argument("--once", action="store_true", help="run a single pass and exit")
    args = ap.parse_args()

    STATE.mkdir(exist_ok=True)
    ensure_venv()
    while True:
        log_print(f"pulling origin/{args.branch} ...")
        sha = pull(args.branch)
        if not run_pass(sha, random.randrange(1_000_000), args.cases, args.ntfy):
            return 1  # stop so the failing commit + seed stay put for inspection
        if args.once:
            return 0
        log_print(f"waiting {args.interval}s before next pass (Ctrl-C to stop)")
        time.sleep(args.interval)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
