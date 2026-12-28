import json, urllib.request, sys
UA = "Mozilla/5.0 (compatible; PricePerBuckBot/1.0; +https://priceperbuck.com/about)"
def get(u):
    r = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(r, timeout=30) as f: return f.read().decode("utf-8", "replace")
for u in open("scripts/_probe_urls.txt").read().split():
    try:
        d = json.loads(get(u.rstrip("/") + ".js"))
        print("OK", u, "|", d.get("title"))
        for v in d.get("variants", [])[:12]: print("   V", repr(v["title"]), v["price"]/100, v.get("available"))
    except Exception as e: print("FAIL", u, e)
for site, words in (("https://www.dymatize.com", ["iso"]), ("https://www.isopure.com", ["zero", "carb"]), ("https://www.optimumnutrition.com/en-us", ["casein"])):
    try:
        d = json.loads(get(site + "/products.json?limit=250"))
        for p in d["products"]:
            if all(w in p["title"].lower() for w in words):
                print("FOUND", site, p["handle"], "|", p["title"], [(v["title"], v["price"], v.get("available")) for v in p["variants"][:10]])
    except Exception as e: print("FAILSITE", site, e)
