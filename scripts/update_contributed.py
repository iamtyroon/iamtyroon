"""Regenerate the merged pull requests table in README.md from the GitHub API.

Finds merged pull requests by USERNAME in other people's public repositories,
ranks the repositories by merged count, and rewrites the region between the
CONTRIBUTED markers in README.md.

Runs on GitHub Actions (weekly) and can also be run locally:
    python scripts/update_contributed.py

Exit codes:
    0  README updated, or already up to date
    1  GitHub API failure or malformed README
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

USERNAME = os.environ.get("GH_USERNAME", "iamtyroon")
MAX_ROWS = 10

MARKER_START = "<!-- CONTRIBUTED:START -->"
MARKER_END = "<!-- CONTRIBUTED:END -->"

API = "https://api.github.com"


def request(path, params=None):
    """GET a GitHub API path and return decoded JSON."""
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "update-contributed-script",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        raise SystemExit(f"GitHub API {exc.code} on {path}: {body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Network failure on {path}: {exc.reason}") from exc


def merged_prs():
    """Return {full_name: [pull request, ...]}, newest merge first."""
    # is:public matters: the token can also see private repositories, and
    # their names and PR titles must not end up in a public README.
    # shortcut: reads the newest-updated 100 PRs; page through when there are more.
    payload = request(
        "/search/issues",
        {
            "q": f"author:{USERNAME} type:pr is:merged is:public -user:{USERNAME}",
            "per_page": 100,
            "sort": "updated",
        },
    )
    items = sorted(
        payload.get("items", []), key=lambda i: i["closed_at"], reverse=True
    )
    repos = {}
    for item in items:
        repo = "/".join(item["repository_url"].rsplit("/", 2)[-2:])
        repos.setdefault(repo, []).append(item)
    return repos


def rank(repos):
    """Return (repo, prs) pairs, most merged pull requests first."""
    return sorted(repos.items(), key=lambda kv: (-len(kv[1]), kv[0].lower()))


def escape(text):
    """Escape characters that would break a markdown link in a table cell."""
    return re.sub(r"([\\`*_\[\]<>|])", r"\\\1", text)


def render_table(repos):
    """Build the markdown table, most merged pull requests first."""
    ranked = rank(repos)
    total = sum(len(prs) for prs in repos.values())
    lines = [
        f"**{total} merged pull requests** in other people's repos.",
        "",
        "| Repo | Merged | Latest |",
        "|---|---:|---|",
    ]
    for repo, prs in ranked[:MAX_ROWS]:
        merged_url = (
            f"https://github.com/{repo}/pulls?q=is%3Apr+is%3Amerged+author%3A{USERNAME}"
        )
        latest = prs[0]
        lines.append(
            f"| [{repo}](https://github.com/{repo}) "
            f"| [{len(prs)}]({merged_url}) "
            f"| [{escape(latest['title'])}]({latest['html_url']}) |"
        )

    if len(ranked) > MAX_ROWS:
        lines.append(f"| _+{len(ranked) - MAX_ROWS} more_ | | |")

    return "\n".join(lines)


def splice_readme(table, total):
    """Replace the region between the markers in README.md with table."""
    readme_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"
    )

    try:
        with open(readme_path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise SystemExit(f"Cannot read README.md: {exc}") from exc

    pattern = re.compile(
        re.escape(MARKER_START) + r".*?" + re.escape(MARKER_END),
        re.DOTALL,
    )
    if not pattern.search(text):
        raise SystemExit(
            f"Markers missing from README.md. Expected {MARKER_START} and {MARKER_END}."
        )

    # A function, so backslashes in PR titles are not read as regex escapes.
    updated = pattern.sub(lambda _: f"{MARKER_START}\n{table}\n{MARKER_END}", text)

    if updated == text:
        print("README already up to date.")
        return False

    with open(readme_path, "w", encoding="utf-8") as fh:
        fh.write(updated)
    print(f"README updated with {min(MAX_ROWS, total)} of {total} repos.")
    return True


def main():
    repos = merged_prs()
    if not repos:
        # Never overwrite a populated table with an empty result on a
        # transient API problem.
        raise SystemExit("No merged pull requests returned; leaving README untouched.")

    for repo, prs in rank(repos):
        print(f"  {len(prs):3d}  {repo}")

    splice_readme(render_table(repos), len(repos))


if __name__ == "__main__":
    main()
