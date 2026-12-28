"""Weekly brand-site price check.

For every product with a "check" entry ({"url": ".../products/<handle>", "variant": "<exact or partial variant title>"}),
fetch the store's public product JSON (<url>.js), read the price and stock of that variant, then:
(Stores that aren't Shopify, or hide that JSON, use {"type": "ldjson", "url": ..., "sku": "<optional>"}: the price and stock
are read from the page's schema.org Product markup, the offer with that SKU or else the first offer.)
  - update price, price_date and (for power/batteries) availability in the product file
  - append today's price to public/price_history.json

Safety: a price that moves more than 40% from the stored one is NOT applied (logged instead),
because that usually means the store renamed a variant and we'd be reading a bundle or a different size.

Run:  python3 scripts/price_check.py   (then python3 build_guides.py)
"""
import datetime
import json
import pathlib
import re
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


BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
AVAIL = {"instock": True, "preorder": True, "presale": True, "backorder": True, "limitedavailability": True,
         "soldout": False, "outofstock": False, "discontinued": False}


def fetch_ld(url, sku=None):
    """Price and stock from a page's schema.org Product markup, as a Shopify-style variant dict."""
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA, "Accept": "text/html", "Accept-Language": "en-US"})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", "replace")
    offers = []
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            d = json.loads(m.group(1).strip())
        except ValueError:
            continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d])):
            if isinstance(x, dict) and "Product" in str(x.get("@type")):
                o = x.get("offers") or []
                for y in (o if isinstance(o, list) else o.get("offers", [o]) if isinstance(o, dict) else []):
                    if isinstance(y, dict) and (y.get("price") or y.get("lowPrice")):
                        offers.append(y)
    if sku:
        offers = [o for o in offers if str(o.get("sku")) == sku]
    if not offers:
        return None
    o = offers[0]
    a = str(o.get("availability") or "InStock").rsplit("/", 1)[-1].lower()
    return {"title": o.get("sku") or "", "price": round(float(o.get("price") or o.get("lowPrice")) * 100),
            "available": AVAIL.get(a, True), "preorder": a in ("preorder", "presale")}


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
            if chk.get("type") == "ldjson":
                v = fetch_ld(chk["url"], chk.get("sku"))
            else:
                data = cache.get(chk["url"]) or fetch(chk["url"])
                cache[chk["url"]] = data
                v = pick(data.get("variants", []), chk.get("variant"))
        except Exception as e:  # network, 404, bot wall: skip, keep old data
            log.append(f"SKIP {key}: {e}")
            continue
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
            avail = ("preorder" if v.get("preorder") else "in") if v.get("available") else "out"
            if p.get("availability") != avail:
                log.append(f"STOCK {key}: {p.get('availability')} -> {avail}")
            p["availability"] = avail
            if p.get("note") in ("Sold out at check", "Pre-order") and avail == "in":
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
