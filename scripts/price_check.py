"""Weekly brand-site price check.

For every product with a "check" entry ({"url": ".../products/<handle>", "variant": "<exact or partial variant title>"}),
fetch the store's public product JSON (<url>.js), read the price and stock of that variant, then:
  - update price, price_date and (for power/batteries) availability in the product file
  - append today's price to public/price_history.json

Safety: a price that moves more than 40% from the stored one is NOT applied (logged instead),
because that usually means the store renamed a variant and we'd be reading a bundle or a different size.

Run:  python3 scripts/price_check.py   (then python3 build_guides.py)
"""
import datetime
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUB = ROOT / "public"
HIST = PUB / "price_history.json"
FILES = ["power", "batteries", "protein"]
MAX_JUMP = 0.40
UA = "Mozilla/5.0 (compatible; PricePerBuckBot/1.0; +https://priceperbuck.com/about)"

today = datetime.date.today()
label = f"{today.day} {today.strftime('%b %Y')}"
iso = today.isoformat()


def fetch(url):
    req = urllib.request.Request(url.rstrip("/") + ".js", headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def pick(variants, want):
    if not want:
        return variants[0]
    for v in variants:
        if v["title"] == want:
            return v
    for v in variants:
        if want.lower() in v["title"].lower():
            return v
    return None


hist = json.loads(HIST.read_text()) if HIST.exists() else {}
cache, log, changed = {}, [], 0

for fn in FILES:
    path = PUB / f"{fn}.json"
    items = json.loads(path.read_text())
    for p in items:
        chk = p.get("check")
        if not chk:
            continue
        key = f'{fn}:{p["brand"]}:{p["name"]}'
        try:
            data = cache.get(chk["url"]) or fetch(chk["url"])
            cache[chk["url"]] = data
        except Exception as e:  # network, 404, bot wall: skip, keep old data
            log.append(f"SKIP {key}: {e}")
            continue
        v = pick(data.get("variants", []), chk.get("variant"))
        if not v:
            log.append(f"SKIP {key}: variant {chk.get('variant')!r} not found")
            continue
        price = round(v["price"] / 100, 2)
        old = p.get("price")
        if old and abs(price - old) / old > MAX_JUMP:
            log.append(f"HOLD {key}: {old} -> {price} (over {int(MAX_JUMP*100)}% move, not applied)")
            continue
        if price != old:
            log.append(f"PRICE {key}: {old} -> {price}")
        p["price"] = price
        p["price_date"] = label
        if fn != "protein":
            avail = "in" if v.get("available") else "out"
            if p.get("availability") != avail:
                log.append(f"STOCK {key}: {p.get('availability')} -> {avail}")
            p["availability"] = avail
            if p.get("note") in ("Sold out at check", "Pre-order"):
                p.pop("note")
        h = hist.setdefault(key, [])
        if h and h[-1][0] == iso:
            h[-1][1] = price
        else:
            h.append([iso, price])
        hist[key] = h[-26:]  # keep about six months of weekly checks
        changed += 1
    path.write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n")

HIST.write_text(json.dumps(hist, indent=1, sort_keys=True) + "\n")
print(f"checked {changed} products")
print("\n".join(log))
sys.exit(0)
