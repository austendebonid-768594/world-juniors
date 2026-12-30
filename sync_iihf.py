import json, re, os, requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone

SOURCE = "https://www.iihf.com/tournaments/2027/iihf-world-junior-championship-2027/games"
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
page_text = " ".join(BeautifulSoup(response.text, "html.parser").get_text(" ", strip=True).split())

# IIHF lists completed games in the format: NOR 2 Final 3 LAT Group B.
# Live games are deliberately ignored; only the word "Final" is accepted.
pattern = re.compile(r"\b([A-Z]{3})\s+(\d+)\s+Final(?:\s+(OT|SO))?\s+(\d+)\s+([A-Z]{3})\s+Group\s+([AB])\b")
found = 0
for match in pattern.finditer(page_text):
    home, hs, extra, aws, away, group = match.groups()
    if home not in NAMES or away not in NAMES:
        continue
    key = home + "-" + away
    results[key] = {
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
