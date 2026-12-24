"""Evaluate the official Codex summary on the current public PR. No PR checkout."""
import json
import os
import re
import sys
import urllib.request

REPO = "jorinyang/EDone-Team-Space"
STATUS = "EDone Codex review"
BOT, APP = 199175422, 1144995


def api(path, data=None):
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/{path}",
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
                 "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def comments(number):
    for page in range(1, 31):
        rows = api(f"issues/{number}/comments?per_page=100&page={page}")
        yield from rows
        if len(rows) < 100:
            return
    raise RuntimeError("Review thread exceeds the verification limit")


def marker(body, name):
    matches = re.findall(r"^<!-- codex-" + name + r":v1 (.+) -->\r?$", body, re.M)
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous review data")
    return json.loads(matches[0])


def decision(rows, number, sha, confirmed_sha=""):
    bodies = [row["body"] for row in rows
              if (row.get("user") or {}).get("id") == BOT
              and row["user"].get("type") == "Bot"
              and (row.get("performed_via_github_app") or {}).get("id") == APP
              and (row.get("body") or "").startswith("<!-- codex-pull-request-review-summary -->")]
    if len(bodies) != 1:
        return "pending", "Waiting for one official Codex summary"
    try:
        state = marker(bodies[0], "review-state")
        detail = marker(bodies[0], "security-review")
        code, security = state["code_review"], state["security_review"]
        if (detail["repository"] != REPO or detail["pullRequestNumber"] != number
                or detail["headSha"] != sha or detail["status"] != "completed"
                or any(check["commit_sha"] != sha or check["status"] != "completed"
                       for check in (code, security))):
            return "pending", "Waiting for code and security reviews on this commit"
        # A maintainer may attest to a private security report, never override
        # an incomplete review, another commit or a reported finding.
        withheld = False
        for field in ("has_any_findings", "has_unresolved_findings"):
            if code[field] is not False or not (security[field] is False or security[field] is None):
                return "failure", "Codex findings require a fix and a clean review"
            withheld |= security[field] is None
        if withheld and confirmed_sha != sha:
            return "pending", "Security details private: verify the report, then run Verify Codex review with this SHA"
        return "success", "Latest commit reviewed by Codex (code and security)"
    except (KeyError, ValueError, TypeError):
        return "failure", "Unrecognized Codex summary; inspect the review"


def evaluate(number):
    if os.environ["GITHUB_REPOSITORY"] != REPO or not 0 < number < 2**31:
        raise ValueError("Unexpected repository or PR")
    path = f"pulls/{number}"
    pr = api(path)

    def eligible(item):
        return (item["state"] == "open" and item["base"]["ref"] == "main"
                and item["base"]["repo"]["full_name"] == REPO)

    if not eligible(pr):
        return
    head = pr["head"]["sha"]
    if not re.fullmatch("[0-9a-f]{40}", head):
        raise ValueError("Unexpected head")

    def publish(state, description):
        api(f"statuses/{head}", dict(context=STATUS, state=state, description=description,
                                     target_url=f"https://github.com/{REPO}/pull/{number}"))
        print(f"PR {number} {head} {state} {description}")

    publish("pending", "Rechecking the latest Codex reviews")
    confirmed = ""
    if (os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and os.environ.get("CONFIRMED_SHA") == head):
        actor = os.environ["GITHUB_ACTOR"]
        if api(f"collaborators/{actor}/permission")["permission"] in ("admin", "maintain", "write"):
            confirmed = head
    result = decision(comments(number), number, head, confirmed)
    latest = api(path)
    if eligible(latest) and latest["head"]["sha"] == head:
        publish(*result)


if __name__ == "__main__":
    evaluate(int(sys.argv[1]))
