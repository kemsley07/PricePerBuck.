import json, urllib.request
UA = "Mozilla/5.0 (compatible; PricePerBuckBot/1.0; +https://priceperbuck.com/about)"
for u in ["https://www.theisopurecompany.com/products/flavored-protein-powder.js", "https://www.theisopurecompany.com/products/unflavored-protein-powder.js"]:
    try:
        r = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "application/json"})
        d = json.loads(urllib.request.urlopen(r, timeout=30).read())
        print("ISO", u, d.get("title"))
        for v in d["variants"]: print("   V", repr(v["title"]), v["price"] / 100, v.get("available"))
    except Exception as e: print("ISOFAIL", u, e)
