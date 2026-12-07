#!/usr/bin/env bash
# Pin GitHub Actions to the commit SHA of their latest release.
#
# Usage:  scripts/pin-actions.sh actions/checkout astral-sh/setup-uv
#
# For each action it looks up the latest release tag and that tag's commit SHA,
# then replaces "owner/repo@PIN_ME" in .github/workflows/*.yml with
# "owner/repo@<40-char SHA> # <tag>". The comment keeps it human-readable and
# lets Dependabot update both the SHA and the tag later.
set -euo pipefail

if [[ $# -eq 0 ]]; then
  echo "Usage: $0 owner/repo [owner/repo ...]" >&2
  exit 2
fi

for action in "$@"; do
  tag=$(gh release view --repo "$action" --json tagName --jq .tagName)
  sha=$(gh api "repos/$action/commits/$tag" --jq .sha)
  if [[ ! "$sha" =~ ^[0-9a-f]{40}$ ]]; then
    echo "Could not resolve a SHA for $action@$tag" >&2
    exit 1
  fi
  echo "$action  $tag  ->  $sha"
  # perl -pi works the same on macOS and Linux (unlike sed -i)
  perl -pi -e "s|\Q$action\E\@PIN_ME|$action\@$sha # $tag|g" .github/workflows/*.yml
done

if grep -n "@PIN_ME" .github/workflows/*.yml; then
  echo "Some actions are still unpinned (listed above)." >&2
  exit 1
fi
echo "All actions pinned."
