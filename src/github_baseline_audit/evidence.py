"""Evidence writer: turns results into a self-describing, hash-sealed JSON file.

Each run writes two files:
  <org>-<UTC timestamp>.json         the evidence itself
  <org>-<UTC timestamp>.json.sha256  its SHA-256, in `shasum -a 256 -c` format

The hash proves the file hasn't changed since it was written. On its own it
does NOT prove who wrote it or stop someone rewriting both files; that needs
signing or a write-once store (a later stage of the lab).
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .engine import ERROR, FAIL, NOT_APPLICABLE, PASS, Result, results_as_dicts

SCHEMA_VERSION = "1.0"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ci_context() -> dict[str, str] | None:
    """If running in GitHub Actions, record which run produced the evidence."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return None
    server = os.environ.get("GITHUB_SERVER_URL", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    return {
        "run_url": f"{server}/{repo}/actions/runs/{run_id}",
        "workflow": os.environ.get("GITHUB_WORKFLOW", ""),
        "commit_sha": os.environ.get("GITHUB_SHA", ""),
        "actor": os.environ.get("GITHUB_ACTOR", ""),
    }


def summarise(results: list[Result]) -> dict[str, Any]:
    counts = Counter(r.status for r in results)
    overall = "PASS" if counts[FAIL] == 0 and counts[ERROR] == 0 else "FAIL"
    return {
        "total": len(results),
        PASS: counts[PASS],
        FAIL: counts[FAIL],
        ERROR: counts[ERROR],
        NOT_APPLICABLE: counts[NOT_APPLICABLE],
        "overall": overall,
    }


def build_evidence(
    *,
    results: list[Result],
    org: str,
    baseline_path: Path,
    baseline_meta: dict[str, Any],
    tool_version: str,
    executed_by: str,
    started_at: datetime,
    finished_at: datetime,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "run": {
            "tool": "github-baseline-audit",
            "tool_version": tool_version,
            "started_at": started_at.isoformat(timespec="seconds"),
            "finished_at": finished_at.isoformat(timespec="seconds"),
            "executed_by": executed_by,
            "host": platform.node(),
            "ci": ci_context(),
        },
        "target": {"platform": "github.com", "org": org},
        "baseline": {
            "path": str(baseline_path),
            "name": baseline_meta.get("name"),
            "version": baseline_meta.get("version"),
            "sha256": sha256_file(baseline_path),
        },
        "summary": summarise(results),
        "results": results_as_dicts(results),
    }


def write_evidence(evidence: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    """Write the JSON and its .sha256 sidecar. Returns both paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    json_path = out_dir / f"{evidence['target']['org']}-{stamp}.json"
    json_path.write_text(json.dumps(evidence, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    digest = sha256_file(json_path)
    sha_path = json_path.with_name(json_path.name + ".sha256")
    sha_path.write_text(f"{digest}  {json_path.name}\n", encoding="utf-8")
    return json_path, sha_path
