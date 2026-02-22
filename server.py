#!/usr/bin/env python3
"""MCP server — exposes PR-review tools to Claude."""

import sys

# Force UTF-8 on Windows (MCP stdio protocol requires it)
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from mcp.server.fastmcp import FastMCP

from diff_service import fetch_pr_diff
from logger import log_error, log_debug
import github_client

mcp = FastMCP("pr-review")


@mcp.tool()
def get_pr_diff(pr_number: int) -> str:
    """Fetch code diff from a GitHub Pull Request, skipping Unity binary/asset files."""
    try:
        return fetch_pr_diff(pr_number)
    except Exception as e:
        return log_error("get_pr_diff", e)


@mcp.tool()
def list_open_prs() -> str:
    """List open Pull Requests in the repository."""
    try:
        resp = github_client.github_get("pulls", state="open", per_page=20)

        if resp.status_code == 401:
            return "Error: GitHub token invalid or expired. Run: python server.py --reset"
        resp.raise_for_status()

        prs = resp.json()
        if not prs:
            return "No open PRs found."

        lines = [f"# Open PRs in {github_client.REPO}\n"]
        for pr in prs:
            lines.append(
                f"- **#{pr['number']}** {pr['title']} "
                f"— `{pr['user']['login']}` → `{pr['base']['ref']}`"
            )

        log_debug("list_open_prs", f"Found {len(prs)} open PRs")
        return "\n".join(lines)
    except Exception as e:
        return log_error("list_open_prs", e)


if __name__ == "__main__":
    if "--reset" in sys.argv:
        github_client.reset_secrets()
    else:
        github_client.init_secrets()
        mcp.run()
