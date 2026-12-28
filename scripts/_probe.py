import json, re, urllib.request
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def get(u, acc="text/html"):
    r = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": acc, "Accept-Language": "en-US"})
    with urllib.request.urlopen(r, timeout=30) as f: return f.geturl(), f.status, f.read().decode("utf-8", "replace")
try:
    _, _, b = get("https://www.theisopurecompany.com/products/zero-low-carb-protein-powder.js", "application/json"); d = json.loads(b)
    print("OK isopure", d.get("title"), [(v["title"], v["price"]/100, v.get("available")) for v in d["variants"]])
except Exception as e: print("FAIL isopure", e)
for u in ["https://dymatize.com/products/iso100-gourmet-vanilla", "https://dymatize.com/products/iso100-gourmet-chocolate"]:
    try:
        f, s, h = get(u)
        print("HTML", s, f)
        for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', h, re.S): print("   LD", m.group(1).strip()[:900])
        for m in re.findall(r'"(?:price|sku|size|weight)"\s*:\s*"?[^,}"]{1,40}', h)[:30]: print("   KV", m)
        for m in re.findall(r'[0-9.]+\s*lbs?\b[^<]{0,40}', h)[:15]: print("   LB", m)
        for m in re.findall(r'\$\s?[0-9]{2,3}\.[0-9]{2}', h)[:15]: print("   $", m)
    except Exception as e: print("HTMLFAIL", u, e)
