"""Fill in the stats window of assets/desktop-main.svg from live GitHub data.

Needs GITHUB_TOKEN and GH_LOGIN.
"""
import datetime as dt
import json
import os
import pathlib
import urllib.request
from html import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "assets/desktop-main.svg"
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


def text(x, value, y, fill="#eaddda", extra=""):
    return f'<text x="{x:.1f}" y="{y}" style="fill:{fill}" {extra}>{escape(value)}</text>'


def render(contributions, streak, stars, languages):
    """Draw the inside of the stats window: one line of totals, then languages."""
    left, width, char = 416, 432, 9.6
    totals = [
        (contributions, "contributions", "#f0a793"),
        (streak, "day streak", "#8fc0b1"),
        (stars, "star" if stars == "1" else "stars", "#e3868b"),
    ]
    used = sum(len(value) + 1 + len(label) for value, label, _ in totals) * char
    gap = max(6, (width - used) / (len(totals) - 1))
    out, x = [], float(left)
    for value, label, color in totals:
        out.append(text(x, value, 573, color, 'font-weight="700"'))
        x += (len(value) + 1) * char
        out.append(text(x, label, 573, "#c9b4bd"))
        x += len(label) * char + gap
    bar, x = [], float(left)
    for (_, percent), color in zip(languages, COLORS):
        size = width * percent / 100
        bar.append(f'<rect x="{x:.1f}" y="587" width="{max(2, size - 3):.1f}" height="10" rx="2" fill="{color}"/>')
        x += size
    out.append(f'<g class="gr">{"".join(bar)}</g>')
    x = float(left)
    for (name, percent), color in zip(languages, COLORS):
        label = f"{name} {percent}%" if percent else f"{name} <1%"
        # Leave out what does not fit on the line; the bar still shows it.
        if name == "Other" or x + 16 + len(label) * char > left + width + 1:
            break
        out += [f'<circle cx="{x + 5:.1f}" cy="617" r="5" fill="{color}"/>', text(x + 16, label, 622)]
        x += 16 + len(label) * char + 18
    return f'<g class="st">{"".join(out)}</g>'


def write(panel):
    start, end = "<!--stats-->", "<!--/stats-->"
    svg = OUT.read_text()
    if svg.count(start) != 1 or svg.count(end) != 1:
        raise SystemExit(f"Stats markers not found in {OUT}")
    OUT.write_text(svg.split(start)[0] + start + panel + end + svg.split(end)[1])


def main():
    login = os.environ["GH_LOGIN"]
    stars, sizes = fetch_repos(login)
    total, days = fetch_contributions(login)
    streak, best = streaks(days, dt.datetime.now(dt.timezone.utc).date())
    write(render(f"{total:,}", str(streak), f"{stars:,}", top_languages(sizes)))
    print(f"contributions={total} streak={streak} best={best} stars={stars}")


if __name__ == "__main__":
    main()
