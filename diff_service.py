"""Shared diff-fetching logic used by both MCP server and webhook server."""

from pathlib import Path

from file_filter import should_include
from logger import log_debug
import github_client


def fetch_pr_diff(pr_number: int) -> str:
    """
    Fetch code diff from a GitHub Pull Request, skipping binary/asset files.
    Returns formatted markdown string with diff content, or an error message.
    """
    resp = github_client.github_get(f"pulls/{pr_number}/files", per_page=100)

    if resp.status_code == 401:
        return "Error: GitHub token invalid or expired."
    if resp.status_code == 404:
        return f"PR #{pr_number} not found in {github_client.REPO}"
    resp.raise_for_status()

    files = resp.json()
    included = []
    skipped = []

    for f in files:
        filename = f["filename"]
        if not should_include(filename):
            skipped.append(Path(filename).name)
            continue

        patch = f.get("patch")
        if not patch:
            skipped.append(Path(filename).name)
            continue

        included.append(f"## `{filename}` ({f['status']})\n```diff\n{patch}\n```")

    if not included:
        return f"PR #{pr_number}: no reviewable code files found. Skipped: {', '.join(skipped)}"

    result = f"# PR #{pr_number} — {github_client.REPO}\n\n"
    result += f"**Skipped (assets/binary):** {', '.join(skipped)}\n\n---\n\n"
    result += "\n\n".join(included)

    # Stats
    chars = len(result)
    tokens_approx = chars // 4
    diff_lines = sum(p.count("\n") for p in included)
    result += f"\n\n---\n**Stats:** {len(included)} files, {diff_lines} diff lines, ~{tokens_approx:,} tokens"

    log_debug("fetch_pr_diff", f"PR #{pr_number}: {len(included)} files, {len(skipped)} skipped")
    return result
