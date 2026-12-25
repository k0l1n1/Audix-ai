#!/usr/bin/env python3
"""Commit and push every repository change automatically.

Usage (from the repository root):
    python scripts/auto_push.py [interval_seconds]

The watcher stages all non-ignored changes, commits them with a timestamp and
pushes to the currently checked-out branch on origin (using a working branch
when `main` is protected by pull-request rules). Ignored files such as .env,
local data and caches are never added.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def log(message: str) -> None:
    print(f"[auto-push {datetime.now():%H:%M:%S}] {message}", flush=True)


def current_branch() -> str | None:
    override = os.environ.get("AUTO_PUSH_BRANCH", "").strip()
    if override:
        return override
    res = git("rev-parse", "--abbrev-ref", "HEAD")
    if res.returncode != 0:
        return None
    name = res.stdout.strip()
    return None if not name or name == "HEAD" else name


def _commits_ahead(branch: str) -> int:
    remote_ref = f"origin/{branch}"
    if git("rev-parse", "--verify", "--quiet", remote_ref).returncode != 0:
        # New local branch not yet on origin: push if it has commits relative to origin/main or local HEAD.
        res = git("rev-list", "--count", "origin/main..HEAD")
        if res.returncode == 0:
            try:
                return int(res.stdout.strip() or "0")
            except ValueError:
                pass
        return 1
    res = git("rev-list", "--count", f"{remote_ref}..HEAD")
    if res.returncode == 0:
        try:
            return int(res.stdout.strip() or "0")
        except ValueError:
            pass
    summary = git("status", "--porcelain=v1", "-b").stdout
    first_line = summary.splitlines()[0] if summary else ""
    return 1 if "[ahead" in first_line else 0


def sync_once() -> None:
    if (ROOT / ".git" / "index.lock").exists():
        return
    branch = current_branch()
    if not branch:
        return
    status = git("status", "--porcelain")
    if status.returncode != 0:
        log(status.stderr.strip() or "git status failed")
        return
    if status.stdout.strip():
        git("add", "-A")
        if git("diff", "--cached", "--quiet").returncode != 0:
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            commit = git("commit", "-m", f"chore(auto): save changes {stamp}")
            if commit.returncode != 0:
                log((commit.stderr or commit.stdout).strip())
                return
            log(commit.stdout.splitlines()[0] if commit.stdout else "committed")
    # Push whenever the active branch has unpushed commits (also retries failed pushes).
    if _commits_ahead(branch) > 0:
        push = git("push", "-u", "origin", f"HEAD:{branch}")
        if push.returncode == 0:
            log(f"pushed to origin/{branch}")
        else:
            err = (push.stderr or push.stdout).strip()
            if branch == "main" and any(k in err.lower() for k in ("protected", "gh006", "gh013", "pull request")):
                log("push skipped: origin/main requires a PR; switch to a working branch (e.g. git checkout -b dev)")
            else:
                log(f"push failed: {err}")


def main() -> int:
    interval = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    log(f"watching {ROOT} every {interval:g}s")
    while True:
        try:
            sync_once()
        except Exception as exc:  # keep watching after unexpected errors
            log(f"error: {exc}")
        time.sleep(max(1.0, interval))


if __name__ == "__main__":
    raise SystemExit(main())
