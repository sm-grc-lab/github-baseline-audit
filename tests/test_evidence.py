"""Tests for the evidence writer: structure, summary and hash integrity."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from github_baseline_audit.engine import FAIL, PASS, Result
from github_baseline_audit.evidence import build_evidence, sha256_file, write_evidence

BASELINE = Path(__file__).parent.parent / "baseline" / "org-baseline.toml"


def _result(status: str) -> Result:
    return Result("T-01", "test", "acme", status, "read", "read", "reason", {"cis_v8": ["5.4"]})


def _evidence(results: list[Result]) -> dict:
    now = datetime.now(UTC)
    return build_evidence(
        results=results,
        org="acme",
        baseline_path=BASELINE,
        baseline_meta={"name": "b", "version": "1.0.0"},
        tool_version="0.1.0",
        executed_by="tester",
        started_at=now,
        finished_at=now,
    )


def test_overall_fails_if_any_check_fails():
    assert _evidence([_result(PASS), _result(FAIL)])["summary"]["overall"] == "FAIL"
    assert _evidence([_result(PASS)])["summary"]["overall"] == "PASS"


def test_evidence_records_baseline_hash():
    ev = _evidence([_result(PASS)])
    assert ev["baseline"]["sha256"] == sha256_file(BASELINE)


def test_written_hash_matches_file_and_detects_tampering(tmp_path):
    json_path, sha_path = write_evidence(_evidence([_result(PASS)]), tmp_path)
    recorded = sha_path.read_text().split()[0]
    assert recorded == sha256_file(json_path)

    # Tamper: flip a result and confirm the hash no longer matches.
    data = json.loads(json_path.read_text())
    data["results"][0]["status"] = "pass-edited"
    json_path.write_text(json.dumps(data))
    assert recorded != sha256_file(json_path)
