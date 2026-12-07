"""Unit tests for the audit engine, using a fake GitHub client (no network)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from github_baseline_audit.engine import (
    ERROR,
    FAIL,
    NOT_APPLICABLE,
    PASS,
    Check,
    evaluate,
    load_baseline,
    resolve_field,
    run_audit,
)

BASELINE = Path(__file__).parent.parent / "baseline" / "org-baseline.toml"


class FakeClient:
    """Returns canned responses keyed by API path, like a recorded GitHub."""

    def __init__(self, responses: dict[str, tuple[int, Any]], repos: list[dict] | None = None):
        self.responses = responses
        self.repos = repos or []

    def get(self, path: str) -> tuple[int, Any]:
        return self.responses.get(path, (404, {"message": "Not Found"}))

    def get_paginated(self, path: str) -> list[Any]:
        return self.repos


def make_check(**overrides: Any) -> Check:
    base = {
        "id": "T-01",
        "title": "test",
        "scope": "org",
        "endpoint": "orgs/{org}/actions/permissions/workflow",
        "field": "default_workflow_permissions",
        "expected": "read",
    }
    base.update(overrides)
    return Check(**base)


def test_shipped_baseline_loads():
    meta, checks = load_baseline(BASELINE)
    assert meta["version"]
    assert len(checks) >= 10
    assert all(c.controls for c in checks), "every check must map to at least one control"


def test_pass_when_value_matches():
    client = FakeClient(
        {"orgs/acme/actions/permissions/workflow": (200, {"default_workflow_permissions": "read"})}
    )
    assert evaluate(make_check(), client, "acme").status == PASS


def test_fail_when_value_differs():
    client = FakeClient(
        {"orgs/acme/actions/permissions/workflow": (200, {"default_workflow_permissions": "write"})}
    )
    result = evaluate(make_check(), client, "acme")
    assert result.status == FAIL
    assert result.actual == "write"
    assert "requires 'read'" in result.reason


def test_error_when_field_missing():
    client = FakeClient({"orgs/acme/actions/permissions/workflow": (200, {})})
    assert evaluate(make_check(), client, "acme").status == ERROR


def test_error_on_http_error():
    client = FakeClient({"orgs/acme/actions/permissions/workflow": (403, {"message": "Forbidden"})})
    result = evaluate(make_check(), client, "acme")
    assert result.status == ERROR
    assert "403" in result.reason


def test_status_field_204_passes_and_404_fails():
    check = make_check(
        scope="repo",
        endpoint="repos/{org}/{repo}/vulnerability-alerts",
        field="$status",
        expected=204,
    )
    ok = FakeClient({"repos/acme/tool/vulnerability-alerts": (204, None)})
    off = FakeClient({})  # fake returns 404 for unknown paths
    assert evaluate(check, ok, "acme", "tool").status == PASS
    assert evaluate(check, off, "acme", "tool").status == FAIL


def test_nested_field_resolution():
    body = {"security_and_analysis": {"secret_scanning": {"status": "enabled"}}}
    assert resolve_field(body, "security_and_analysis.secret_scanning.status") == "enabled"


def test_archived_repos_skipped_and_empty_org_is_not_applicable():
    check = make_check(scope="repo", endpoint="repos/{org}/{repo}", field="name", expected="x")
    archived_only = FakeClient({}, repos=[{"name": "old", "archived": True}])
    results = run_audit([check], archived_only, "acme")
    assert [r.status for r in results] == [NOT_APPLICABLE]


def test_bad_operator_rejected(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text(
        '[[checks]]\nid="X"\ntitle="x"\nscope="org"\nendpoint="e"\nfield="f"\nexpected=1\noperator="regex"\n'
    )
    with pytest.raises(ValueError):
        load_baseline(bad)
