"""Draw assets/stats.svg from live GitHub data.

Needs GITHUB_TOKEN and GH_LOGIN. With --blank it draws an empty panel instead.
"""
import datetime as dt
import json
import os
import pathlib
import sys
import urllib.request
from html import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT = (ROOT / "scripts/dotgothic16-ascii.woff2.b64").read_text().strip()
OUT = ROOT / "assets/stats.svg"
HIDDEN_LANGUAGES = {"Jupyter Notebook"}
TOP_LANGUAGES = 4


def query(q, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": q, "variables": variables}).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        body = json.load(res)
    if body.get("errors"):
        raise SystemExit(f"GitHub API error: {body['errors']}")
    return body["data"]["user"]


def fetch_repos(login):
    stars, languages, cursor = 0, {}, None
    while True:
        page = query(
            """query($login:String!,$cursor:String){user(login:$login){
            repositories(first:100,after:$cursor,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){
            pageInfo{hasNextPage endCursor} nodes{stargazerCount
            languages(first:20,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}}}""",
            login=login, cursor=cursor,
        )["repositories"]
        for repo in page["nodes"]:
            stars += repo["stargazerCount"]
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                if name not in HIDDEN_LANGUAGES:
                    languages[name] = languages.get(name, 0) + edge["size"]
        if not page["pageInfo"]["hasNextPage"]:
            return stars, languages
        cursor = page["pageInfo"]["endCursor"]


def fetch_contributions(login):
    """Return (total in the last year, {date: count} for every year)."""
    user = query(
        """query($login:String!){user(login:$login){contributionsCollection{
        contributionYears contributionCalendar{totalContributions}}}}""", login=login,
    )["contributionsCollection"]
    days = {}
    for year in user["contributionYears"]:
        calendar = query(
            """query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
            contributionsCollection(from:$from,to:$to){contributionCalendar{
            weeks{contributionDays{date contributionCount}}}}}}""",
            login=login, **{"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
        )["contributionsCollection"]["contributionCalendar"]
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                days[dt.date.fromisoformat(day["date"])] = day["contributionCount"]
    return user["contributionCalendar"]["totalContributions"], days


def streaks(days, today):
    """Return (current, longest). A day still in progress does not end a streak."""
    one = dt.timedelta(days=1)
    longest = run = 0
    previous = None
    for day in sorted(d for d, n in days.items() if n and d <= today):
        run = run + 1 if previous and day - previous == one else 1
        longest, previous = max(longest, run), day
    current = run if previous and today - previous <= one else 0
    return current, longest


def top_languages(sizes):
    """Return [(name, percent)] that adds up to 100, with the tail as Other."""
    total = sum(sizes.values())
    if not total:
        return []
    ranked = sorted(sizes.items(), key=lambda kv: -kv[1])
    rows = [[n, s] for n, s in ranked[:TOP_LANGUAGES]]
    if rest := sum(s for _, s in ranked[TOP_LANGUAGES:]):
        rows.append(["Other", rest])
    exact = [s * 100 / total for _, s in rows]
    percent = [int(e) for e in exact]
    for i in sorted(range(len(rows)), key=lambda i: percent[i] - exact[i])[: 100 - sum(percent)]:
        percent[i] += 1
    return [(n, p) for (n, _), p in zip(rows, percent)]


def text(x, y, value, size, fill="#fff1ea", extra=""):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" {extra}>{escape(value)}</text>'


def render(contributions, streak, best, stars, languages):
    end = 'text-anchor="end"'
    out = [
        '<rect x="2" y="2" width="876" height="316" rx="10" fill="#2a1d2c" stroke="#f3b7a4" stroke-width="2"/>'
        '<path d="M2 12a10 10 0 0 1 10-10h856a10 10 0 0 1 10 10v44H2z" fill="#f3b7a4"/>',
        text(24, 38, "STATUS", 27, "#2a1d2c"), text(856, 37, "watsonjph", 24, "#2a1d2c", end),
    ]
    cards = [("CONTRIBUTIONS", "last year", contributions), ("STREAK", best, streak), ("STARS", "all repos", stars)]
    for i, (title, note, value) in enumerate(cards):
        y = 74 + i * 78
        out += [
            f'<rect x="22" y="{y}" width="364" height="68" rx="6" fill="#40303f" stroke="#7b5d6d" stroke-width="1.5"/>',
            text(38, y + 29, title, 20, "#f0c9bd"), text(38, y + 54, note, 18, "#c9a4a6"),
            text(370, y + 46, value, 36, "#ffe3a8", end),
        ]
    out.append(text(414, 94, "MOST USED LANGUAGES", 20, "#f0c9bd"))
    if not languages:
        out.append(text(414, 132, "loading...", 21))
    widest = max((p for _, p in languages), default=1)
    for i, (name, percent) in enumerate(languages):
        y = 112 + i * 39
        label = name if len(name) <= 12 else name[:11] + "."
        out += [
            text(414, y + 20, label, 21 if len(label) <= 10 else 18),
            f'<rect x="546" y="{y + 3}" width="240" height="20" rx="3" fill="#40303f"/>'
            f'<rect class="gr" x="546" y="{y + 3}" width="{max(3, 240 * percent / widest):.0f}" height="20" rx="3" '
            f'fill="#f3b7a4" style="animation-delay:{i * .15:.2f}s"/>',
            text(852, y + 20, f"{percent}%" if percent else "<1%", 21, extra=end),
        ]
    css = (
        f"@font-face{{font-family:dot;src:url(data:font/woff2;base64,{FONT})}}text{{font-family:dot,monospace}}"
        ".gr{transform-box:fill-box;transform-origin:0 50%;animation:gr 1.2s ease-out backwards}"
        "@keyframes gr{from{transform:scaleX(0)}}@media(prefers-reduced-motion:reduce){*{animation:none!important}}"
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 320" width="880" height="320" role="img" '
        f'aria-label="GitHub stats"><style>{css}</style>{"".join(out)}</svg>\n'
    )


def main():
    if "--blank" in sys.argv:
        OUT.write_text(render("--", "--", "best --", "--", []))
        return
    login = os.environ["GH_LOGIN"]
    stars, sizes = fetch_repos(login)
    total, days = fetch_contributions(login)
    streak, best = streaks(days, dt.datetime.now(dt.timezone.utc).date())
    unit = "day" if streak == 1 else "days"
    OUT.write_text(render(f"{total:,}", f"{streak} {unit}", f"best {best}", f"{stars:,}", top_languages(sizes)))
    print(f"contributions={total} streak={streak} best={best} stars={stars}")


if __name__ == "__main__":
    main()
