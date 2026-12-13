"""Build static guide pages from public/*.json.

Run:  python3 build_guides.py
Writes public/guides/*.html, public/guides/index.html and public/sitemap.xml.
Re-run after updating batteries.json or power.json so the guides match the tool pages.
"""
import json, html, pathlib, datetime

ROOT = pathlib.Path(__file__).parent
PUB = ROOT / "public"
OUT = PUB / "guides"
SITE = "https://priceperbuck.com"

bat = json.loads((PUB / "batteries.json").read_text())
pwr = json.loads((PUB / "power.json").read_text())
for x in bat + pwr:
    x["per_wh"] = x["price"] / x["watt_hours"]

AVAIL = {"in": "In stock", "out": "Sold out", "preorder": "Pre-order"}
e = html.escape


def money(v):
    return f"${v:,.2f}" if v % 1 else f"${v:,.0f}"


def checked_dates(items):
    return ", ".join(sorted({x.get("price_date", "") for x in items if x.get("price_date")}))


def ranked(items):
    return sorted(items, key=lambda x: x["per_wh"])


def cheapest_in_stock(items):
    s = [x for x in ranked(items) if x.get("availability") == "in"]
    return s[0] if s else None


def bat_spec(x):
    bits = [f'{x["voltage"]}V {x["amp_hours"]:g}Ah']
    if x.get("bms_a"):
        bits.append(f'{x["bms_a"]}A BMS')
    if x.get("weight_lb"):
        bits.append(f'{x["weight_lb"]:g} lb')
    if x.get("heated"):
        bits.append("self-heating")
    elif x.get("low_temp_cutoff"):
        bits.append("low-temp charge cutoff")
    if x.get("bluetooth"):
        bits.append("Bluetooth")
    if x.get("warranty_years"):
        bits.append(f'{x["warranty_years"]}-yr warranty')
    return ", ".join(bits)


def pwr_spec(x):
    bits = []
    if x.get("output_watts"):
        bits.append(f'{x["output_watts"]:,}W output')
    if x.get("chemistry"):
        bits.append(x["chemistry"])
    if x.get("weight_lb"):
        bits.append(f'{x["weight_lb"]:g} lb')
    if x.get("warranty_years"):
        bits.append(f'{x["warranty_years"]}-yr warranty')
    return ", ".join(bits)


def table(items, spec):
    rows = []
    for i, x in enumerate(ranked(items), 1):
        av = AVAIL.get(x.get("availability"), "")
        note = f' ({e(x["note"])})' if x.get("note") and x["note"] not in ("Pre-order", "Sold out at check") else ""
        rows.append(
            f'<tr><td>{i}</td><td><a href="{e(x["url"])}" rel="nofollow sponsored">{e(x["brand"])} {e(x["name"])}</a>'
            f'<small>{e(spec(x))}</small></td><td>{x["watt_hours"]:,.0f}</td><td>{money(x["price"])}{note}</td>'
            f'<td><b>${x["per_wh"]:.3f}</b></td><td>{av}</td></tr>'
        )
    return (
        '<div class="tbl"><table><thead><tr><th>#</th><th>Product</th><th>Wh</th><th>Price</th>'
        '<th>$/Wh</th><th>Stock</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>"
    )


def spread(items):
    r = [x for x in ranked(items) if x.get("availability") == "in"]
    if len(r) < 2:
        return ""
    lo, hi = r[0], r[-1]
    return (f'<p>Among the in-stock options, cost per watt-hour runs from <b>${lo["per_wh"]:.3f}</b> '
            f'({e(lo["brand"])} {e(lo["name"])}) to <b>${hi["per_wh"]:.3f}</b> ({e(hi["brand"])} {e(hi["name"])}), '
            f'so the most expensive costs {hi["per_wh"] / lo["per_wh"]:.1f}× as much for the same stored energy.</p>')


def pick_line(items):
    p = cheapest_in_stock(items)
    if not p:
        return ""
    return (f'<p class="pick">Lowest cost per Wh in stock: <b>{e(p["brand"])} {e(p["name"])}</b> at '
            f'<b>${p["per_wh"]:.3f}/Wh</b> ({money(p["price"])} for {p["watt_hours"]:,.0f} Wh).</p>')


GUIDES = []


def guide(slug, title, h1, desc, items, kind, intro, extra=""):
    GUIDES.append(dict(slug=slug, title=title, h1=h1, desc=desc, items=items, kind=kind, intro=intro, extra=extra))


def brand_summary(items):
    by = {}
    for x in items:
        by.setdefault(x["brand"], []).append(x)
    rows = []
    for b, xs in sorted(by.items(), key=lambda kv: min(x["per_wh"] for x in kv[1])):
        lo = min(xs, key=lambda x: x["per_wh"])
        avg = sum(x["per_wh"] for x in xs) / len(xs)
        rows.append(f'<tr><td>{e(b)}</td><td>{len(xs)}</td><td>${lo["per_wh"]:.3f} <small>{e(lo["name"])}</small></td>'
                    f'<td>${avg:.3f}</td></tr>')
    return ('<h2>By brand</h2><div class="tbl"><table><thead><tr><th>Brand</th><th>Models</th><th>Lowest $/Wh</th>'
            '<th>Average $/Wh</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")


# ---- battery guides ----
b12_100 = [x for x in bat if x["voltage"] == 12 and x["amp_hours"] == 100]
guide("best-value-12v-100ah-lifepo4-battery",
      "Best value 12V 100Ah LiFePO4 battery: cost per Wh compared",
      "Best value 12V 100Ah LiFePO4 battery",
      "Every 12V 100Ah LiFePO4 battery we track, ranked by price per watt-hour.",
      b12_100, "bat",
      "<p>All of these store 1,280 Wh, so the cheapest per watt-hour is simply the cheapest battery. "
      "What changes between them is the BMS rating, cold-weather protection, Bluetooth and warranty, listed under each one.</p>")

guide("cheapest-lifepo4-battery-per-wh",
      "Cheapest LiFePO4 battery per watt-hour (all sizes ranked)",
      "Cheapest LiFePO4 battery per watt-hour",
      "LiFePO4 batteries from 12V to 48V ranked by what one watt-hour of storage costs.",
      bat, "bat",
      "<p>A bigger battery usually costs less per watt-hour, so comparing sticker prices across sizes is misleading. "
      "This list puts every size on the same scale: price divided by watt-hours.</p>")

guide("best-value-24v-lifepo4-battery",
      "Best value 24V LiFePO4 battery: cost per Wh compared",
      "Best value 24V LiFePO4 battery",
      "24V LiFePO4 batteries ranked by price per watt-hour.",
      [x for x in bat if x["voltage"] == 24], "bat",
      "<p>24V banks are common in larger vans, boats and off-grid sheds because they halve the current for the same power. "
      "These are the 24V batteries we track, ranked by cost per watt-hour.</p>")

guide("best-value-48v-lifepo4-battery",
      "Best value 48V LiFePO4 battery: cost per Wh compared",
      "Best value 48V LiFePO4 battery",
      "48V LiFePO4 batteries for home and off-grid systems, ranked by price per watt-hour.",
      [x for x in bat if x["voltage"] == 48], "bat",
      "<p>48V batteries are used with home and off-grid inverters. These are the 48V models we track, ranked by cost per watt-hour.</p>")

cold = [x for x in bat if x.get("heated") or x.get("low_temp_cutoff")]
guide("lifepo4-battery-for-cold-weather",
      "Cheapest cold-weather LiFePO4 battery (self-heating or low-temp cutoff)",
      "Cheapest LiFePO4 batteries for cold weather",
      "LiFePO4 batteries with self-heating or low-temperature charge protection, ranked by price per watt-hour.",
      cold, "bat",
      "<p>Charging LiFePO4 below freezing can damage the cells. Batteries either block charging in the cold "
      "(low-temperature cutoff) or warm themselves first (self-heating). Every battery here has at least one of the two, as listed by the brand.</p>")

prem = [x for x in bat if x["brand"] in ("Battle Born", "LiTime", "Redodo")]
guide("battle-born-vs-litime-vs-redodo",
      "Battle Born vs LiTime vs Redodo: cost per Wh compared",
      "Battle Born vs LiTime vs Redodo",
      "Battle Born, LiTime and Redodo LiFePO4 batteries compared on price per watt-hour.",
      prem, "bat",
      "<p>Battle Born is the premium US brand; LiTime and Redodo are the budget names most buyers compare it with. "
      "Here is what each charges for one watt-hour of storage, model by model.</p>",
      brand_summary(prem))

# ---- power station guides ----
guide("cheapest-power-station-per-wh",
      "Cheapest portable power station per watt-hour (ranked)",
      "Cheapest portable power station per watt-hour",
      "Portable power stations from EcoFlow, Bluetti, Jackery and Anker ranked by price per watt-hour.",
      pwr, "pwr",
      "<p>Power stations range from 250 Wh to over 5,000 Wh, so sticker prices don't compare. "
      "This ranks every model we track by price divided by rated battery capacity.</p>")

guide("ecoflow-vs-bluetti-vs-jackery-vs-anker",
      "EcoFlow vs Bluetti vs Jackery vs Anker: cost per Wh compared",
      "EcoFlow vs Bluetti vs Jackery vs Anker",
      "The four big power station brands compared on price per watt-hour, model by model.",
      pwr, "pwr",
      "<p>Each brand's cheapest and average cost per watt-hour, then every model ranked together.</p>",
      brand_summary(pwr))

guide("best-value-power-station-under-500",
      "Best value power station under $500 (cost per Wh)",
      "Best value power station under $500",
      "Portable power stations priced at $500 or less, ranked by price per watt-hour.",
      [x for x in pwr if x["price"] <= 500], "pwr",
      "<p>Every power station we track at $500 or less, ranked by how much battery you get per dollar.</p>")

guide("best-value-1000wh-power-station",
      "Best value 1000Wh power station: cost per Wh compared",
      "Best value 1000Wh power station",
      "Power stations around 1,000 Wh ranked by price per watt-hour.",
      [x for x in pwr if 900 <= x["watt_hours"] <= 1300], "pwr",
      "<p>Around 1 kWh is the most popular size for camping, van trips and short power cuts. "
      "These are the models between 900 and 1,300 Wh, ranked by cost per watt-hour.</p>")

guide("best-value-2000wh-power-station",
      "Best value 2000Wh+ power station: cost per Wh compared",
      "Best value 2000Wh+ power station",
      "Large portable power stations of 2,000 Wh and up, ranked by price per watt-hour.",
      [x for x in pwr if x["watt_hours"] >= 2000], "pwr",
      "<p>Big power stations for home backup and longer off-grid stays. Every model of 2,000 Wh or more, ranked by cost per watt-hour.</p>")


HEAD = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | PricePerBuck</title><meta name="description" content="{desc}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@100..125,400..900&display=optional" rel="stylesheet">
<link rel="canonical" href="{canon}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="stylesheet" href="/style.css"></head><body>
<header><a class="logo" href="/"><img src="/logo.svg" width="28" height="28" alt="">PricePerBuck</a><nav><a href="/protein">Protein</a><a href="/batteries">Batteries</a><a href="/power">Power stations</a><a href="/guides">Guides</a><a href="/about">About</a></nav></header>
<main>"""
FOOT = """</main>
<footer><p>PricePerBuck may earn a commission from some links, at no extra cost to you.</p><p><a href="/privacy">Privacy</a></p></footer>
</body></html>"""


def related(cur):
    same = [g for g in GUIDES if g["kind"] == cur["kind"] and g["slug"] != cur["slug"]]
    return ('<h2>Related comparisons</h2><ul class="rel">' +
            "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in same) + "</ul>")


OUT.mkdir(exist_ok=True)
for g in GUIDES:
    items = g["items"]
    tool = "/batteries" if g["kind"] == "bat" else "/power"
    tool_name = "battery" if g["kind"] == "bat" else "power station"
    method = ("Cost per Wh = price ÷ (nominal voltage × amp-hours)." if g["kind"] == "bat"
              else "Cost per Wh = price ÷ rated battery capacity. Usable energy is lower than the rating.")
    body = (f'<h1>{e(g["h1"])}</h1>{g["intro"]}{pick_line(items)}{spread(items)}{g["extra"]}'
            f'<h2>Ranked by cost per watt-hour</h2>{table(items, bat_spec if g["kind"] == "bat" else pwr_spec)}'
            f'<p class="src">Prices checked {e(checked_dates(items))} on each brand\'s own site; Amazon and sale prices may differ, so check before you buy. '
            f'{method} Specs come from brand spec sheets; anything a brand doesn\'t publish is left out. '
            f'<a href="/about">How we calculate</a>.</p>'
            f'<p><a class="cta" href="{tool}">Open the {tool_name} comparison tool</a> to filter by size, features and your own prices.</p>'
            f'{related(g)}')
    page = HEAD.format(title=e(g["title"]), desc=e(g["desc"]), canon=f'{SITE}/guides/{g["slug"]}') + body + FOOT
    (OUT / f'{g["slug"]}.html').write_text(page)

idx = ('<h1>Cost per watt-hour guides</h1><p>Ranked comparisons built from the same data as our comparison tools.</p>'
       '<h2>LiFePO4 batteries</h2><ul class="rel">' +
       "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in GUIDES if g["kind"] == "bat") +
       '</ul><h2>Portable power stations</h2><ul class="rel">' +
       "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in GUIDES if g["kind"] == "pwr") + "</ul>")
(OUT / "index.html").write_text(HEAD.format(title="Cost per watt-hour guides", desc="Ranked cost-per-watt-hour comparisons of LiFePO4 batteries and portable power stations.",
                                            canon=f"{SITE}/guides") + idx + FOOT)

today = datetime.date.today().isoformat()
paths = ["", "protein", "batteries", "power", "guides"] + [f'guides/{g["slug"]}' for g in GUIDES] + ["about", "privacy"]
sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
sm += "".join(f"  <url><loc>{SITE}/{p}</loc><lastmod>{today}</lastmod></url>\n" for p in paths)
sm += "</urlset>\n"
(PUB / "sitemap.xml").write_text(sm)
print(f"{len(GUIDES)} guides written; sitemap has {len(paths)} URLs")
for g in GUIDES:
    print(f'  {len(g["items"]):2d} items  /guides/{g["slug"]}')
