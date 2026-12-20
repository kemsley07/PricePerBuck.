"""Builds src/owner_data.json for the private owner dashboard at /owner.

It reads the product files and the built pages in public/ and works out, for every product:
  - which affiliate network its main link goes through (or that it relies on Sovrn's script)
  - when its price was last checked, and whether the weekly price check covers it
  - whether it has a product page and anything missing (price, link)
and for the site as a whole: page counts, sitemap size, broken internal links and anchors,
and pages that are missing from the sitemap.

The file lives in src/, not public/, so visitors can't download it: the Worker only hands it
out to someone who knows the owner key. build_guides.py runs this at the end of every build.

Run:  python3 scripts/owner_data.py
"""
import datetime
import json
import pathlib
import re
import urllib.parse
from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUB = ROOT / "public"
OUT = ROOT / "src" / "owner_data.json"
SITE = "https://priceperbuck.com"
FILES = {"power": "Power stations", "batteries": "Batteries", "protein": "Protein"}

CJ_HOSTS = ("anrdoezrs.net", "jdoqocy.com", "tkqlhce.com", "dpbolvw.net", "kqzyfj.com", "emjcd.com")
IMPACT_HOSTS = ("sjv.io", "pxf.io", "evyy.net", "ojrq.net", "7eer.net", "r9mp.net")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pid(x):
    return slug(f'{x["brand"]} {x["name"]}')


def host(url):
    h = urllib.parse.urlsplit(url).hostname or ""
    return h[4:] if h.startswith("www.") else h


def norm(url):
    """host + path, lower case, no www, no trailing slash: how the Worker matches a clicked link."""
    s = urllib.parse.urlsplit(url)
    return (host(url) + s.path.rstrip("/")).lower()


def destination(url):
    """Where a tracking link ends up: Awin's ued=, Rakuten's murl=, Sovrn's u=."""
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    for k in ("ued", "murl", "u", "url"):
        if q.get(k):
            return q[k][0]
    return None


def network(url):
    """Which program pays on this link. 'Sovrn only' means no direct link: Sovrn's script may turn it into one."""
    h = host(url)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    if h.endswith("awin1.com"):
        return "Awin", True
    if h.endswith("linksynergy.com"):
        return "Rakuten", True
    if h in ("sovrn.co",) or h.endswith("viglink.com"):
        return "Sovrn link", True
    if any(h.endswith(c) for c in CJ_HOSTS):
        return "CJ", True
    if any(h.endswith(c) for c in IMPACT_HOSTS) or "irclickid" in q:
        return "Impact", True
    if "rfsn" in q or h.endswith("refersion.com"):
        return "Refersion", True
    if "amazon." in h and "tag" in q:
        return "Amazon Associates", True
    return "Sovrn only", False


def parse_date(s):
    for fmt in ("%d %b %Y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except (TypeError, ValueError):
            pass
    return None


# ---------------------------------------------------------------- pages and links

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs, self.ids, self.external = [], set(), []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("href"):
            h = a["href"]
            if h.startswith("/") and not h.startswith("//"):
                self.hrefs.append(h)
            elif h.startswith("http"):
                self.external.append(h)


def page_path(f):
    rel = f.relative_to(PUB).as_posix()
    if rel == "index.html":
        return "/"
    rel = rel[:-5] if rel.endswith(".html") else rel
    return "/" + (rel[:-6] if rel.endswith("/index") else rel)


def resolve(path):
    p = path.split("#")[0].split("?")[0]
    if p == "/":
        return PUB / "index.html"
    p = p.rstrip("/")
    for c in (PUB / (p.lstrip("/") + ".html"), PUB / p.lstrip("/") / "index.html", PUB / p.lstrip("/")):
        if c.is_file():
            return c
    return None


pages = {}
for f in sorted(PUB.rglob("*.html")):
    lp = Links()
    lp.feed(f.read_text(encoding="utf-8"))
    pages[page_path(f)] = (f, lp)

ids_by_file = {f: lp.ids for f, lp in pages.values()}
broken, external = [], {}
for path, (f, lp) in pages.items():
    for h in lp.hrefs:
        target = resolve(h)
        if target is None:
            broken.append({"page": path, "link": h, "why": "page missing"})
        elif "#" in h:
            frag = urllib.parse.unquote(h.split("#", 1)[1])
            if frag and frag not in ids_by_file.get(target, set()):
                broken.append({"page": path, "link": h, "why": "anchor missing"})
    for h in lp.external:
        external[h] = external.get(h, 0) + 1

sitemap = re.findall(r"<loc>(.*?)</loc>", (PUB / "sitemap.xml").read_text())
in_sitemap = {urllib.parse.urlsplit(u).path or "/" for u in sitemap}
not_in_sitemap = sorted(p for p in pages if p not in in_sitemap and p != "/404")
sitemap_dead = sorted(p for p in in_sitemap if resolve(p) is None)


def kind_of(path):
    if path == "/":
        return "Home"
    for pre, name in (("/products/", "Product pages"), ("/guides/", "Guides"), ("/compare/", "Comparisons")):
        if path.startswith(pre):
            return name
    return "Other pages"


page_counts = {}
for p in pages:
    page_counts[kind_of(p)] = page_counts.get(kind_of(p), 0) + 1

# ---------------------------------------------------------------- products

hist = json.loads((PUB / "price_history.json").read_text())
products, index = [], {}

for fn, label in FILES.items():
    for x in json.loads((PUB / f"{fn}.json").read_text()):
        i = pid(x)
        url = x.get("url") or ""
        net, direct = network(url) if url else ("No link", False)
        h = hist.get(f'{fn}:{x["brand"]}:{x["name"]}', [])
        d = parse_date(x.get("price_date"))
        also = [{"store": o.get("store"), "url": o.get("url"), "network": network(o.get("url", ""))[0]}
                for o in x.get("also", [])]
        missing = []
        if not x.get("price"):
            missing.append("price")
        if not url:
            missing.append("link")
        if not x.get("check"):
            missing.append("weekly price check")
        products.append({
            "id": i,
            "category": label,
            "brand": x["brand"],
            "name": x["name"],
            "price": x.get("price"),
            "price_date": d.isoformat() if d else None,
            "price_source": x.get("price_source"),
            "auto_check": bool(x.get("check")),
            "availability": x.get("availability"),
            "url": url,
            "store": host(destination(url) or url) if url else None,
            "network": net,
            "direct": direct,
            "also": also,
            "page": f"/products/{i}" if (PUB / "products" / f"{i}.html").is_file() else None,
            "history_points": len(h),
            "first_price": h[0][1] if h else None,
            "missing": missing,
        })
        # A tracking link (Awin, Rakuten, Sovrn redirect) is matched by where it sends people, because
        # every Awin link shares the same address before the "?".
        links = [url, (x.get("check") or {}).get("url", "")] + [o.get("url", "") for o in x.get("also", [])]
        for u in links:
            if u:
                index.setdefault(norm(destination(u) or u), i)

dates = [p["price_date"] for p in products if p["price_date"]] + [v[-1][0] for v in hist.values() if v]
data = {
    "as_of": max(dates) if dates else None,
    "products": products,
    "link_index": index,
    "pages": {"total": len(pages), "by_type": page_counts, "sitemap_urls": len(sitemap),
              "not_in_sitemap": not_in_sitemap, "sitemap_dead": sitemap_dead},
    "broken_links": broken,
    "external_links": len(external),
}
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
direct = sum(p["direct"] for p in products)
print(f"owner_data: {len(products)} products, {direct} with a direct affiliate link, "
      f"{len(pages)} pages, {len(broken)} broken internal links")
