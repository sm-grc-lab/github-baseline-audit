"""Audit engine: compares live GitHub settings against a declarative baseline.

The baseline (a TOML file) says WHAT to check; this module only knows HOW to
fetch a value and compare it. Adding a new check means editing the baseline,
not this code.
"""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

# Special field name: compare the HTTP status code instead of a JSON field.
# Some GitHub endpoints answer "enabled" with 204 and "disabled" with 404.
STATUS_FIELD = "$status"

PASS, FAIL, ERROR, NOT_APPLICABLE = "pass", "fail", "error", "not_applicable"


class Client(Protocol):
    """Anything with these two methods can be audited (lets tests use a fake)."""

    def get(self, path: str) -> tuple[int, Any]: ...
    def get_paginated(self, path: str) -> list[Any]: ...


@dataclass
class Check:
    id: str
    title: str
    scope: str  # "org" or "repo"
    endpoint: str  # e.g. "orgs/{org}/actions/permissions"
    field: str  # dot path into the JSON, or "$status"
    expected: Any
    operator: str = "equals"
    controls: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Result:
    check_id: str
    title: str
    target: str
    status: str
    expected: Any
    actual: Any
    reason: str
    controls: dict[str, list[str]]


def load_baseline(path: Path) -> tuple[dict[str, Any], list[Check]]:
    """Read the TOML baseline. Returns (meta section, list of checks)."""
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    checks = [Check(**c) for c in data.get("checks", [])]
    ids = [c.id for c in checks]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate check IDs in baseline")
    for c in checks:
        if c.scope not in ("org", "repo"):
            raise ValueError(f"{c.id}: scope must be 'org' or 'repo'")
        if c.operator not in ("equals", "in"):
            raise ValueError(f"{c.id}: unsupported operator '{c.operator}'")
    return data.get("meta", {}), checks


_MISSING = object()


def resolve_field(body: Any, dotted: str) -> Any:
    """Walk a dot path like 'security_and_analysis.secret_scanning.status'."""
    current = body
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return _MISSING
        current = current[part]
    return current


def compare(actual: Any, expected: Any, operator: str) -> bool:
    if operator == "equals":
        return actual == expected
    if operator == "in":
        return actual in expected
    raise ValueError(f"Unsupported operator: {operator}")


def evaluate(check: Check, client: Client, org: str, repo: str | None = None) -> Result:
    """Run one check against one target and explain the outcome."""
    target = f"{org}/{repo}" if repo else org
    path = check.endpoint.format(org=org, repo=repo)

    def result(status: str, actual: Any, reason: str) -> Result:
        return Result(
            check.id, check.title, target, status, check.expected, actual, reason, check.controls
        )

    try:
        code, body = client.get(path)
    except Exception as exc:  # network failure, timeout, bad JSON
        return result(ERROR, None, f"API call failed: {type(exc).__name__}: {exc}")

    if check.field == STATUS_FIELD:
        actual = code
    elif code >= 400:
        return result(ERROR, code, f"GET {path} returned HTTP {code}; cannot evaluate")
    else:
        actual = resolve_field(body, check.field)
        if actual is _MISSING:
            return result(
                ERROR,
                None,
                f"Field '{check.field}' not in response; the token may lack permission to see it",
            )

    if compare(actual, check.expected, check.operator):
        return result(PASS, actual, f"{check.field} is {actual!r} as required")
    return result(
        FAIL, actual, f"{check.field} is {actual!r}; baseline requires {check.expected!r}"
    )


def list_target_repos(client: Client, org: str) -> list[str]:
    """Public, non-archived repos: the ones the free security features apply to."""
    repos = client.get_paginated(f"orgs/{org}/repos?type=public&per_page=100")
    return sorted(r["name"] for r in repos if not r.get("archived"))


def run_audit(checks: list[Check], client: Client, org: str) -> list[Result]:
    results: list[Result] = []
    repo_checks = [c for c in checks if c.scope == "repo"]
    for check in (c for c in checks if c.scope == "org"):
        results.append(evaluate(check, client, org))
    if repo_checks:
        repos = list_target_repos(client, org)
        if not repos:
            # Record N/A explicitly: an empty result set is not evidence of compliance.
            for check in repo_checks:
                results.append(
                    Result(
                        check.id,
                        check.title,
                        org,
                        NOT_APPLICABLE,
                        check.expected,
                        None,
                        "No public, non-archived repositories in scope",
                        check.controls,
                    )
                )
        for repo in repos:
            for check in repo_checks:
                results.append(evaluate(check, client, org, repo))
    return results


def results_as_dicts(results: list[Result]) -> list[dict[str, Any]]:
    return [asdict(r) for r in results]
