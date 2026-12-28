import json, re, urllib.request
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def get(u, acc="text/html"):
    r = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": acc, "Accept-Language": "en-US"})
    with urllib.request.urlopen(r, timeout=30) as f: return f.geturl(), f.status, f.read().decode("utf-8", "replace")
for u in ["https://www.theisopurecompany.com/products/zero-low-carb-protein-powder", "https://www.theisopurecompany.com/products/zero-low-carb-protein-powder.json", "https://www.theisopurecompany.com/products/zero-low-carb-protein-powder.js"]:
    try:
        f, s, h = get(u, "application/json" if "json" in u or u.endswith(".js") else "text/html")
        print("GOT", s, f, len(h))
        if u.endswith((".json", ".js")):
            d = json.loads(h); d = d.get("product", d)
            print("   ", d.get("title"), [(v["title"], v["price"], v.get("available")) for v in d["variants"]])
        else:
            for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', h, re.S):
                if "Product" in m.group(1): print("   LD", m.group(1).strip()[:1500])
            for m in re.findall(r'"title":"[^"]{0,60}","option1":"[^"]*"[^}]{0,200}"price":\d+', h)[:12]: print("   V", m)
    except Exception as e: print("FAIL", u, e)
