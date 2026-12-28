"""Swap plain store links to direct affiliate links for brands marked enabled in affiliate_swaps.json.

Awin brands need "mid" (advertiser ID); other networks need "link", a deep-link template with {url} where the
encoded store address goes. Links that already go through a network are not touched. Run build_guides.py after.
"""
import json, pathlib, urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "scripts" / "affiliate_swaps.json").read_text())
AWIN_AFF = "3187066"
NETWORK_HOSTS = ("awin1.com", "linksynergy.com", "sovrn.co", "amazon.", "anrdoezrs", "jdoqocy", "tkqlhce", "dpbolvw", "kqzyfj")


def wrap(brand, url):
    c = CFG.get(brand) or {}
    if not c.get("enabled") or any(h in url for h in NETWORK_HOSTS):
        return url
    q = urllib.parse.quote(url, safe="")
    if c.get("network") == "Awin" and c.get("mid"):
        return f"https://www.awin1.com/cread.php?awinmid={c['mid']}&awinaffid={AWIN_AFF}&ued={q}"
    if c.get("link") and "{url}" in c["link"]:
        return c["link"].replace("{url}", q)
    return url


n = 0
for fn in ("power", "batteries", "protein"):
    path = ROOT / "public" / f"{fn}.json"
    items = json.loads(path.read_text())
    for p in items:
        if p.get("url"):
            new = wrap(p["brand"], p["url"])
            if new != p["url"]:
                p["url"], n = new, n + 1
    path.write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n")
print(f"swapped {n} links")
