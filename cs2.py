"""Big CS2 events (PandaScore free plan) -> Discord webhook. --dry-run prints instead of posting."""
import json, os, re, sys, requests

API = "https://api.pandascore.co/csgo"   # PandaScore keeps the "csgo" path for CS2
STATE = "state_cs2.json"
MIN_PRIZE = 1_000_000

def get(path, **params):
    r = requests.get(API + path, params=params, timeout=30,
                     headers={"Authorization": "Bearer " + os.environ["PANDASCORE_TOKEN"]})
    r.raise_for_status()
    return r.json()

def usd(text):
    if not text or not re.search(r"dollar|usd|\$", text, re.I):
        return 0
    m = re.search(r"\d[\d,]*", text)
    return int(m.group().replace(",", "")) if m else 0

def series(stages):
    """Merge a tournament's stages into one event."""
    out = {}
    for t in stages:
        e = out.setdefault(t["serie_id"], {"stages": [], "teams": set(), "prize": 0, "big_tier": False})
        e["stages"].append(t["id"])
        e["teams"].update(x["name"] for x in t.get("teams") or [])
        e["prize"] = max(e["prize"], usd(t.get("prizepool")))
        e["big_tier"] |= t.get("tier") == "s"
        league, serie = t.get("league") or {}, t.get("serie") or {}
        e["name"] = f"{league.get('name', '')} {serie.get('full_name', '')}".strip()
        e["url"] = league.get("url")
        e["begin"] = min(filter(None, [e.get("begin"), t.get("begin_at")]), default=None)
        e["end"] = max(filter(None, [e.get("end"), t.get("end_at")]), default=None)
    return {k: v for k, v in out.items() if v["prize"] >= MIN_PRIZE or v["big_tier"]}

def embed(title, e, extra=()):
    day = lambda s: s[:10] if s else "TBA"
    fields = [{"name": "Prize pool", "value": f"${e['prize']:,}" if e["prize"] else "Not listed"},
              {"name": "Dates", "value": f"{day(e['begin'])} to {day(e['end'])}"},
              {"name": "Teams", "value": ", ".join(sorted(e["teams"]))[:1000] or "Not announced"},
              *extra,
              {"name": "Source", "value": e["url"] or "PandaScore (pandascore.co)"}]
    return {"title": title[:256], "color": 0xF59E0B, "fields": fields}

def final_result(e):
    ids = ",".join(map(str, e["stages"]))
    for m in get("/matches/past", **{"filter[tournament_id]": ids, "sort": "-end_at", "per_page": 20}):
        if "grand final" in (m.get("name") or "").lower() and m.get("winner_id"):
            names = {o["opponent"]["id"]: o["opponent"]["name"] for o in m["opponents"]}
            score = " - ".join(f"{names.get(r['team_id'], '?')} {r['score']}" for r in m["results"])
            return [{"name": "Winner", "value": names.get(m["winner_id"], "?")},
                    {"name": "Grand final", "value": score}]

def main():
    dry = "--dry-run" in sys.argv
    if not os.environ.get("PANDASCORE_TOKEN"):
        print("PANDASCORE_TOKEN not set, skipping CS2"); return
    hook = None if dry else os.environ["DISCORD_WEBHOOK"]
    seen = json.load(open(STATE)) if os.path.exists(STATE) else []

    def post(key, payload):
        if dry:
            print(json.dumps(payload, indent=2))
        else:
            requests.post(hook, json={"embeds": [payload], "allowed_mentions": {"parse": []}},
                          timeout=30).raise_for_status()
            seen.append(key)
            with open(STATE, "w") as f:
                json.dump(seen, f)

    current = get("/tournaments/running", per_page=100) + get("/tournaments/upcoming", per_page=100)
    for sid, e in series(current).items():
        if f"event-{sid}" not in seen:
            post(f"event-{sid}", embed(f"CS2 event: {e['name']}", e))
    for sid, e in series(get("/tournaments/past", sort="-end_at", per_page=50)).items():
        if f"final-{sid}" not in seen:
            result = final_result(e)
            if result:
                post(f"final-{sid}", embed(f"CS2 champions: {e['name']}", e, result))

if __name__ == "__main__":
    main()
