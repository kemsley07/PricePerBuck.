import json, re, urllib.request
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def get(u, acc="text/html"):
    r = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": acc, "Accept-Language": "en-US"})
    with urllib.request.urlopen(r, timeout=30) as f: return f.geturl(), f.status, f.read().decode("utf-8", "replace")
for u in ["https://dymatize.com/products/iso100-gourmet-vanilla.js", "https://dymatize.com/products/iso100-gourmet-chocolate.js", "https://dymatize.com/products/iso100-fudge-brownie.js"]:
    try:
        _, _, b = get(u, "application/json"); d = json.loads(b)
        print("OK", u, d.get("title"), [(v["title"], v["price"]/100, v.get("available")) for v in d["variants"]])
    except Exception as e: print("FAIL", u, e)
for site, words in (("https://dymatize.com", ["iso100"]), ("https://www.optimumnutrition.com/en-us", ["isopure"]), ("https://www.theisopurecompany.com", ["zero"]), ("https://www.isopure.com", ["zero"])):
    try:
        _, _, b = get(f"{site}/products.json?limit=250", "application/json")
        hits = [p for p in json.loads(b)["products"] if all(w in (p["title"] + p["handle"]).lower() for w in words)]
        print("SITE", site, len(hits))
        for p in hits[:20]: print("   FOUND", p["handle"], "|", p["title"][:60], [(v["title"][:40], v["price"], v.get("available")) for v in p["variants"][:6]])
    except Exception as e: print("FAILSITE", site, e)
for u in ["https://www.theisopurecompany.com/", "https://www.isopureprotein.com/"]:
    try:
        f, s, h = get(u); t = re.search(r"<title>(.*?)</title>", h, re.S)
        print("HTML", s, u, "->", f, "|", t.group(1).strip()[:80] if t else "")
        for l in sorted(set(re.findall(r'href="([^"]*zero[^"]*)"', h, re.I)))[:10]: print("   LINK", l)
    except Exception as e: print("HTMLFAIL", u, e)
