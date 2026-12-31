import json, re, os, requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone

SOURCE = "https://canada-central.iihf.com/en/events/2027/wm20/schedule"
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

response = requests.get(SOURCE, headers={"User-Agent":"Mozilla/5.0 (compatible; WorldJuniorsScoreSync/1.0)"}, timeout=30)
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

found = 0
# Read the official IIHF tournament schedule cards from IIHF's Canada mirror.
# The main iihf.com host blocks automated requests; this mirror serves the same IIHF schedule.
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
    key = home + "-" + away
    results[key] = {
        "home": home, "away": away,
        "homeScore": hs, "awayScore": aws,
        "overtime": overtime, "status": "FINAL"
    }
    found += 1

# Fallback for a mirror markup change: parse the IIHF scoreboard text.
if found == 0:
    page_text = " ".join(soup.get_text(" ", strip=True).split())
    pattern = re.compile(r"\\b([A-Z]{3})\\s+(\\d+)\\s+Final(?:\\s+(OT|SO))?\\s+(\\d+)\\s+([A-Z]{3})\\s+Group\\s+([AB])\\b")
    for match in pattern.finditer(page_text):
        home, hs, extra, aws, away, group = match.groups()
        if home in NAMES and away in NAMES:
            results[home + "-" + away] = {
                "home": home, "away": away,
                "homeScore": int(hs), "awayScore": int(aws),
                "overtime": bool(extra), "status": "FINAL"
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
