"""Update the offline GitHub Star snapshot using an authenticated GitHub CLI."""
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

SERVER = Path(__file__).resolve().parents[1] / "server"


def github_stars(repo):
    response = subprocess.check_output(["gh", "api", "--hostname", "github.com", f"repos/{repo}"], timeout=30)
    data = json.loads(response)
    stars = data["stargazers_count"]
    if data["full_name"].casefold() != repo.casefold() or type(stars) is not int or stars < 0:
        raise ValueError(f"Check GitHub metadata for {repo}")
    return stars


def refresh():
    projects = json.loads((SERVER / "library_projects.json").read_text(encoding="utf-8"))
    counts = {row["repo"]: github_stars(row["repo"]) for row in projects}
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    snapshot = json.dumps({"as_of": today, "stars": counts}, indent=2, ensure_ascii=False)
    target = SERVER / "library_stars.json"
    with TemporaryDirectory(dir=SERVER) as folder:
        pending = Path(folder) / target.name
        pending.write_text(snapshot + "\n", encoding="utf-8", newline="\n")
        pending.replace(target)
    print(f"{today}: updated {len(counts)} repositories")


if __name__ == "__main__":
    refresh()
