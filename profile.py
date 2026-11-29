#!/usr/bin/env python3
"""
Builds dark_mode.svg and light_mode.svg: a neofetch-style profile card.

Left:  ASCII portrait (art/dark.txt, art/light.txt)
Right: info lines + live GitHub stats (repos, stars, commits, followers, lines of code)

Run by .github/workflows/update.yml every day. Locally:
    ACCESS_TOKEN=ghp_xxx PROFILE_EMAIL=... python profile.py
    python profile.py --offline        # placeholder stats, no network (for previewing layout)
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import time
import urllib.error
import urllib.request

# ───────────────────────────── configuration ──────────────────────────────
USER = "ITAXBOX"
HEADER = "ali@itawi"
CODING_SINCE = dt.date(2023, 6, 1)   # "Uptime" counts from here
WIDTH = 60                           # characters per info line (keep lines <= this)

# Shown on the Email line. Set it as a repository variable named PROFILE_EMAIL
# (Settings > Secrets and variables > Actions > Variables). Empty = line hidden.
EMAIL = os.environ.get("PROFILE_EMAIL", "").strip()

# Each entry is one line on the right. ("kv", key, value) | ("blank",) | ("section", title)
# "{uptime}" / "{email}" are filled in automatically. Stats lines are appended at the bottom.
INFO = [
    ("kv", "OS", "Linux, Windows"),
    ("kv", "Uptime", "{uptime}"),
    ("kv", "Host", "Murex"),
    ("kv", "Kernel", "Software Engineer · Backend & Systems"),
    ("kv", "IDE", "IntelliJ IDEA, VS Code, Vim"),
    ("blank",),
    ("kv", "Languages.Programming", "Java, C, C++, Python, TypeScript"),
    ("kv", "Languages.Computer", "SQL, Bash, HTML, CSS, YAML"),
    ("kv", "Languages.Real", "Arabic, English, French"),
    ("blank",),
    ("kv", "Education", "B.Sc. Computer Science, B.Sc. Math"),
    ("kv", "Training", "42 Beirut (Cybersecurity track)"),
    ("kv", "Hobbies.Security", "Reverse Engineering, Malware Analysis"),
    ("kv", "Hobbies.Mind", "Mathematics, Algorithms (800+)"),
    ("blank",),
    ("section", "Contact"),
    ("kv", "Email.Personal", "{email}"),
    ("kv", "Website", "aliitawi.me"),
    ("kv", "LinkedIn", "ali-itawi"),
    ("kv", "LeetCode", "AliItawi"),
    ("blank",),
    ("section", "GitHub Stats"),
]

# Repos to leave out of the lines-of-code / commit count (e.g. vendored or generated code).
EXCLUDE_REPOS: set[str] = set()   # e.g. {"ITAXBOX/some-repo"}

CACHE_FILE = os.path.join("cache", "loc_cache.json")

THEMES = {
    "dark": dict(bg="#161b22", text="#c9d1d9", key="#ffa657", value="#a5d6ff",
                 dots="#616e7f", add="#3fb950", dele="#f85149", art="art/dark.txt"),
    "light": dict(bg="#f6f8fa", text="#24292f", key="#953800", value="#0a3069",
                  dots="#c2cfde", add="#1a7f37", dele="#cf222e", art="art/light.txt"),
}

# ───────────────────────────── GitHub API ─────────────────────────────────
TOKEN = os.environ.get("ACCESS_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""


def gql(query: str, variables: dict, tries: int = 4) -> dict:
    body = json.dumps({"query": query, "variables": variables}).encode()
    for attempt in range(tries):
        req = urllib.request.Request(
            "https://api.github.com/graphql", data=body,
            headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json",
                     "User-Agent": f"{USER}-profile-readme"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (502, 503, 504) and attempt < tries - 1:
                time.sleep(2 ** attempt * 3)
                continue
            raise SystemExit(f"GraphQL HTTP {e.code}: {e.read().decode()[:500]}")
        if "errors" in data and not data.get("data"):
            if attempt < tries - 1:
                time.sleep(2 ** attempt * 3)
                continue
            raise SystemExit(f"GraphQL error: {data['errors']}")
        return data["data"]
    raise SystemExit("GraphQL: out of retries")


def user_info() -> dict:
    q = """query($login: String!) {
      user(login: $login) { id followers { totalCount } } }"""
    u = gql(q, {"login": USER})["user"]
    return {"id": u["id"], "followers": u["followers"]["totalCount"]}


def list_repos(affiliations: list[str]) -> list[dict]:
    q = """query($login: String!, $aff: [RepositoryAffiliation], $cursor: String) {
      user(login: $login) {
        repositories(first: 100, after: $cursor, ownerAffiliations: $aff) {
          pageInfo { endCursor hasNextPage }
          nodes { nameWithOwner stargazerCount parent { nameWithOwner }
                  defaultBranchRef { target { ... on Commit { oid } } } }
        } } }"""
    repos, cursor = [], None
    while True:
        page = gql(q, {"login": USER, "aff": affiliations, "cursor": cursor})["user"]["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return repos
        cursor = page["pageInfo"]["endCursor"]


def repo_loc(name_with_owner: str, author_id: str) -> tuple[int, int, int]:
    """(commits, additions, deletions) by the user on the repo's default branch."""
    owner, name = name_with_owner.split("/", 1)
    q = """query($owner: String!, $name: String!, $id: ID!, $cursor: String) {
      repository(owner: $owner, name: $name) { defaultBranchRef { target { ... on Commit {
        history(first: 100, after: $cursor, author: { id: $id }) {
          totalCount
          pageInfo { endCursor hasNextPage }
          nodes { additions deletions }
        } } } } } }"""
    commits = add = dele = 0
    cursor = None
    while True:
        repo = gql(q, {"owner": owner, "name": name, "id": author_id, "cursor": cursor})["repository"]
        ref = repo and repo["defaultBranchRef"]
        if not ref or not ref["target"] or "history" not in ref["target"]:
            return 0, 0, 0
        hist = ref["target"]["history"]
        commits = hist["totalCount"]
        for n in hist["nodes"]:
            add += n["additions"]
            dele += n["deletions"]
        if not hist["pageInfo"]["hasNextPage"]:
            return commits, add, dele
        cursor = hist["pageInfo"]["endCursor"]


def fetch_stats() -> dict:
    if not TOKEN:
        raise SystemExit("Set ACCESS_TOKEN (or GITHUB_TOKEN), or run with --offline")
    info = user_info()
    owned = list_repos(["OWNER"])
    everything = list_repos(["OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER"])

    cache = {}
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE) as f:
            cache = json.load(f)

    # A fork shares its parent's history, so counting both would count your commits twice.
    names = {r["nameWithOwner"] for r in everything}
    new_cache, commits, add, dele, scanned = {}, 0, 0, 0, 0
    for r in everything:
        key = r["nameWithOwner"]
        if key in EXCLUDE_REPOS or (r["parent"] or {}).get("nameWithOwner") in names:
            continue
        head = ((r.get("defaultBranchRef") or {}).get("target") or {}).get("oid")
        hit = cache.get(key)
        if hit and hit.get("head") == head:
            entry = hit                                   # nothing new on this repo
        else:
            c, a, d = repo_loc(key, info["id"]) if head else (0, 0, 0)
            entry = {"head": head, "commits": c, "add": a, "del": d}
            scanned += 1
        new_cache[key] = entry
        commits += entry["commits"]
        add += entry["add"]
        dele += entry["del"]

    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, "w") as f:
        json.dump(new_cache, f, indent=1, sort_keys=True)
    # Counts only: the run log is public and repo names would reveal private repos.
    print(f"repos: {len(new_cache)} counted, {scanned} rescanned, {len(new_cache) - scanned} from cache")

    return {
        "repos": len(owned),
        "contributed": len(everything),
        "stars": sum(r["stargazerCount"] for r in owned),
        "followers": info["followers"],
        "commits": commits,
        "add": add,
        "del": dele,
    }


# ───────────────────────────── layout helpers ─────────────────────────────
def uptime(since: dt.date, today: dt.date) -> str:
    y = today.year - since.year
    m = today.month - since.month
    d = today.day - since.day
    if d < 0:
        m -= 1
        prev_month_end = today.replace(day=1) - dt.timedelta(days=1)
        d += prev_month_end.day
    if m < 0:
        y -= 1
        m += 12

    def unit(n, word):
        return f"{n} {word}{'' if n == 1 else 's'}"
    return ", ".join([unit(y, "year"), unit(m, "month"), unit(d, "day")])


# A line is a list of (text, css_class) segments; css_class None = default text colour.


def seg_len(line: list) -> int:
    return sum(len(t) for t, _ in line)


def kv(key: str, value_segs: list, width: int, lead: str = ". ") -> list:
    fill = width - len(lead) - len(key) - len(": ") - seg_len(value_segs) - 1
    if fill < 1:
        raise SystemExit(f"Line too long ({1 - fill} chars over): {key}")
    return [(lead, "dots"), (key, "key"), (":", None), (" " + "." * fill + " ", "dots"), *value_segs]


def rule_line(head: str, width: int = WIDTH) -> list:
    return [(head, None), ("—" * (width - len(head) - 2) + "-—", "dots")]


def stats_lines(s: dict) -> list:
    left_w = 33            # left column incl. leading ". "
    right_w = WIDTH - left_w - 3
    n = lambda v: (f"{v:,}", "value")

    repos = kv("Repos", [n(s["repos"]), (" {", None), ("Contributed", "key"), (": ", None),
                         n(s["contributed"]), ("}", None)], left_w)
    stars = kv("Stars", [n(s["stars"])], right_w, lead="")
    commits = kv("Commits", [n(s["commits"])], left_w)
    followers = kv("Followers", [n(s["followers"])], right_w, lead="")
    loc = kv("Lines of Code",
             [n(s["add"] - s["del"]), (" ( ", None), (f"{s['add']:,}++", "add"), (", ", None),
              (f"{s['del']:,}--", "del"), (" )", None)], WIDTH)
    return [repos + [(" | ", None)] + stars, commits + [(" | ", None)] + followers, loc]


def build_lines(stats: dict, today: dt.date) -> list:
    fills = {"{uptime}": uptime(CODING_SINCE, today), "{email}": EMAIL}
    lines = [rule_line(f"{HEADER} ")]
    for i, item in enumerate(INFO):
        if item[0] == "kv":
            value = fills.get(item[2], item[2])
            if value:
                lines.append(kv(item[1], [(value, "value")], WIDTH))
        elif item[0] == "blank":
            # a dotted spacer inside a block, an empty line before a new section
            nxt = INFO[i + 1][0] if i + 1 < len(INFO) else "section"
            lines.append([] if nxt == "section" else [(".", "dots")])
        elif item[0] == "section":
            lines.append(rule_line(f"- {item[1]} "))
    return lines + stats_lines(stats)


# ───────────────────────────── SVG ────────────────────────────────────────
LINE_H = 20          # px between info lines
INFO_X = 395
TOP = 30
ART_FONT = 10        # px, ASCII portrait
ART_LINE_H = 12.2
ART_X = 10


def render_svg(lines: list, theme: dict) -> str:
    with open(theme["art"], encoding="utf-8") as f:
        art = f.read().rstrip("\n").split("\n")

    height = TOP + (len(lines) - 1) * LINE_H + 20
    art_h = (len(art) - 1) * ART_LINE_H
    art_top = (height - art_h) / 2 + ART_FONT * 0.35

    css = {"key": "key", "value": "value", "dots": "cc", "add": "addColor", "del": "delColor"}
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" font-family="ConsolasFallback,Consolas,'
        f'\'DejaVu Sans Mono\',Menlo,monospace" width="985px" height="{height}px" font-size="16px">',
        "<style>",
        "@font-face { src: local('Consolas'), local('Consolas Bold'); font-family: 'ConsolasFallback';"
        " font-display: swap; -webkit-size-adjust: 109%; size-adjust: 109%; }",
        f".key {{fill: {theme['key']};}}",
        f".value {{fill: {theme['value']};}}",
        f".addColor {{fill: {theme['add']};}}",
        f".delColor {{fill: {theme['dele']};}}",
        f".cc {{fill: {theme['dots']};}}",
        "text, tspan {white-space: pre;}",
        "</style>",
        f'<rect width="985px" height="{height}px" fill="{theme["bg"]}" rx="15"/>',
        f'<text x="{ART_X}" y="{art_top:.1f}" fill="{theme["text"]}" font-size="{ART_FONT}px">',
    ]
    for i, row in enumerate(art):
        out.append(f'<tspan x="{ART_X}" y="{art_top + i * ART_LINE_H:.1f}">{html.escape(row)}</tspan>')
    out.append("</text>")

    out.append(f'<text x="{INFO_X}" y="{TOP}" fill="{theme["text"]}">')
    for i, line in enumerate(lines):
        body = "".join(f'<tspan class="{css[c]}">{html.escape(t)}</tspan>' if c else html.escape(t)
                       for t, c in line)
        out.append(f'<tspan x="{INFO_X}" y="{TOP + i * LINE_H}">{body}</tspan>')
    out.append("</text>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> None:
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    if "--offline" in sys.argv:
        stats = {"repos": 31, "contributed": 34, "stars": 35, "followers": 35,
                 "commits": 1234, "add": 234567, "del": 45678}
    else:
        stats = fetch_stats()
    print("stats:", stats)
    lines = build_lines(stats, dt.date.today())
    for line in lines:
        if seg_len(line) > WIDTH:
            raise SystemExit(f"Line over {WIDTH} chars: {''.join(t for t, _ in line)}")
    for name, theme in THEMES.items():
        with open(f"{name}_mode.svg", "w", encoding="utf-8") as f:
            f.write(render_svg(lines, theme))
    print("wrote dark_mode.svg, light_mode.svg")


if __name__ == "__main__":
    main()
