"""Draw the stats, languages and contribution snake SVGs in assets/.

Public data only. Runs on GitHub Actions (weekly) and can also be run locally:
    GITHUB_TOKEN=... python scripts/update_stats.py
"""

import base64
import json
import os
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

USERNAME = os.environ.get("GH_USERNAME", "iamtyroon")
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

INK, PAPER, RED, CYAN, YELLOW = "#0B0A0E", "#FAF5EB", "#E60012", "#00D2FF", "#FFC800"
THEMES = {
    "light": {"bg": PAPER, "fg": INK, "track": "#E4DCCB",
              "cells": ["#EBE6DB", "#A9EAF8", "#4FD2F0", "#009CC4", "#00647F"]},
    "dark": {"bg": INK, "fg": PAPER, "track": "#2A272F",
             "cells": ["#1C1F26", "#0A4757", "#007C9C", "#00B4DC", "#8BEBFF"]},
}
LEVELS = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]

# agent-setup bundles other people's skills, so its bytes are not code written here.
SKIP_REPOS = {USERNAME, "agent-setup"}
SKIP_LANGUAGES = {"HTML", "CSS", "SCSS", "Shell", "PowerShell", "Batchfile", "Dockerfile", "Makefile"}
TOP_LANGUAGES = 5

QUERY = """query($login: String!, $prs: String!) {
  user(login: $login) {
    contributionsCollection { contributionCalendar {
      totalContributions weeks { contributionDays { contributionLevel weekday } } } }
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100) {
      nodes { name stargazerCount languages(first: 20) { edges { size node { name } } } } }
  }
  search(query: $prs, type: ISSUE) { issueCount }
}"""


def fetch():
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN is not set.")
    prs = f"author:{USERNAME} type:pr is:merged is:public -user:{USERNAME}"
    body = json.dumps({"query": QUERY, "variables": {"login": USERNAME, "prs": prs}})
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body.encode(),
        headers={"Authorization": f"Bearer {token}", "User-Agent": "update-stats-script"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        raise SystemExit(f"GitHub GraphQL: {payload['errors'][0]['message']}")
    return payload["data"]


def font_css():
    faces = []
    for name in ("display", "body"):
        data = base64.b64encode((ROOT / "scripts/fonts" / f"{name}.woff2").read_bytes()).decode()
        faces.append(f"@font-face{{font-family:{name};src:url(data:font/woff2;base64,{data})}}")
    return "".join(faces) + ".d{font-family:display;word-spacing:.12em}.b{font-family:body}"


def polygon(points, fill, dx=0, dy=0, extra=""):
    pts = " ".join(f"{x + dx:g},{y + dy:g}" for x, y in points)
    return f'<polygon points="{pts}" fill="{fill}" {extra}/>'


def halftone(x0, y0, cols, rows, color, cell=11):
    """Dots that shrink away from the bottom right corner."""
    out = []
    for j in range(rows):
        for i in range(cols):
            size = cell * (1 - (i / cols + j / rows)) * 0.95
            if size > 1:
                x = x0 - i * cell - (j % 2) * cell / 2
                out.append(f'<circle cx="{x:g}" cy="{y0 - j * cell / 2:g}" r="{size / 2:.1f}"/>')
    return f'<g fill="{color}">{"".join(out)}</g>'


def panel(w, h, theme, dots, label, body, rows=18):
    """Same jagged frame and slipped red and cyan plates as the banner."""
    edge = [(9, 15), (w * 0.46, 9), (w - 12, 14), (w - 9, h * 0.52), (w - 14, h - 11), (w * 0.4, h - 9), (13, h - 15), (11, h * 0.45)]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{label}">'
        f"<style>{font_css()}</style><clipPath id=\"p\">{polygon(edge, INK)}</clipPath>"
        + polygon(edge, CYAN, -5, -4) + polygon(edge, RED, 5, 5)
        + f'<g clip-path="url(#p)"><rect width="{w}" height="{h}" fill="{theme["bg"]}"/>{halftone(w - 8, h - 8, rows - 2, rows, dots)}</g>'
        + polygon(edge, "none", extra=f'stroke="{theme["fg"]}" stroke-width="5"') + body + "</svg>"
    )


def stats_svg(theme, stats, today):
    w, h, fg = 411, 300, theme["fg"]
    body = ""
    for i, (label, value) in enumerate(stats):
        x, y = 36 + i % 2 * 186, 88 + i // 2 * 100
        body += f'<text class="d" x="{x}" y="{y}" font-size="60" fill="{RED if i == 0 else fg}">{value}</text>'
        body += f'<text class="b" x="{x + 2}" y="{y + 28}" font-size="16" fill="{fg}">{label}</text>'
    body += f'<text class="b" x="38" y="268" font-size="13.5" fill="{fg}" opacity=".7">Updated {today}</text>'
    return panel(w, h, theme, YELLOW, ", ".join(f"{v} {k.lower()}" for k, v in stats), body)


def languages_svg(theme, languages):
    w, h, fg = 411, 300, theme["fg"]
    total = sum(languages.values()) or 1
    top = languages.most_common(TOP_LANGUAGES)
    rest = total - sum(v for _, v in top)
    rows = top + ([("Other", rest)] if rest else [])
    body = ""
    for i, (name, size) in enumerate(rows):
        y, full = 28 + i * 38.5, 335
        fill = max(8, full * size / total)
        bar = lambda length: [(42, y + 21), (42 + length, y + 21), (36 + length, y + 32), (36, y + 32)]
        body += f'<text class="b" x="38" y="{y + 14}" font-size="16" fill="{fg}">{name}</text>'
        body += f'<text class="d" x="374" y="{y + 14}" text-anchor="end" font-size="18" fill="{fg}">{size / total:.0%}</text>'
        body += polygon(bar(full), theme["track"]) + polygon(bar(fill), RED if i == 0 else CYAN)
    label = "Languages by bytes of code: " + ", ".join(f"{n} {v / total:.0%}" for n, v in rows)
    body += f'<text class="b" x="38" y="277" font-size="12.5" fill="{fg}" opacity=".7">By bytes of code in my public repos</text>'
    return panel(w, h, theme, YELLOW, label, body, rows=9)


def snake_route(cells):
    """Walk to the nearest day with contributions until none are left."""
    left = {pos for pos, level in cells.items() if level}
    here, route, eaten = (-3, 3), [(-3, 3)], {}
    while left:
        goal = min(left, key=lambda c: (abs(c[0] - here[0]) + abs(c[1] - here[1]), c))
        while here != goal:
            dx, dy = goal[0] - here[0], goal[1] - here[1]
            here = (here[0] + (dx > 0) - (dx < 0), here[1]) if dx else (here[0], here[1] + (dy > 0) - (dy < 0))
            route.append(here)
            if here in left:
                left.remove(here)
                eaten[here] = len(route) - 1
    end = max(x for x, _ in cells) + 6
    while here[0] < end:
        here = (here[0] + 1, here[1])
        route.append(here)
    return route, eaten


def snake_svg(theme, cells, total):
    pitch, size, pad = 15.4, 12, 8
    at = lambda v: pad + v * pitch
    route, eaten = snake_route(cells)
    steps = len(route) - 1
    seconds = steps * 0.09
    path = "M" + "L".join(f"{at(x) + size / 2:g} {at(y) + size / 2:g}" for x, y in route)
    rects, frames = [], []
    for (x, y), level in sorted(cells.items()):
        name = ""
        if (x, y) in eaten:
            pct = eaten[(x, y)] / steps * 100
            name = f' class="c" style="animation-name:e{x}_{y}"'
            frames.append(f"@keyframes e{x}_{y}{{0%,{pct:.2f}%{{fill:{theme['cells'][level]}}}{pct + 0.01:.2f}%,100%{{fill:{theme['cells'][0]}}}}}")
        rects.append(f'<rect{name} x="{at(x):g}" y="{at(y):g}" width="{size}" height="{size}" rx="1.5" fill="{theme["cells"][level]}"/>')
    # Tail first, so the head is drawn on top. The offset keeps each part one cell behind.
    body = ""
    for i in range(4, -1, -1):
        s = 14 - i * 1.6
        body += f'<rect class="s" style="animation-delay:{i * 0.09:.2f}s" x="{-s / 2:g}" y="{-s / 2:g}" width="{s:g}" height="{s:g}" rx="3" fill="{RED}" stroke="{theme["fg"]}" stroke-width="{1.6 if i == 0 else 0}"/>'
    w, h = 828, round(pad * 2 + 7 * pitch)
    css = (
        f".c{{animation:{seconds:.1f}s linear infinite}}"
        f".s{{offset-path:path('{path}');offset-rotate:0deg;offset-distance:0%;animation:go {seconds:.1f}s linear infinite both}}"
        "@keyframes go{to{offset-distance:100%}}"
        "@media(prefers-reduced-motion:reduce){.c{animation:none}.s{display:none}}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
        f'aria-label="{total:,} contributions in the last year, being eaten by a snake">'
        f"<style>{css}{''.join(frames)}</style>{''.join(rects)}{body}</svg>"
    )


def main():
    data = fetch()
    user = data["user"]
    calendar = user["contributionsCollection"]["contributionCalendar"]
    repos = [r for r in user["repositories"]["nodes"] if r["name"] != USERNAME]

    languages = Counter()
    for repo in repos:
        if repo["name"] in SKIP_REPOS:
            continue
        for edge in repo["languages"]["edges"]:
            if edge["node"]["name"] not in SKIP_LANGUAGES:
                languages[edge["node"]["name"]] += edge["size"]

    stats = [
        ("Past-year contributions", f"{calendar['totalContributions']:,}"),
        ("PRs merged elsewhere", str(data["search"]["issueCount"])),
        ("Stars earned", f"{sum(r['stargazerCount'] for r in repos):,}"),
        ("Public projects", str(len(repos))),
    ]
    cells = {
        (x, day["weekday"]): LEVELS.index(day["contributionLevel"])
        for x, week in enumerate(calendar["weeks"])
        for day in week["contributionDays"]
    }
    now = datetime.now(timezone.utc)
    today = f"{now.day} {now:%B %Y}"
    for name, theme in THEMES.items():
        for kind, svg in (
            ("stats", stats_svg(theme, stats, today)),
            ("languages", languages_svg(theme, languages)),
            ("snake", snake_svg(theme, cells, calendar["totalContributions"])),
        ):
            (ASSETS / f"{kind}-{name}.svg").write_text(svg, encoding="utf-8")
    print(dict(stats))

    # Self-check: the snake moves one cell at a time and eats every active day.
    route, eaten = snake_route(cells)
    assert all(abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1 for a, b in zip(route, route[1:]))
    assert set(eaten) == {c for c, level in cells.items() if level}


if __name__ == "__main__":
    main()
