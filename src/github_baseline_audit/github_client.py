"""Minimal, read-only client for the GitHub REST API.

Kept deliberately small: the audit engine only ever needs GET requests, so
this client cannot change anything in GitHub even if the token could.
"""

from __future__ import annotations

import os
from typing import Any

import requests

API_ROOT = "https://api.github.com"
# Pin the REST API version so GitHub can't change response shapes under us.
API_VERSION = "2022-11-28"
TIMEOUT_SECONDS = 30


class GitHubClient:
    """Read-only GitHub REST client.

    The token is read from the GH_TOKEN or GITHUB_TOKEN environment variable,
    never from a file or a command-line argument (which would show up in shell
    history and process listings).
    """

    def __init__(self, token: str | None = None) -> None:
        token = token or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            raise RuntimeError(
                "No token found. Set GH_TOKEN, e.g.  GH_TOKEN=$(gh auth token) <command>"
            )
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "User-Agent": "github-baseline-audit",
            }
        )

    def get(self, path: str) -> tuple[int, Any]:
        """GET a single API path. Returns (HTTP status code, parsed JSON or None)."""
        resp = self._session.get(f"{API_ROOT}/{path.lstrip('/')}", timeout=TIMEOUT_SECONDS)
        body = resp.json() if resp.content else None
        return resp.status_code, body

    def get_paginated(self, path: str) -> list[Any]:
        """GET a list endpoint and follow GitHub's 'Link: rel=next' pagination."""
        url: str | None = f"{API_ROOT}/{path.lstrip('/')}"
        items: list[Any] = []
        while url:
            resp = self._session.get(url, timeout=TIMEOUT_SECONDS)
            resp.raise_for_status()
            items.extend(resp.json())
            url = resp.links.get("next", {}).get("url")
        return items
