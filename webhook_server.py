#!/usr/bin/env python3
"""
FastAPI webhook server — listens for GitHub PR events and posts AI reviews.

Run:
    uvicorn webhook_server:app --host 0.0.0.0 --port 8000
"""

import hashlib
import hmac

from fastapi import FastAPI, Request, HTTPException
import anthropic

import github_client
from diff_service import fetch_pr_diff
from review_prompt import SYSTEM_PROMPT, build_review_prompt
from webhook_config import (
    GITHUB_WEBHOOK_SECRET,
    ANTHROPIC_API_KEY,
    CLAUDE_MODEL,
    CLAUDE_MAX_TOKENS,
)
from logger import log_error, log_debug

# ── Init ─────────────────────────────────────────────────

app = FastAPI(title="PR Auto-Review Webhook")

github_client.init_secrets()

claude = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


# ── Webhook signature verification ───────────────────────

def verify_signature(payload_body: bytes, signature_header: str | None) -> None:
    """Verify the GitHub webhook HMAC-SHA256 signature."""
    if not signature_header:
        raise HTTPException(status_code=403, detail="Missing X-Hub-Signature-256 header")

    expected = "sha256=" + hmac.new(
        GITHUB_WEBHOOK_SECRET.encode("utf-8"),
        payload_body,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected, signature_header):
        raise HTTPException(status_code=403, detail="Invalid webhook signature")


# ── Endpoints ────────────────────────────────────────────

@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "ok", "repo": github_client.REPO}


@app.post("/webhook")
async def handle_webhook(request: Request):
    """Handle GitHub webhook events for pull requests."""
    # 1. Verify signature
    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    verify_signature(body, signature)

    # 2. Parse event
    event_type = request.headers.get("X-GitHub-Event")
    if event_type == "ping":
        return {"status": "pong"}

    if event_type != "pull_request":
        return {"status": "ignored", "event": event_type}

    payload = await request.json()
    action = payload.get("action")

    if action not in ("opened", "synchronize"):
        return {"status": "ignored", "action": action}

    # 3. Extract PR info
    pr = payload["pull_request"]
    pr_number = pr["number"]
    pr_title = pr["title"]
    pr_author = pr["user"]["login"]

    log_debug("webhook", f"Processing PR #{pr_number}: {pr_title} by {pr_author}")

    # 4. Fetch diff
    diff_text = fetch_pr_diff(pr_number)

    if diff_text.startswith("Error:"):
        log_debug("webhook", f"Diff fetch failed: {diff_text}")
        return {"status": "error", "detail": diff_text}

    if "no reviewable code files found" in diff_text:
        log_debug("webhook", f"PR #{pr_number}: no reviewable files, skipping")
        return {"status": "skipped", "reason": "no reviewable files"}

    # 5. Send to Claude for review
    try:
        review_text = get_claude_review(diff_text, pr_number)
    except Exception as e:
        log_error("webhook_claude", e)
        return {"status": "error", "detail": f"Claude API error: {e}"}

    # 6. Post review comment to GitHub
    try:
        post_review_comment(pr_number, review_text)
    except Exception as e:
        log_error("webhook_post", e)
        return {"status": "error", "detail": f"GitHub post error: {e}"}

    log_debug("webhook", f"Review posted for PR #{pr_number}")
    return {"status": "reviewed", "pr": pr_number}


# ── Claude API ───────────────────────────────────────────

def get_claude_review(diff_text: str, pr_number: int) -> str:
    """Send PR diff to Claude and return the review text."""
    message = claude.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=CLAUDE_MAX_TOKENS,
        system=SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": build_review_prompt(diff_text, pr_number)}
        ],
    )
    return message.content[0].text


# ── GitHub posting ───────────────────────────────────────

def post_review_comment(pr_number: int, review_body: str) -> None:
    """Post a review comment on the PR via Issues API."""
    header = "## Auto-Review by Claude\n\n"
    footer = "\n\n---\n*Automated review powered by Claude AI*"
    full_body = header + review_body + footer

    resp = github_client.github_post(
        f"issues/{pr_number}/comments",
        {"body": full_body},
    )

    if resp.status_code == 201:
        log_debug("post_review", f"Comment posted on PR #{pr_number}")
    else:
        raise RuntimeError(f"GitHub API error {resp.status_code}: {resp.text}")
