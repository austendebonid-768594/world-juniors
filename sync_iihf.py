import json, re, os, requests
from bs4 import BeautifulSoup
from datetime import datetime, timezone

SOURCE = "https://stats.iihf.com/Hydra/781/index.html"
GROUPS = {
    "groupA": {"USA", "FIN", "SWE", "SVK", "GER"},
    "groupB": {"CAN", "CZE", "SUI", "NOR", "LAT"},
}
NAMES = {"CAN":"Canada","CZE":"Czechia","FIN":"Finland","GER":"Germany","LAT":"Latvia","NOR":"Norway","SUI":"Switzerland","SVK":"Slovakia","SWE":"Sweden","USA":"United States"}

response = requests.get(SOURCE, headers={"User-Agent":"Mozilla/5.0"}, timeout=30)
response.raise_for_status()
soup = BeautifulSoup(response.text, "html.parser")

games = []
medal = {}
for row in soup.find_all("tr"):
    text = " ".join(row.get_text(" ", strip=True).split())
    phase_match = re.search(r"\b(PRE|BMG|GMG|QF|SF|REL)\\b", text)
    if not phase_match:
        continue
    phase = phase_match.group(1)
    team_match = re.search(r"\b([A-Z]{3})\\s*[-–]\\s*([A-Z]{3})\\b", text[phase_match.end():])
    teams = []
    if team_match:
        teams = [team_match.group(1), team_match.group(2)]
    elif phase in ("BMG", "GMG"):
        teams = re.findall(r"\b(CAN|CZE|FIN|GER|LAT|NOR|SUI|SVK|SWE|USA)\\b", text)
        teams = teams[-2:] if len(teams) >= 2 else []

    if phase in ("BMG", "GMG") and len(teams) == 2:
        medal["bronze" if phase == "BMG" else "gold"] = teams

    if len(teams) != 2 or not all(t in NAMES for t in teams):
        continue
    completed = bool(re.search(r"\bCompleted\\b|\\bFinal\\b", text, re.I))
    if not completed:
        continue
    score_text = text[team_match.end() + phase_match.end():] if team_match else text
    score_match = re.search(r"(\\d+)\\s*[-–]\\s*(\\d+)", score_text)
    if not score_match:
        # fallback: the first score pair in the row after the two team codes
        score_match = re.search(r"(\\d+)\\s*[-–]\\s*(\\d+)", text)
    if not score_match:
        continue
    home_score, away_score = map(int, score_match.groups())
    # IIHF game rows list three period scores; a fourth period pair indicates OT.
    period_pairs = re.findall(r"(\\d+)\\s*[-–]\\s*(\\d+)", text)
    overtime = len(period_pairs) >= 4 or bool(re.search(r"\bOT\\b|Overtime|Shootout", text, re.I))
    games.append({"phase":phase,"home":teams[0],"away":teams[1],"homeScore":home_score,"awayScore":away_score,"overtime":overtime})

results = {}
for game in games:
    results[game["home"]+"-"+game["away"]] = {
        "homeScore":game["homeScore"],"awayScore":game["awayScore"],
        "overtime":game["overtime"],"status":"FINAL"
    }

standings = {}
for key, members in GROUPS.items():
    stats = {}
    for code in members:
        stats[code] = {"pos":0,"team":NAMES[code],"gp":0,"pts":0,"w":0,"otw":0,"otl":0,"l":0,"gf":0,"ga":0}
    for game in games:
        if game["phase"] != "PRE" or game["home"] not in members or game["away"] not in members:
            continue
        h, a = stats[game["home"]], stats[game["away"]]
        hs, aws = game["homeScore"], game["awayScore"]
        h["gp"] += 1; a["gp"] += 1
        h["gf"] += hs; h["ga"] += aws
        a["gf"] += aws; a["ga"] += hs
        if hs > aws:
            if game["overtime"]:
                h["otw"] += 1; h["pts"] += 2; a["otl"] += 1; a["pts"] += 1
            else:
                h["w"] += 1; h["pts"] += 3; a["l"] += 1
        elif aws > hs:
            if game["overtime"]:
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
results_payload = {"updatedAt":updated,"source":SOURCE,"results":results,"medalGames":medal}
os.makedirs("out/data", exist_ok=True)
with open("out/data/standings.json","w",encoding="utf-8") as f:
    json.dump(standings,f,ensure_ascii=False,indent=2)
with open("out/data/results.json","w",encoding="utf-8") as f:
    json.dump(results_payload,f,ensure_ascii=False,indent=2)
if len(games) < 4:
    raise SystemExit("IIHF game rows were not parsed; refusing to publish empty or incomplete data")
print("Synced",len(results),"completed IIHF games; Group A",len(standings["groupA"]),"teams; Group B",len(standings["groupB"]),"teams.")
