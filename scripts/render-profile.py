"""Render both profile SVGs from a fresh, public contribution snapshot."""

import datetime as dt
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from urllib.request import Request, urlopen

import city
import fish


ROOT = Path(__file__).resolve().parents[1]
LANGUAGE_COLORS = {
    "C": "#555555",
    "C++": "#f34b7d",
    "CSS": "#563d7c",
    "Dart": "#00b4ab",
    "HTML": "#e34c26",
    "Java": "#b07219",
    "JavaScript": "#f1e05a",
    "Python": "#3572a5",
    "Shell": "#89e051",
    "TypeScript": "#3178c6",
}


def github_json(path):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-graphics"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"https://api.github.com{path}", headers=headers)
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def public_repositories(login):
    page = 1
    while True:
        repositories = github_json(f"/users/{login}/repos?per_page=100&page={page}")
        yield from (repo for repo in repositories if not repo["fork"] and not repo["private"])
        if len(repositories) < 100:
            return
        page += 1


def calendar_stats(snapshot):
    rows = snapshot["days"]
    start = dt.date.fromisoformat(rows[0]["date"])
    end = dt.date.fromisoformat(rows[-1]["date"])
    today = dt.datetime.now(dt.timezone.utc).date()
    # GitHub can include the first partial week around the one-year boundary.
    if not 365 <= len(rows) <= 372 or abs((today - end).days) > 1:
        raise ValueError("Expected a fresh year of contribution dates")

    weeks = []
    run = best = 0
    for index, row in enumerate(rows):
        date = dt.date.fromisoformat(row["date"])
        count = row["count"]
        if date != start + dt.timedelta(days=index) or type(count) is not int or count < 0:
            raise ValueError(f"Invalid contribution date or count at {row}")
        weekday = (date.weekday() + 1) % 7
        if not weeks or weekday == 0:
            weeks.append({"contributionDays": []})
        weeks[-1]["contributionDays"].append(
            {"date": row["date"], "weekday": weekday, "contributionCount": count}
        )
        run = run + 1 if count else 0
        best = max(best, run)

    total = sum(row["count"] for row in rows)
    if total != snapshot["total"]:
        raise ValueError("Contribution totals do not match")
    peak = max(rows, key=lambda row: row["count"])
    return {
        "weeks": weeks,
        "total": total,
        "active": sum(row["count"] > 0 for row in rows),
        "streak": best,
        "peak": {"date": peak["date"], "contributionCount": peak["count"]},
        "updated": end,
    }


def repository_stats(login):
    repositories = list(public_repositories(login))

    def languages(repo):
        return github_json(f"/repos/{repo['full_name']}/languages")

    sizes = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for breakdown in pool.map(languages, repositories):
            for name, size in breakdown.items():
                sizes[name] = sizes.get(name, 0) + size
    ordered = sorted(sizes.items(), key=lambda item: (-item[1], item[0]))
    return {
        "stars": sum(repo["stargazers_count"] for repo in repositories),
        "forks": sum(repo["forks_count"] for repo in repositories),
        "repos": len(repositories),
        "langs": [(name, (size, LANGUAGE_COLORS.get(name, "#a9adc6"))) for name, size in ordered],
    }


def main():
    config = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    snapshot = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    login = config["username"]
    if snapshot["login"].casefold() != login.casefold():
        raise ValueError("Contribution snapshot belongs to a different account")
    data = calendar_stats(snapshot) | repository_stats(login)

    city.ACCENT = fish.ACCENT = config["accent"]
    fish.CELLS = fish.palette(fish.ACCENT)
    city_svg = city.render(data)
    fish_svg = fish.render(data["weeks"], data["total"])
    folder = ROOT / "profile"
    folder.mkdir(exist_ok=True)
    (folder / "city-3d.svg").write_text(city_svg, encoding="utf-8")
    (folder / "fish.svg").write_text(fish_svg, encoding="utf-8")
    print(f"{data['total']} contributions across {data['active']} active days")


if __name__ == "__main__":
    main()
