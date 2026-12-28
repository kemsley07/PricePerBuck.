import json, re, urllib.request
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def get(u, acc="text/html"):
    r = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": acc, "Accept-Language": "en-US"})
    with urllib.request.urlopen(r, timeout=30) as f: return f.geturl(), f.status, f.read().decode("utf-8", "replace")
def ld(html):
    out = []
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try: d = json.loads(m.group(1).strip())
        except Exception: continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d])):
            if isinstance(x, dict) and "Product" in str(x.get("@type")):
                offs = x.get("offers"); offs = offs if isinstance(offs, list) else [offs]
                out.append((x.get("name"), [(o.get("price") or o.get("lowPrice"), o.get("availability"), o.get("name") or o.get("sku")) for o in offs if isinstance(o, dict)][:6]))
    return out
html_urls = """https://www.ankersolix.com/products/c1000-gen2
https://www.ankersolix.com/products/c2000-gen2
https://www.ankersolix.com/products/s2000-portable-power-station
https://www.ankersolix.com/products/f3800
https://www.epochbatteries.com/products/12v-100ah-group-24-lifepo4-battery
https://www.epochbatteries.com/products/12v-314ah-group-31-lifepo4-battery
https://www.epochbatteries.com/products/48v-125ah-lithium-battery
https://www.bluettipower.com/products/apex-300-home-battery-backup
https://dymatize.com/iso100
https://www.dymatize.com/
https://www.isopure.com/
https://sunwarrior.com/products/active-protein""".split()
for u in html_urls:
    try:
        f, s, h = get(u)
        t = re.search(r"<title>(.*?)</title>", h, re.S)
        print("HTML", s, u, "->", f, "|", (t.group(1).strip()[:90] if t else ""), "| LD:", ld(h)[:2])
        if "dymatize" in u or "isopure" in u:
            for l in sorted(set(re.findall(r'href="([^"]*(?:iso-?100|zero-carb|unflavored|whey)[^"]*)"', h, re.I)))[:15]: print("   LINK", l)
    except Exception as e: print("HTMLFAIL", u, e)
for site, words in (("https://www.ankersolix.com", ["c1000"]), ("https://www.ankersolix.com", ["c2000"]), ("https://www.ankersolix.com", ["s2000"]), ("https://www.ankersolix.com", ["f3800"]), ("https://www.epochbatteries.com", ["ah"])):
    for page in (1, 2):
        try:
            _, _, b = get(f"{site}/products.json?limit=250&page={page}", "application/json")
            for p in json.loads(b)["products"]:
                if all(w in (p["title"] + p["handle"]).lower() for w in words):
                    print("FOUND", site, p["handle"], "|", p["title"][:70], [(v["title"][:40], v["price"], v.get("available")) for v in p["variants"][:5]])
        except Exception as e: print("FAILSITE", site, page, e); break
