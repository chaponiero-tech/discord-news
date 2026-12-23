"""Posts verified online co-op finds from Steam to a Discord webhook. Runs once, then exits."""
import json, os, re, sys, time, requests

CFG = json.load(open("news_config.json"))
STATE = "state.json"
UA = {"User-Agent": "community-discord-news/1.0"}
ONLINE_COOP = 38  # Steam category id "Online Co-op"

def get(url, **params):
    r = requests.get(url, params=params, headers=UA, timeout=30)
    r.raise_for_status()
    time.sleep(1.5)
    return r.json()

def search(**flt):
    data = get("https://store.steampowered.com/search/results/", json=1, category3=ONLINE_COOP,
               cc=CFG["country"], l="english", **flt)
    for item in data.get("items", [])[:15]:
        m = re.search(r"/apps/(\d+)/", item.get("logo", ""))
        if m:
            yield int(m.group(1))

def details(appid):
    data = get("https://store.steampowered.com/api/appdetails", appids=appid,
               cc=CFG["country"], l="english")
    entry = data.get(str(appid), {})
    return entry.get("data") if entry.get("success") else None

def reviews(appid):
    q = get(f"https://store.steampowered.com/appreviews/{appid}", json=1, num_per_page=0,
            language="all", purchase_type="all").get("query_summary", {})
    total = q.get("total_reviews", 0)
    return total, (q.get("total_positive", 0) / total if total else 0)

def embed(appid, d, kind):
    price = d.get("price_overview") or {}
    if d.get("type") == "demo":
        cost = "Free demo"
    elif d.get("is_free"):
        cost = "Free to play"
    else:
        cost = price.get("final_formatted", "See Steam page")
        if price.get("discount_percent"):
            cost += f" (-{price['discount_percent']}%)"
    release = d.get("release_date", {})
    date = release.get("date") or "To be announced"
    url = f"https://store.steampowered.com/app/{appid}/"
    return {"title": f"{kind}: {d['name']}"[:256], "url": url, "color": 0x7C3AED,
            "description": d.get("short_description", "")[:400],
            "image": {"url": d.get("header_image", "")},
            "fields": [
                {"name": "Release", "value": ("Coming: " if release.get("coming_soon") else "") + date, "inline": True},
                {"name": "Price", "value": cost, "inline": True},
                {"name": "Online co-op", "value": "Yes (listed on Steam)", "inline": True},
                {"name": "Source", "value": url}]}

def candidates():
    for kind, flt in (("New co-op", {"filter": "popularnew"}),
                      ("Upcoming co-op", {"filter": "popularcomingsoon"}),
                      ("Co-op deal", {"specials": 1}),
                      ("Co-op demo", {"category1": 10})):
        for appid in search(**flt):
            yield kind, appid
    for appid in CFG["classic_appids"]:
        yield "Worth playing together", appid

def good(kind, appid, d):
    if ONLINE_COOP not in [c.get("id") for c in d.get("categories", [])]:
        return False
    if kind == "Upcoming co-op" or kind == "Co-op demo" or kind == "Worth playing together":
        return True
    if kind == "Co-op deal" and (d.get("price_overview") or {}).get("discount_percent", 0) < CFG["min_discount"]:
        return False
    total, ratio = reviews(appid)
    return total >= CFG["min_reviews"] and ratio >= CFG["min_positive"]

def main():
    dry = "--dry-run" in sys.argv
    hook = None if dry else os.environ["DISCORD_WEBHOOK"]
    seen = json.load(open(STATE)) if os.path.exists(STATE) else []
    posted, per_kind = 0, set()
    for kind, appid in candidates():
        if posted >= CFG["max_per_run"]:
            break
        if appid in seen or kind in per_kind:
            continue
        try:
            d = details(appid)
            if not d or not good(kind, appid, d):
                continue
            payload = {"embeds": [embed(appid, d, kind)], "allowed_mentions": {"parse": []}}
            if dry:
                print(json.dumps(payload, indent=2))
            else:
                requests.post(hook, json=payload, timeout=30).raise_for_status()
        except requests.RequestException as e:
            print(f"skip {appid}: {type(e).__name__}")  # never print the webhook URL
            continue
        seen.append(appid); per_kind.add(kind); posted += 1
        if not dry:
            with open(STATE, "w") as f:
                json.dump(seen, f)
    print(f"posted {posted}")

if __name__ == "__main__":
    main()
