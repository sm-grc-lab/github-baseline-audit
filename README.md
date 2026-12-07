# github-baseline-audit

Checks a GitHub organisation's security settings against an approved, version-controlled
baseline and writes **hash-sealed JSON evidence** of the result.

Each check maps to ISO/IEC 27001:2022, NIST SP 800-53 Rev. 5 and CIS Controls v8
requirement IDs, and returns `pass`, `fail`, `error` or `not_applicable` with a reason.

## Usage

```bash
uv sync
GH_TOKEN=$(gh auth token) uv run github-baseline-audit --org <your-org>
```

| Option | Default | Meaning |
|---|---|---|
| `--org` | (required) | Organisation to audit |
| `--baseline` | `baseline/org-baseline.toml` | The approved configuration |
| `--out` | `evidence/` | Where evidence files are written |

**Exit codes:** `0` all pass or N/A · `1` any fail or error · `2` tool could not run.

## Evidence

Each run writes `evidence/<org>-<UTC timestamp>.json` and a `.sha256` sidecar. Verify integrity:

```bash
cd evidence && shasum -a 256 -c <file>.json.sha256
```

The JSON records who ran it, when, the tool version, the SHA-256 of the baseline used,
the CI run URL (if run in Actions), and expected vs actual for every check.

## Adding a check

Add a `[[checks]]` block to `baseline/org-baseline.toml`: no code changes needed.
Use a new, never-reused ID. Change the baseline only via pull request.

## Development

```bash
pre-commit install          # local gates on every commit
uv run pytest               # unit tests (no network; uses a fake GitHub client)
```

CI runs `lint`, `test`, `sast` (Bandit), `sca` (pip-audit) and `workflow-security`
(zizmor) on every pull request; all five are required by the `main` branch ruleset
in `rulesets/main-protection.json`.
