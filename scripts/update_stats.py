"""Draw assets/stats-bar.svg from live GitHub data.

Needs GITHUB_TOKEN and GH_LOGIN.
"""
import datetime as dt
import json
import os
import pathlib
import urllib.request
from html import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT = (ROOT / "scripts/jetbrainsmono-ascii.woff2.b64").read_text().strip()
OUT = ROOT / "assets/stats-bar.svg"
HIDDEN_LANGUAGES = {"Jupyter Notebook"}
TOP_LANGUAGES = 4
COLORS = ["#f0a793", "#8fc0b1", "#d9746c", "#c3a3d6", "#8d7886"]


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


def text(x, y, value, size, fill="#eaddda", extra=""):
    return f'<text x="{x:.1f}" y="{y}" font-size="{size}" fill="{fill}" {extra}>{escape(value)}</text>'


def render(contributions, streak, best, stars, languages):
    out = ['<rect x="1" y="1" width="878" height="94" rx="12" fill="#211b22" stroke="#5d4c5a" stroke-width="2"/>']
    cards = [
        (32, contributions, "contributions", "#f0a793"),
        (176, streak, best, "#8fc0b1"),
        (346, stars, "stars", "#e3868b"),
    ]
    for x, value, note, color in cards:
        out += [text(x, 47, value, 28, color, 'font-weight="700"'), text(x, 76, note, 16, "#c9b4bd")]
    left, width = 424, 424
    bar, x, legend_x = [], float(left), float(left)
    for (_, percent), color in zip(languages, COLORS):
        size = width * percent / 100
        bar.append(f'<rect x="{x:.1f}" y="28" width="{max(2, size - 3):.1f}" height="18" fill="{color}"/>')
        x += size
    out.append(f'<g clip-path="url(#bar)"><g class="gr">{"".join(bar)}</g></g>')
    named = [(n, p) for n, p in languages if n != "Other"][:3]
    labels = [f"{n} {p}%" if p else f"{n} <1%" for n, p in named]
    # Shrink the legend when long language names would not fit on one line.
    char = min(9.6, (width - 30 * len(labels) + 12) / max(1, sum(map(len, labels))))
    for label, color in zip(labels, COLORS):
        out += [
            f'<circle cx="{legend_x + 6:.1f}" cy="71" r="6" fill="{color}"/>',
            text(legend_x + 18, 76, label, round(char / .6, 1)),
        ]
        legend_x += 30 + len(label) * char
    css = (
        f"@font-face{{font-family:mono;font-weight:100 800;src:url(data:font/woff2;base64,{FONT})}}"
        "text{font-family:mono,monospace}"
        ".gr{transform-box:fill-box;transform-origin:0 50%;animation:gr 1.2s ease-out backwards}"
        "@keyframes gr{from{transform:scaleX(0)}}@media(prefers-reduced-motion:reduce){*{animation:none!important}}"
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 96" width="880" height="96" role="img" '
        f'aria-label="GitHub stats"><style>{css}</style>'
        f'<defs><clipPath id="bar"><rect x="{left}" y="28" width="{width}" height="18" rx="6"/></clipPath></defs>'
        f'{"".join(out)}</svg>\n'
    )


def main():
    login = os.environ["GH_LOGIN"]
    stars, sizes = fetch_repos(login)
    total, days = fetch_contributions(login)
    streak, best = streaks(days, dt.datetime.now(dt.timezone.utc).date())
    unit = "day" if streak == 1 else "days"
    OUT.write_text(render(f"{total:,}", f"{streak} {unit}", f"streak, best {best}", f"{stars:,}", top_languages(sizes)))
    print(f"contributions={total} streak={streak} best={best} stars={stars}")


if __name__ == "__main__":
    main()
