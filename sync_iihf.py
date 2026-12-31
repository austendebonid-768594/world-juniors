import json, re, os, requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone

SOURCE = "https://realtime.iihf.com/gamestate/GetLatestScoresState/282"
MIRROR = "https://canada-central.iihf.com/en/events/2027/wm20/schedule"
GROUPS = {
    "groupA": {"USA", "FIN", "SWE", "SVK", "GER"},
    "groupB": {"CAN", "CZE", "SUI", "NOR", "LAT"},
}
NAMES = {"CAN":"Canada","CZE":"Czechia","FIN":"Finland","GER":"Germany","LAT":"Latvia","NOR":"Norway","SUI":"Switzerland","SVK":"Slovakia","SWE":"Sweden","USA":"United States"}

# Keep previously confirmed finals so the IIHF page's short "recent games" list
# never causes older results to disappear.
try:
    with open("data/results.json", encoding="utf-8") as f:
        previous = json.load(f)
except (OSError, ValueError):
    previous = {}
results = previous.get("results", {}).copy()
medal = previous.get("medalGames", {}).copy()

found = 0
headers = {"User-Agent":"Mozilla/5.0 (compatible; WorldJuniorsScoreSync/1.0)"}

# Use IIHF's own live-data endpoint. It returns all tournament games, but
# only records explicitly marked FINAL are saved to the public website.
try:
    response = requests.get(SOURCE, headers=headers, timeout=25)
    response.raise_for_status()
    feed = response.json()
    if isinstance(feed, dict):
        games = feed.get("Games") or feed.get("games") or feed.get("Results") or []
    else:
        games = feed
    for item in games:
        status = str(item.get("Status", "")).upper()
        if status != "FINAL":
            continue
        home_data = item.get("HomeTeam") or {}
        away_data = item.get("GuestTeam") or item.get("AwayTeam") or {}
        home = str(home_data.get("TeamCode", "")).upper()
        away = str(away_data.get("TeamCode", "")).upper()
        group = str(item.get("Group", "")).upper()
        hs = home_data.get("Points")
        aws = away_data.get("Points")
        if home not in NAMES or away not in NAMES or group not in ("A", "B"):
            continue
        if hs is None or aws is None:
            continue
        overtime = bool(
            item.get("IsOvertime")
            or item.get("GameIsFinalOvertime")
            or item.get("GameIsFinalShootout")
        )
        results[home + "-" + away] = {
            "home": home, "away": away,
            "homeScore": int(hs), "awayScore": int(aws),
            "overtime": overtime, "status": "FINAL"
        }
        found += 1
except (requests.RequestException, ValueError, TypeError, AttributeError) as error:
    print("IIHF live-data feed unavailable; trying the official schedule mirror:", error)

# Backup: parse the official IIHF schedule mirror if the live-data feed fails.
if found == 0:
    response = requests.get(MIRROR, headers=headers, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    def attr(card, name):
        return card.get("data-" + name, "")

    def score(card, selector):
        node = card.select_one(selector)
        if not node:
            return None
        value = node.get_text(" ", strip=True)
        return int(value) if value.isdigit() else None

    cards = soup.find_all("div", class_=lambda value: value and "b-card-schedule" in value)
    for card in cards:
        home = attr(card, "hometeam").upper()
        away = attr(card, "guestteam").upper()
        group = attr(card, "group").upper()
        is_final = attr(card, "gameisfinal").lower() == "true"
        overtime = (
            attr(card, "gameisfinalovertime").lower() == "true"
            or attr(card, "gameisfinalshootout").lower() == "true"
        )
        if not is_final or home not in NAMES or away not in NAMES or group not in ("A", "B"):
            continue
        hs, aws = score(card, ".js-homescore"), score(card, ".js-awayscore")
        if hs is None or aws is None:
            continue
        results[home + "-" + away] = {
            "home": home, "away": away,
            "homeScore": hs, "awayScore": aws,
            "overtime": overtime, "status": "FINAL"
        }
        found += 1

if not results:
    raise SystemExit("No confirmed IIHF final scores found; keeping existing published data.")

# Rebuild preliminary-round standings from all stored completed group games.
standings = {}
for key, members in GROUPS.items():
    stats = {code: {"pos":0,"team":NAMES[code],"gp":0,"pts":0,"w":0,"otw":0,"otl":0,"l":0,"gf":0,"ga":0} for code in members}
    for game in results.values():
        home, away = game.get("home"), game.get("away")
        if home not in members or away not in members:
            continue
        h, a = stats[home], stats[away]
        hs, aws = int(game["homeScore"]), int(game["awayScore"])
        h["gp"] += 1; a["gp"] += 1
        h["gf"] += hs; h["ga"] += aws
        a["gf"] += aws; a["ga"] += hs
        if hs > aws:
            if game.get("overtime"):
                h["otw"] += 1; h["pts"] += 2; a["otl"] += 1; a["pts"] += 1
            else:
                h["w"] += 1; h["pts"] += 3; a["l"] += 1
        elif aws > hs:
            if game.get("overtime"):
                a["otw"] += 1; a["pts"] += 2; h["otl"] += 1; h["pts"] += 1
            else:
                a["w"] += 1; a["pts"] += 3; h["l"] += 1
    ordered = sorted(stats.values(), key=lambda x:(-x["pts"],-(x["gf"]-x["ga"]),-x["gf"],x["team"]))
    standings[key] = []
    for pos, item in enumerate(ordered, 1):
        item["pos"] = pos
        item["gfga"] = f'{item["gf"]}:{item["ga"]}'
        item["gd"] = item["gf"]-item["ga"]
        standings[key].append({k:str(item[k]) for k in ("pos","team","gp","pts","w","otw","otl","l","gfga","gd")})

updated = datetime.now(timezone.utc).isoformat()
standings["updatedAt"] = updated
payload = {"updatedAt":updated,"source":SOURCE,"results":results,"medalGames":medal}
os.makedirs("data", exist_ok=True)
with open("data/results.json","w",encoding="utf-8") as f:
    json.dump(payload,f,ensure_ascii=False,indent=2)
with open("data/standings.json","w",encoding="utf-8") as f:
    json.dump(standings,f,ensure_ascii=False,indent=2)
print("IIHF sync:", found, "new/current completed game rows; stored", len(results), "final scores.")
