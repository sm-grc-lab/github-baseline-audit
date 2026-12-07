"""Command-line entry point.

Usage:
    GH_TOKEN=$(gh auth token) uv run github-baseline-audit --org sm-grc-lab

Exit codes (so CI can act on the result):
    0  every check passed or was not applicable
    1  at least one check failed or errored
    2  the tool itself could not run (bad config, no token)
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .engine import ERROR, FAIL, NOT_APPLICABLE, PASS, load_baseline, run_audit
from .evidence import build_evidence, write_evidence
from .github_client import GitHubClient

SYMBOLS = {PASS: "PASS", FAIL: "FAIL", ERROR: "ERR ", NOT_APPLICABLE: "N/A "}


def tool_version() -> str:
    try:
        return version("github-baseline-audit")
    except PackageNotFoundError:
        return "0+unknown"


def who_am_i(client: GitHubClient) -> str:
    """Attribute the run to a person or CI actor."""
    code, body = client.get("user")
    if code == 200 and isinstance(body, dict) and body.get("login"):
        return body["login"]
    return os.environ.get("GITHUB_ACTOR", "unknown")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Audit GitHub org settings against a baseline.")
    p.add_argument("--org", required=True, help="GitHub organisation name")
    p.add_argument(
        "--baseline",
        type=Path,
        default=Path("baseline/org-baseline.toml"),
        help="Path to the TOML baseline (default: %(default)s)",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=Path("evidence"),
        help="Folder for evidence files (default: %(default)s)",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        meta, checks = load_baseline(args.baseline)
        client = GitHubClient()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 2

    started = datetime.now(UTC)
    executed_by = who_am_i(client)
    results = run_audit(checks, client, args.org)
    finished = datetime.now(UTC)

    evidence = build_evidence(
        results=results,
        org=args.org,
        baseline_path=args.baseline,
        baseline_meta=meta,
        tool_version=tool_version(),
        executed_by=executed_by,
        started_at=started,
        finished_at=finished,
    )
    json_path, sha_path = write_evidence(evidence, args.out)

    for r in results:
        print(f"[{SYMBOLS[r.status]}] {r.check_id:<11} {r.target:<40} {r.reason}")
    s = evidence["summary"]
    print(
        f"\n{s['overall']}: {s[PASS]} pass, {s[FAIL]} fail, "
        f"{s[ERROR]} error, {s[NOT_APPLICABLE]} n/a"
    )
    print(f"Evidence: {json_path}\nSHA-256:  {sha_path}")
    return 0 if s["overall"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
