"""Build the static parts of the site from public/*.json.

Run:  python3 build_guides.py

Writes:
  - public/protein.html, batteries.html, power.html: the ranked product list, "prices checked" line,
    structured data and head-to-head links between the <!--b:NAME--> ... <!--/b:NAME--> markers,
    so search engines see every product without running JavaScript. app.js then adds sorting and filters.
  - public/guides/*.html and public/guides/index.html
  - public/compare/*.html and public/compare/index.html ("X vs Y" pages built from the same data)
  - public/sitemap.xml, with each page's lastmod kept in lastmod.json (it only moves when the page changes)

Re-run after updating protein.json, batteries.json or power.json so every page matches the data.
"""
import json, html, pathlib, datetime, re, hashlib, statistics, itertools

ROOT = pathlib.Path(__file__).parent
PUB = ROOT / "public"
OUT = PUB / "guides"
CMP = PUB / "compare"
SITE = "https://priceperbuck.com"
TODAY = datetime.date.today()

# Good Buy: cost per unit at least GOOD_BELOW under the median of comparable products, with no catch in our data.
# The Catch: cost per unit at least CATCH_BELOW under that median (it looks like a bargain) and our data shows why.
GOOD_BELOW = 0.25
CATCH_BELOW = 0.15
MIN_GROUP = 4            # with fewer comparable products than this, compare with the whole section instead
STALE_DAYS = 21          # a price older than this is called out

e = html.escape
AVAIL = {"in": "In stock", "out": "Sold out", "preorder": "Pre-order"}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pid(x):
    """Stable product id. app.js builds the same id with the same rule."""
    return slug(f'{x["brand"]} {x["name"]}')


def money(v):
    return f"${v:,.2f}" if v % 1 else f"${v:,.0f}"


def plain_num(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def pdate(s):
    try:
        return datetime.datetime.strptime(s, "%d %b %Y").date()
    except (TypeError, ValueError):
        return None


def median(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


# ---------------------------------------------------------------- data

DATA = {k: json.loads((PUB / f"{k}.json").read_text()) for k in ("protein", "batteries", "power")}
KIND = {"protein": "pro", "batteries": "bat", "power": "pwr"}
SECTION = {"pro": "protein", "bat": "batteries", "pwr": "power"}
UNIT = {"pro": "g", "bat": "Wh", "pwr": "Wh"}
UNIT_WORD = {"pro": "gram of protein", "bat": "watt-hour", "pwr": "watt-hour"}
NOUN = {"pro": ("protein powder", "protein powders"), "bat": ("LiFePO4 battery", "LiFePO4 batteries"),
        "pwr": ("power station", "power stations")}

for sec, items in DATA.items():
    k = KIND[sec]
    for x in items:
        x["id"] = pid(x)
        x["kind"] = k
        if k == "pro":
            x["grams"] = x["protein_per_serving_g"] * x["servings"]
            x["pct"] = 100 * x["protein_per_serving_g"] / x["serving_g"]
            units = x["grams"]
        else:
            units = x["watt_hours"]
        x["per"] = x["price"] / units if x.get("price") else None
        if k == "pro":
            if x["per"] is not None:
                x["per_g"] = x["per"]
                x["per_25g"] = x["per"] * 25
        else:
            x["per_wh"] = x["per"]

bat = DATA["batteries"]
pwr = DATA["power"]
pro = [x for x in DATA["protein"] if x.get("price")]   # only priced protein can be ranked in guides

HIST_FILE = PUB / "price_history.json"
HIST = json.loads(HIST_FILE.read_text()) if HIST_FILE.exists() else {}


def low30(sec, x):
    """Only shown once weekly checks span at least 3 weeks, so it means something."""
    h = HIST.get(f'{sec}:{x["brand"]}:{x["name"]}')
    if not h or len(h) < 2:
        return None
    d = datetime.date.fromisoformat
    cutoff = TODAY - datetime.timedelta(days=30)
    recent = [(d(a), v) for a, v in h if d(a) >= cutoff]
    if not recent or (d(h[-1][0]) - recent[0][0]).days < 21:
        return None
    return min(v for _, v in recent)


# ---------------------------------------------------------------- Good Buy and The Catch

def group_of(x):
    k = x["kind"]
    if k == "pro":
        return x["type"], f'{x["type"].lower()} protein powders'
    if k == "bat":
        return str(x["voltage"]), f'{x["voltage"]}V batteries'
    if x["watt_hours"] < 500:
        return "small", "power stations under 500 Wh"
    if x["watt_hours"] < 1500:
        return "mid", "power stations from 500 to 1,499 Wh"
    return "large", "power stations of 1,500 Wh and up"


def peers(x, section_items):
    """Comparable priced products: same protein type, battery voltage or power station size band."""
    priced = [y for y in section_items if y["per"] is not None]
    gkey, glabel = group_of(x)
    group = [y for y in priced if group_of(y)[0] == gkey]
    if len(group) < MIN_GROUP:
        group, glabel = priced, NOUN[x["kind"]][1]
    return group, glabel


def catches_of(x, group):
    """Concrete reasons, from our own data, that a low price is not what it seems. Nothing here is guessed."""
    k = x["kind"]
    out = []
    if k == "pro":
        mp = median(y["pct"] for y in group)
        if mp and x["pct"] < mp - 8:
            out.append(f'Only {x["pct"]:.0f}% protein by weight against a typical {mp:.0f}% here, so more of each scoop is filler.')
    if k == "bat":
        if not x.get("bms_a"):
            out.append("The brand doesn't publish a continuous amp (BMS) rating, so you can't tell how much load it handles.")
        cold = [y for y in group if y.get("heated") or y.get("low_temp_cutoff")]
        if not x.get("heated") and not x.get("low_temp_cutoff") and len(cold) > len(group) / 2:
            out.append(f"No low-temperature charge protection is listed, while {len(cold)} of the {len(group)} similar batteries have it. "
                       "Charging LiFePO4 below freezing can damage it.")
    if k == "pwr":
        chem = x.get("chemistry")
        if not chem:
            out.append("The cell chemistry isn't stated. LiFePO4 usually lasts far more charge cycles than NMC, so you may be paying for a shorter life.")
        elif chem != "LiFePO4":
            out.append(f"{chem} cells, not LiFePO4. {chem} is usually rated for far fewer charge cycles, so it wears out sooner.")
        if "+" in x["name"]:
            out.append("The price is for a bundle (main unit plus extra battery), not the unit on its own.")
    if k in ("bat", "pwr"):
        ws = median(y.get("warranty_years") for y in group)
        if not x.get("warranty_years"):
            out.append("No warranty length is published.")
        elif ws and x["warranty_years"] < ws:
            out.append(f'{x["warranty_years"]}-year warranty, shorter than the {ws:g} years that is typical here.')
    av = x.get("availability")
    if av == "out" or "out of stock" in (x.get("note") or "").lower():
        out.append("It was sold out when we checked, so you may not get it at this price.")
    elif av == "preorder":
        out.append("It's on pre-order, so you pay now and wait for it.")
    if "amazon." in x.get("url", ""):
        out.append("This link goes to Amazon, where the seller can be a third party and the price can change.")
    d = pdate(x.get("price_date"))
    if d and (TODAY - d).days > STALE_DAYS:
        out.append(f'The price was last checked {x["price_date"]}, so it may have gone up since.')
    return out


def deal_for(x, section_items):
    """Good Buy: well below similar products and nothing in our data takes away from it.
    The Catch: priced like a bargain, but our data shows why it's cheaper."""
    if x["per"] is None:
        return None
    group, glabel = peers(x, section_items)
    med = median(y["per"] for y in group)
    if not med:
        return None
    below = 1 - x["per"] / med
    if below < CATCH_BELOW:
        return None
    pct = round(100 * below)
    u = UNIT[x["kind"]]
    fact = f'${x["per"]:.3f}/{u} is {pct}% below the median of the {glabel} we track (${med:.3f}/{u}).'
    reasons = catches_of(x, group)
    if reasons:
        return {"type": "catch", "id": x["id"], "pct": pct, "anchor": f'catch-{x["id"]}', "label": "The Catch",
                "summary": f"The Catch: {pct}% cheaper than similar, and here's why",
                "lines": [fact], "reasons": reasons,
                "share_text": f"Looks {pct}% cheaper than similar products, but here's the catch: {reasons[0]}"}
    if below < GOOD_BELOW:
        return None
    lines = [fact, "Nothing in our data takes away from it, so this is real value against similar products."]
    if x["kind"] == "pro":
        med_price = median(y["price"] for y in group)
        if med_price and x["price"] > 1.3 * med_price:
            lines.append(f'Part of the saving comes from buying big: it is {money(x["price"])} up front for a '
                         f'{plain_num(round(x["size_g"] / 453.6, 1))} lb tub.')
    return {"type": "good", "id": x["id"], "pct": pct, "anchor": f'good-{x["id"]}', "label": "Good Buy",
            "summary": f"Good Buy: {pct}% below similar products", "lines": lines,
            "share_text": f"Good Buy: {fact}"}


DEAL = {}
for sec, items in DATA.items():
    for x in items:
        d = deal_for(x, items)
        if d:
            x["deal"] = d
            DEAL.setdefault(sec, {})[x["id"]] = d


def pd_link(x):
    """Internal link to the product's own page, beside the store link, so every list passes link value to product pages."""
    if x.get("per") is None:
        return ""
    return f'<a class="pd" href="/products/{x["id"]}">Price details</a>'


def deal_link(x):
    d = x.get("deal")
    if not d:
        return ""
    return f'<a class="badge {d["type"]}" href="/{SECTION[x["kind"]]}#{d["anchor"]}">{d["label"]}</a>'


def deal_body(d):
    out = "".join(f"<p>{e(l)}</p>" for l in d["lines"])
    if d["type"] == "catch":
        out += "<p><b>This price looks too good. Here's the catch:</b></p><ul>" + "".join(f"<li>{e(r)}</li>" for r in d["reasons"]) + "</ul>"
    return out


def deal_share(sec, x, d):
    name = f'{x["brand"]} {x["name"]}'
    label = "Share this Good Buy" if d["type"] == "good" else "Share the catch"
    return share_btn(f'/{sec}#{d["anchor"]}', f'{d["label"]}: {name}', d["share_text"], label)


def share_btn(path, title, text="", label="Share", cls="share"):
    t = f' data-text="{e(text)}"' if text else ""
    return (f'<button type="button" class="{cls}" data-share="{e(path)}" data-title="{e(title)}"{t} aria-haspopup="menu">'
            f'<span class="lbl">{e(label)}</span></button>')


def row_share(path, x):
    """Share button for one product row on a guide or compare page, linking straight to that row."""
    if not path:
        return ""
    return share_btn(f'{path}#p-{x["id"]}', f'{x["brand"]} {x["name"]}', label="Share", cls="share sm")


def share_row(path, title):
    return f'<p class="share-row">{share_btn(path, title, label="Share this page")}</p>'


# ---------------------------------------------------------------- guide helpers

def checked_dates(items):
    return ", ".join(sorted({x.get("price_date", "") for x in items if x.get("price_date")}))


def latest_date(items):
    ds = [pdate(x.get("price_date")) for x in items]
    ds = [d for d in ds if d]
    return max(ds) if ds else TODAY


def month_of(items):
    return latest_date(items).strftime("%b %Y")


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
        bits.append(f'{x["output_watts"]:,}W output' + (f' ({x["surge_watts"]:,}W surge)' if x.get("surge_watts") else ''))
    if x.get("chemistry"):
        bits.append(x["chemistry"])
    if x.get("weight_lb"):
        bits.append(f'{x["weight_lb"]:g} lb')
    if x.get("warranty_years"):
        bits.append(f'{x["warranty_years"]}-yr warranty')
    return ", ".join(bits)


def store_of(x):
    return x.get("price_source") or x["brand"]


def buy_text(x):
    """Label for the store button: BUY when it can be bought, honest wording when it can't."""
    av = x.get("availability", "in")
    st = store_of(x)
    if av == "out" or "out of stock" in (x.get("note") or "").lower():
        return f"Check stock at {st}"
    return f"BUY at {st}"


def also_text(o):
    return f'Buy on {o["store"]}'


def buy_btn(x):
    return (f'<a class="btn sm tb" href="{e(x["url"])}" rel="nofollow sponsored noopener" target="_blank">'
            f'{e(buy_text(x))}</a>') if x.get("url") else ""


def table(items, spec, path=None):
    rows = []
    for i, x in enumerate(ranked(items), 1):
        av = AVAIL.get(x.get("availability"), "")
        note = f' ({e(x["note"])})' if x.get("note") and x["note"] not in ("Pre-order", "Sold out at check") else ""
        rows.append(
            f'<tr id="p-{x["id"]}"><td>{i}</td><td><a href="{e(x["url"])}" rel="nofollow sponsored">{e(x["brand"])} {e(x["name"])}</a>'
            f'<small>{e(spec(x))}</small>{buy_btn(x)}{pd_link(x)}{deal_link(x)}{row_share(path, x)}</td><td>{x["watt_hours"]:,.0f}</td><td>{money(x["price"])}{note}</td>'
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


def guide(slug_, title, h1, desc, items, kind, intro, extra="", q1=None, qa=None):
    GUIDES.append(dict(slug=slug_, title=title, h1=h1, desc=desc, items=items, kind=kind, intro=intro, extra=extra, q1=q1, qa=qa or []))


def brand_summary_pro(items):
    by = {}
    for x in items:
        by.setdefault(x["brand"], []).append(x)
    rows = []
    for b, xs in sorted(by.items(), key=lambda kv: min(x["per_g"] for x in kv[1])):
        lo = min(xs, key=lambda x: x["per_g"])
        avg = sum(x["per_g"] for x in xs) / len(xs)
        rows.append(f'<tr><td>{e(b)}</td><td>{len(xs)}</td><td>${lo["per_g"]:.3f} <small>{e(lo["name"])}</small></td>'
                    f'<td>${avg:.3f}</td></tr>')
    return ('<h2>By brand</h2><div class="tbl"><table><thead><tr><th>Brand</th><th>Products</th><th>Lowest $/g</th>'
            '<th>Average $/g</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")


def pro_table(items, path=None):
    rows = []
    for i, x in enumerate(sorted(items, key=lambda x: x["per_g"]), 1):
        spec = f'{x["type"]}, {x["protein_per_serving_g"]} g protein per {x["serving_g"]} g scoop ({x["pct"]:.0f}%), {x["servings"]} servings'
        rows.append(
            f'<tr id="p-{x["id"]}"><td>{i}</td><td><a href="{e(x["url"])}" rel="nofollow sponsored">{e(x["brand"])} {e(x["name"])}</a>'
            f'<small>{e(spec)}</small>{buy_btn(x)}{pd_link(x)}{deal_link(x)}{row_share(path, x)}</td><td>{x["grams"]:,}</td><td>{money(x["price"])}</td>'
            f'<td><b>${x["per_g"]:.3f}</b></td><td>${x["per_25g"]:.2f}</td></tr>')
    return ('<div class="tbl"><table><thead><tr><th>#</th><th>Product</th><th>Protein (g)</th><th>Price</th>'
            '<th>$/g</th><th>Per 25 g</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")


def pro_pick(items):
    if not items:
        return ""
    r = sorted(items, key=lambda x: x["per_g"])
    lo, hi = r[0], r[-1]
    out = (f'<p class="pick">Lowest cost per gram of protein: <b>{e(lo["brand"])} {e(lo["name"])}</b> at '
           f'<b>${lo["per_g"]:.3f}/g</b>, about ${lo["per_25g"]:.2f} for a 25 g serving of protein.</p>')
    if len(r) > 1:
        out += (f'<p>Across these products, one gram of protein costs from <b>${lo["per_g"]:.3f}</b> to <b>${hi["per_g"]:.3f}</b> '
                f'({e(hi["brand"])} {e(hi["name"])}), so the priciest is {hi["per_g"] / lo["per_g"]:.1f}× the cheapest for the same protein.</p>')
    return out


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

guide("best-value-12v-200ah-lifepo4-battery",
      "Best value 12V 200Ah LiFePO4 battery (150Ah and up): cost per Wh",
      "Best value 12V 200Ah LiFePO4 battery",
      "Large 12V LiFePO4 batteries of 150Ah and up, ranked by price per watt-hour.",
      [x for x in bat if x["voltage"] == 12 and x["amp_hours"] >= 150], "bat",
      "<p>One big 12V battery is often simpler than two 100Ah units in parallel. These are the 12V models of 150Ah "
      "and more that we track, ranked by what one watt-hour of storage costs.</p>")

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
      "Cheapest self-heating and cold-weather LiFePO4 batteries",
      "Cheapest self-heating and cold-weather LiFePO4 batteries",
      "Self-heating LiFePO4 batteries and ones with low-temperature charge protection, ranked by price per watt-hour.",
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


# ---- protein guides ----
guide("cheapest-protein-powder-per-gram",
      "Cheapest protein powder per gram of protein (ranked)",
      "Cheapest protein powder per gram of protein",
      "Whey, casein, egg, beef and vegan protein powders ranked by what one gram of protein actually costs.",
      pro, "pro",
      "<p>Tub prices don't compare: sizes, scoop weights and protein per scoop all differ. "
      "This ranks every powder we track by price divided by total grams of protein in the tub.</p>")

guide("cheapest-whey-protein-per-gram",
      "Cheapest whey protein per gram: isolate vs concentrate",
      "Cheapest whey protein per gram",
      "Whey isolate and whey concentrate powders ranked by cost per gram of protein.",
      [x for x in pro if x["type"] in ("Isolate", "Concentrate")], "pro",
      "<p>Isolate is filtered further than concentrate, so it carries more protein per scoop and usually costs more per tub. "
      "This ranks both on the same scale: cost per gram of protein.</p>")

guide("cheapest-vegan-protein-powder-per-gram",
      "Cheapest vegan protein powder per gram (pea and plant blends)",
      "Cheapest vegan protein powder per gram",
      "Pea and plant-based protein powders ranked by cost per gram of protein.",
      [x for x in pro if x["type"] == "Vegan"], "pro",
      "<p>Plant proteins range from plain pea isolate to organic multi-source blends. "
      "Here they are ranked by what one gram of protein costs.</p>")

guide("naked-nutrition-vs-optimum-nutrition-vs-transparent-labs",
      "Naked Nutrition vs Optimum Nutrition vs Transparent Labs: cost per gram",
      "Naked Nutrition vs Optimum Nutrition vs Transparent Labs",
      "Three popular protein brands compared on price per gram of protein, product by product.",
      [x for x in pro if x["brand"] in ("Naked Nutrition", "Optimum Nutrition", "Transparent Labs")], "pro",
      "<p>Each brand's cheapest and average cost per gram of protein, then every product ranked together.</p>",
      brand_summary_pro([x for x in pro if x["brand"] in ("Naked Nutrition", "Optimum Nutrition", "Transparent Labs")]))

guide("cheapest-whey-isolate-per-gram",
      "Cheapest whey protein isolate per gram of protein",
      "Cheapest whey protein isolate per gram",
      "Whey protein isolate powders ranked by what one gram of protein actually costs.",
      [x for x in pro if x["type"] == "Isolate"], "pro",
      "<p>Whey isolate is filtered to remove most of the fat and lactose, so it usually costs more per tub than concentrate. "
      "These are the isolates we track, ranked by cost per gram of protein rather than by tub price.</p>")

guide("cheapest-casein-protein-per-gram",
      "Cheapest casein protein powder per gram of protein",
      "Cheapest casein protein powder per gram",
      "Casein protein powders ranked by cost per gram of protein.",
      [x for x in pro if x["type"] == "Casein"], "pro",
      "<p>Casein digests slowly, which is why many people take it before bed. "
      "Here is every casein powder we track, ranked by what one gram of protein costs.</p>")

guide("cheapest-pea-protein-powder-per-gram",
      "Cheapest pea protein powder per gram of protein",
      "Cheapest pea protein powder per gram",
      "Pea protein powders ranked by cost per gram of protein.",
      [x for x in pro if x["type"] == "Vegan" and "pea" in x["name"].lower()], "pro",
      "<p>Pea protein is the most common single-source vegan protein. "
      "These are the pea powders we track, plain and flavored, ranked by cost per gram of protein.</p>")

guide("cheapest-unflavored-protein-powder-per-gram",
      "Cheapest unflavored protein powder per gram of protein",
      "Cheapest unflavored protein powder per gram",
      "Unflavored whey, pea, beef and other protein powders ranked by cost per gram of protein.",
      [x for x in pro if "unflavored" in x["name"].lower()], "pro",
      "<p>Unflavored powders have no sweeteners or flavoring, so they mix into cooking and smoothies. "
      "These are the unflavored powders we track, ranked by what one gram of protein costs.</p>")

# ---- more battery and power station guides ----
guide("cheapest-bluetooth-lifepo4-battery",
      "Cheapest Bluetooth LiFePO4 battery per watt-hour",
      "Cheapest Bluetooth LiFePO4 battery",
      "LiFePO4 batteries with a Bluetooth app, ranked by price per watt-hour.",
      [x for x in bat if x.get("bluetooth")], "bat",
      "<p>A Bluetooth battery shows its charge, current and cell temperatures in a phone app, without a separate battery monitor. "
      "These are the Bluetooth LiFePO4 batteries we track, ranked by cost per watt-hour.</p>")

guide("best-value-12v-lifepo4-battery",
      "Best value 12V LiFePO4 battery, all sizes: cost per Wh",
      "Best value 12V LiFePO4 battery (all sizes)",
      "Every 12V LiFePO4 battery we track, from 50Ah to over 300Ah, ranked by price per watt-hour.",
      [x for x in bat if x["voltage"] == 12], "bat",
      "<p>12V is the standard for RVs, vans, boats and trolling motors. Larger 12V batteries usually cost less per watt-hour, "
      "so this ranks every size together on price divided by watt-hours.</p>")

guide("best-value-lifepo4-power-station",
      "Best value LiFePO4 power station: cost per Wh compared",
      "Best value LiFePO4 power station",
      "Portable power stations with LiFePO4 cells, ranked by price per watt-hour.",
      [x for x in pwr if x.get("chemistry") == "LiFePO4"], "pwr",
      "<p>LiFePO4 power stations last thousands more charge cycles than older NMC models. "
      "These are the models whose brand lists LiFePO4 cells, ranked by cost per watt-hour.</p>")

guide("best-value-small-power-station",
      "Best value small power station under 600Wh for camping",
      "Best value small power station (under 600Wh)",
      "Small portable power stations under 600 Wh ranked by price per watt-hour.",
      [x for x in pwr if x["watt_hours"] < 600], "pwr",
      "<p>Small power stations charge phones, laptops, lights and fans on a camping trip, and many weigh under 10 lb. "
      "These are the models under 600 Wh, ranked by cost per watt-hour.</p>")

guide("best-value-power-station-under-1000",
      "Best value power station under $1,000 (cost per Wh)",
      "Best value power station under $1,000",
      "Portable power stations priced at $1,000 or less, ranked by price per watt-hour.",
      [x for x in pwr if x["price"] <= 1000], "pwr",
      "<p>Every power station we track at $1,000 or less, ranked by how much battery you get per dollar.</p>")

guide("best-value-3000wh-power-station",
      "Best value 3000Wh+ power station for home backup: cost per Wh",
      "Best value 3000Wh+ power station",
      "Home backup power stations of 3,000 Wh and up, ranked by price per watt-hour.",
      [x for x in pwr if x["watt_hours"] >= 3000], "pwr",
      "<p>3 kWh and up is where power stations start to run a fridge and a few circuits through a power cut. "
      "These are the models of 3,000 Wh or more, ranked by cost per watt-hour.</p>")


# ---- everyday price searches: "cheapest lithium battery", "power station price", "inverter price per watt" ----
def _name(x):
    return f'{x["brand"]} {x["name"]}'


def _size(x):
    return f'{x["grams"]:,} g protein' if x["kind"] == "pro" else f'{x["watt_hours"]:,.0f} Wh'


def _per(x):
    return f'${x["per"]:.3f}/g' if x["kind"] == "pro" else f'${x["per"]:.3f}/Wh'


def sticker_table(items, title, n=12):
    """Lowest sticker prices first, because that is what most people mean by 'cheapest'."""
    r = sorted([x for x in items if x.get("price")], key=lambda x: (x.get("availability", "in") != "in", x["price"]))[:n]
    rows = "".join(
        f'<tr><td>{i}</td><td><a href="/products/{x["id"]}">{e(_name(x))}</a><small>{e(_size(x))}</small></td>'
        f'<td><b>{money(x["price"])}</b></td><td>{_per(x)}</td><td>{e(x.get("price_source") or x["brand"])}</td>'
        f'<td><a class="btn" href="{e(x["url"])}" rel="nofollow sponsored noopener" target="_blank">{"BUY" if buy_text(x).startswith("BUY") else e(buy_text(x).split(" at ")[0])}</a></td></tr>'
        for i, x in enumerate(r, 1))
    return (f'<h2>{e(title)}</h2><div class="tbl"><table><thead><tr><th>#</th><th>Product</th><th>Price</th>'
            '<th>Per unit</th><th>Sold by</th><th></th></tr></thead><tbody>' + rows + "</tbody></table></div>")


def price_bands(items, keyf, label):
    """Price range for each size, e.g. '12V 100Ah: $259.99 to $949.00 (6 models)'."""
    by = {}
    for x in items:
        if x.get("price"):
            by.setdefault(keyf(x), []).append(x)
    rows = []
    for k, xs in sorted(by.items(), key=lambda kv: min(x["price"] for x in kv[1])):
        lo, hi = min(xs, key=lambda x: x["price"]), max(xs, key=lambda x: x["price"])
        span = money(lo["price"]) if lo is hi else f'{money(lo["price"])} to {money(hi["price"])}'
        rows.append(f'<tr><td>{e(k)}</td><td>{span}</td><td>{len(xs)}</td>'
                    f'<td><a href="/products/{lo["id"]}">{e(_name(lo))}</a></td></tr>')
    return (f'<h2>{e(label)}</h2><div class="tbl"><table><thead><tr><th>Size</th><th>Price range</th><th>Models</th>'
            '<th>Cheapest</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")


def watt_table(items, n=15):
    """Power stations by price per watt of AC inverter output."""
    r = sorted([x for x in items if x.get("price") and x.get("output_watts")], key=lambda x: x["price"] / x["output_watts"])[:n]
    rows = "".join(
        f'<tr><td>{i}</td><td><a href="/products/{x["id"]}">{e(_name(x))}</a><small>{x["watt_hours"]:,.0f} Wh battery</small></td>'
        f'<td>{x["output_watts"]:,}W</td><td>{money(x["price"])}</td><td><b>${x["price"] / x["output_watts"]:.2f}/W</b></td>'
        f'<td><a class="btn" href="{e(x["url"])}" rel="nofollow sponsored noopener" target="_blank">{"BUY" if buy_text(x).startswith("BUY") else e(buy_text(x).split(" at ")[0])}</a></td></tr>'
        for i, x in enumerate(r, 1))
    return ('<h2>Cheapest per watt of inverter output</h2><div class="tbl"><table><thead><tr><th>#</th><th>Power station</th>'
            '<th>AC output</th><th>Price</th><th>$/W</th><th></th></tr></thead><tbody>' + rows + "</tbody></table></div>")


def _cheapest(items):
    r = sorted([x for x in items if x.get("price") and x.get("availability", "in") == "in"] or
               [x for x in items if x.get("price")], key=lambda x: x["price"])
    return r[0] if r else None


def _bat_size(x):
    return f'{x["voltage"]}V {x["amp_hours"]:g}Ah'


def _pwr_size(x):
    w = x["watt_hours"]
    return ("Under 500 Wh" if w < 500 else "500 to 999 Wh" if w < 1000 else "1,000 to 1,999 Wh" if w < 2000
            else "2,000 to 2,999 Wh" if w < 3000 else "3,000 Wh and up")


lo_b, lo_p, lo_pr = _cheapest(bat), _cheapest(pwr), _cheapest(pro)


def light_table(items, n=12):
    """Power stations by watt-hours per pound, for carrying."""
    r = sorted([x for x in items if x.get("weight_lb") and x.get("price")], key=lambda x: -x["watt_hours"] / x["weight_lb"])[:n]
    rows = "".join(
        f'<tr><td>{i}</td><td><a href="/products/{x["id"]}">{e(_name(x))}</a></td><td>{x["watt_hours"]:,.0f} Wh</td>'
        f'<td>{x["weight_lb"]:g} lb</td><td><b>{x["watt_hours"] / x["weight_lb"]:.0f} Wh/lb</b></td><td>{money(x["price"])}</td></tr>'
        for i, x in enumerate(r, 1))
    return ('<h2>Most capacity per pound</h2><div class="tbl"><table><thead><tr><th>#</th><th>Power station</th><th>Battery</th>'
            '<th>Weight</th><th>Wh per lb</th><th>Price</th></tr></thead><tbody>' + rows + "</tbody></table></div>")


def _range_qa(items, what):
    lo, hi = min(items, key=lambda x: x["price"]), max(items, key=lambda x: x["price"])
    return [(f"How much does {what} cost?",
             f"In our {month_of(items)} check, prices run from {money(lo['price'])} ({_name(lo)}) to "
             f"{money(hi['price'])} ({_name(hi)}), on each brand's own site.")]


# ---- use-case pages: what people search when they know the job, not the spec ----
rv = [x for x in bat if x["voltage"] == 12 and x["amp_hours"] >= 100]
if len(rv) >= 3:
    guide("best-value-rv-lithium-battery",
          "Best value RV lithium battery: 12V LiFePO4 100Ah and up compared",
          "Best value RV lithium battery",
          "12V lithium (LiFePO4) batteries of 100Ah and up for RV and camper house banks, ranked by price per watt-hour.",
          rv, "bat",
          "<p>Most RV and camper house banks run at 12V, so these are the 12V lithium batteries of 100Ah and more that we track. "
          "Check that your converter or charger has a lithium (LiFePO4) charge setting before you switch from lead-acid.</p>",
          price_bands(rv, _bat_size, "Price by size"),
          q1="Which RV lithium battery is the best value per watt-hour?",
          qa=_range_qa(rv, "a 12V RV lithium battery"))

troll = [x for x in bat if x["voltage"] in (12, 24, 36)]
if any(x["voltage"] == 36 for x in troll):
    guide("trolling-motor-lithium-battery",
          "Trolling motor lithium battery prices: 12V, 24V and 36V compared",
          "Trolling motor lithium battery prices",
          "12V, 24V and 36V lithium (LiFePO4) batteries for trolling motors, by price and by price per watt-hour.",
          troll, "bat",
          "<p>Trolling motors run at 12V, 24V or 36V, so start with your motor's voltage. One battery at the right voltage "
          "saves wiring smaller ones in series. Here is what each voltage costs, then every option ranked "
          "by cost per watt-hour.</p>",
          price_bands(troll, lambda x: f'{x["voltage"]}V', "Price by voltage"),
          q1="Which trolling motor lithium battery is the best value per watt-hour?",
          qa=_range_qa(troll, "a lithium trolling motor battery"))

solar = [x for x in bat if x["voltage"] in (24, 48)]
if len(solar) >= 3:
    guide("solar-battery-prices",
          "Solar battery prices: 24V and 48V lithium batteries for solar storage",
          "Solar battery prices",
          "What 24V and 48V lithium (LiFePO4) batteries for solar systems cost, by size and by price per watt-hour.",
          solar, "bat",
          "<p>Most off-grid and backup solar systems above a few hundred watts run at 24V or 48V, so these are the batteries "
          "at those voltages we track. Price ranges by size first, then every model ranked by cost per watt-hour.</p>",
          price_bands(solar, _bat_size, "Price by size"),
          q1="Which solar battery is the best value per watt-hour?",
          qa=_range_qa(solar, "a 24V or 48V solar battery"))

camp = [x for x in pwr if x["watt_hours"] <= 1100]
if len(camp) >= 4:
    guide("best-value-camping-power-station",
          "Best value power station for camping: light and cheap per Wh",
          "Best value power station for camping",
          "Portable power stations up to about 1,100 Wh for camping, ranked by price per watt-hour, with the most capacity per pound.",
          camp, "pwr",
          "<p>For camping you carry it, so size and weight matter as much as price. These are the power stations up to about 1,100 Wh "
          "we track: first the most capacity per pound, then every model ranked by cost per watt-hour.</p>",
          light_table(camp),
          q1="Which camping power station is the best value per watt-hour?",
          qa=_range_qa(camp, "a camping power station"))

fridge = [x for x in pwr if x.get("output_watts", 0) >= 1000 and x["watt_hours"] >= 1000]
if len(fridge) >= 4:
    guide("power-station-for-fridge",
          "Power station to run a fridge: 1,000W+ models compared by price",
          "Power station to run a fridge",
          "Power stations with at least 1,000 W of AC output and 1,000 Wh of battery, ranked by price per watt-hour and per inverter watt.",
          fridge, "pwr",
          "<p>A fridge needs a steady few hundred watts and a short surge when its compressor starts, so check the running and "
          "starting watts on your fridge's label. These power stations all have at least 1,000 W of AC output and 1,000 Wh of battery; "
          "compare that with your fridge's label before you buy. Ranked by price per inverter watt, then by cost per watt-hour.</p>",
          watt_table(fridge),
          q1="Which power station for a fridge is the best value per watt-hour?",
          qa=_range_qa(fridge, "a power station that can run a fridge"))

guide("cheapest-lithium-battery",
      "Cheapest lithium battery: where to buy for less (12V, 24V, 48V)",
      "Cheapest lithium battery",
      "Where to find the cheapest lithium (LiFePO4) battery right now, by lowest price and by price per watt-hour.",
      bat, "bat",
      f"<p>Looking for the cheapest lithium battery? The lowest price we found is the <b>{e(_name(lo_b))}</b> at "
      f"<b>{money(lo_b['price'])}</b> from {e(lo_b.get('price_source') or lo_b['brand'])}. "
      "Below are the lowest sticker prices first, then every battery ranked by what one watt-hour of storage costs, "
      "which is the fairer way to compare a 50Ah battery with a 200Ah one.</p>",
      sticker_table(bat, "Lowest prices right now"),
      q1="Which lithium battery is the best value right now?",
      qa=[("Where can I find the cheapest lithium battery?", f"The lowest price we found is the {_name(lo_b)} at {money(lo_b['price'])} from {lo_b.get('price_source') or lo_b['brand']}, checked {lo_b['price_date']}.")])

guide("lithium-battery-prices",
      "Lithium battery prices: 12V, 24V, 36V and 48V LiFePO4 price list",
      "Lithium battery prices",
      f"What {', '.join(f'{v}V' for v in sorted({x['voltage'] for x in bat}))} lithium (LiFePO4) batteries cost by size, from {min(x['amp_hours'] for x in bat):g}Ah to {max(x['amp_hours'] for x in bat):g}Ah, checked on each brand's site.",
      bat, "bat",
      "<p>How much does a lithium battery cost? It depends mostly on size. Here is the price range for each "
      "voltage and capacity we track, then every model ranked by cost per watt-hour.</p>",
      price_bands(bat, _bat_size, "Price by size"),
      q1="Which lithium battery is the best value per watt-hour?",
      qa=[("How much does a lithium battery cost?", f"In our {month_of(bat)} check, prices run from {money(min(x['price'] for x in bat))} ({_name(min(bat, key=lambda x: x['price']))}) to {money(max(x['price'] for x in bat))} ({_name(max(bat, key=lambda x: x['price']))}), on each brand's own site.")])

b100 = [x for x in bat if x["amp_hours"] == 100 and x["voltage"] == 12]
if b100:
    guide("100ah-lithium-battery-price",
          "100Ah lithium battery price: every 12V 100Ah LiFePO4 compared",
          "100Ah lithium battery price",
          f"What a 12V 100Ah lithium battery costs from {', '.join(sorted({x['brand'] for x in b100}))}, cheapest first.",
          b100, "bat",
          f"<p>A 12V 100Ah lithium battery costs from <b>{money(min(x['price'] for x in b100))}</b> to "
          f"<b>{money(max(x['price'] for x in b100))}</b> in our latest check. They all store 1,280 Wh, "
          "so the differences are the BMS, cold-weather protection, Bluetooth and warranty.</p>",
          sticker_table(b100, "Cheapest 100Ah first"),
          q1="Which 100Ah lithium battery is the best value?")

b24_100 = [x for x in bat if x["voltage"] == 24 and x["amp_hours"] == 100]
if len(b24_100) >= 4:
    guide("24v-100ah-lithium-battery-price",
          "24V 100Ah lithium battery price: every model compared",
          "24V 100Ah lithium battery price",
          f"What a 24V 100Ah LiFePO4 battery costs from {', '.join(sorted({x['brand'] for x in b24_100}))}, cheapest first.",
          b24_100, "bat",
          f"<p>A 24V 100Ah lithium battery stores 2,560 Wh and costs from <b>{money(min(x['price'] for x in b24_100))}</b> to "
          f"<b>{money(max(x['price'] for x in b24_100))}</b> in our latest check. They store the same energy, "
          "so the differences are the BMS rating, cold-weather protection, Bluetooth and warranty.</p>",
          sticker_table(b24_100, "Cheapest 24V 100Ah first"),
          q1="Which 24V 100Ah lithium battery is the best value?",
          qa=_range_qa(b24_100, "a 24V 100Ah lithium battery"))

guide("cheapest-portable-power-station",
      "Cheapest portable power station (lowest prices, by size)",
      "Cheapest portable power station",
      "The cheapest portable power stations from EcoFlow, Bluetti, Jackery and Anker, by lowest price and by price per watt-hour.",
      pwr, "pwr",
      f"<p>The cheapest power station we track right now is the <b>{e(_name(lo_p))}</b> at <b>{money(lo_p['price'])}</b>. "
      "Small units are cheap to buy but cost more per watt-hour, so both views are below.</p>",
      sticker_table(pwr, "Lowest prices right now"),
      q1="Which portable power station is the best value right now?",
      qa=[("Where can I find the cheapest portable power station?", f"The lowest price we found is the {_name(lo_p)} at {money(lo_p['price'])} from {lo_p.get('price_source') or lo_p['brand']}, checked {lo_p['price_date']}.")])

guide("power-station-prices",
      "Portable power station prices: what each size costs",
      "Portable power station prices",
      "What portable power stations cost by size, from under 500 Wh to 3,000 Wh and up, checked on each brand's site.",
      pwr, "pwr",
      "<p>How much is a portable power station? Here is the price range for each size band, "
      "then every model ranked by cost per watt-hour.</p>",
      price_bands(pwr, _pwr_size, "Price by size"),
      q1="Which portable power station is the best value per watt-hour?",
      qa=[("How much does a portable power station cost?", f"In our {month_of(pwr)} check, prices run from {money(min(x['price'] for x in pwr))} ({_name(min(pwr, key=lambda x: x['price']))}) to {money(max(x['price'] for x in pwr))} ({_name(max(pwr, key=lambda x: x['price']))}), on each brand's own site.")])

guide("solar-generator-prices",
      "Solar generator prices: cheapest portable solar generators compared",
      "Solar generator prices",
      "Solar generators (portable power stations) from EcoFlow, Bluetti, Jackery and Anker, cheapest first and per watt-hour.",
      pwr, "pwr",
      "<p>A solar generator is a portable power station with a battery, an inverter and a solar charge input. "
      "These are the prices for the units on their own; solar panels are extra.</p>",
      sticker_table(pwr, "Cheapest solar generators"),
      q1="Which solar generator is the best value per watt-hour?",
      qa=[("How much does a solar generator cost?", f"In our {month_of(pwr)} check, prices run from {money(min(x['price'] for x in pwr))} ({_name(min(pwr, key=lambda x: x['price']))}) to {money(max(x['price'] for x in pwr))} ({_name(max(pwr, key=lambda x: x['price']))}), on each brand's own site.")])

guide("inverter-price-per-watt",
      "Inverter price per watt: cheapest power stations by AC output",
      "Inverter price per watt",
      f"Portable power stations ranked by price per watt of built-in AC inverter output, from {min(x['output_watts'] for x in pwr if x.get('output_watts')):,}W to {max(x['output_watts'] for x in pwr if x.get('output_watts')):,}W.",
      [x for x in pwr if x.get("output_watts")], "pwr",
      "<p>Need to run a fridge, a kettle or power tools? What matters is the inverter's AC output in watts. "
      "Every power station here has a built-in inverter; this ranks them by what each watt of continuous output costs, "
      "then by battery size.</p>",
      watt_table(pwr),
      q1="Which power station has the lowest cost per watt-hour?")

guide("cheapest-protein-powder",
      "Cheapest protein powder: lowest price per tub and per gram",
      "Cheapest protein powder",
      "Where to find the cheapest protein powder: lowest tub prices, then every powder ranked by real cost per gram of protein.",
      pro, "pro",
      f"<p>The cheapest tub we track is <b>{e(_name(lo_pr))}</b> at <b>{money(lo_pr['price'])}</b>. "
      "A cheap tub isn't always cheap protein, so the main ranking is cost per gram of protein.</p>",
      sticker_table(pro, "Lowest tub prices"),
      q1="Which protein powder is the cheapest per gram of protein?",
      qa=[("Where can I find the cheapest protein powder?", f"The lowest price we found is the {_name(lo_pr)} at {money(lo_pr['price'])} from {lo_pr.get('price_source') or lo_pr['brand']}, checked {lo_pr['price_date']}.")])

conc = [x for x in pro if x["type"] == "Concentrate"]
if len(conc) >= 4:
    guide("cheapest-whey-concentrate-per-gram",
          "Cheapest whey protein concentrate per gram of protein",
          "Cheapest whey protein concentrate per gram",
          "Whey protein concentrate powders ranked by cost per gram of protein.",
          conc, "pro",
          "<p>Concentrate keeps more of the lactose and fat than isolate, which is why it's usually the cheaper option per tub. "
          "These are the whey concentrates we track, ranked by what one gram of protein costs.</p>")

pro_priced = [x for x in pro if x.get("price") and x.get("servings")]
by_serving = sorted(pro_priced, key=lambda x: x["price"] / x["servings"])
serving_rows = "".join(
    f'<tr><td>{i}</td><td><a href="/products/{x["id"]}">{e(_name(x))}</a>'
    f'<small>{x["protein_per_serving_g"]} g protein/serving</small></td><td>{x["servings"]}</td>'
    f'<td>{money(x["price"])}</td><td><b>${x["price"] / x["servings"]:.2f}</b></td></tr>'
    for i, x in enumerate(by_serving, 1))
serving_table = ('<h2>Cheapest per serving</h2><div class="tbl"><table><thead><tr><th>#</th><th>Product</th>'
                  '<th>Servings</th><th>Tub price</th><th>$/serving</th></tr></thead><tbody>' + serving_rows + "</tbody></table></div>")
lo_serv = by_serving[0]
guide("protein-powder-price-per-serving",
      "Protein powder price per serving (cheapest scoop, ranked)",
      "Protein powder price per serving",
      "Every protein powder we track ranked by price per serving, the number on the tub most people actually compare.",
      pro, "pro",
      f"<p>Per-gram-of-protein is the fairest comparison, but most people shopping on a budget just want to know what one scoop costs. "
      f"The cheapest here is <b>{e(_name(lo_serv))}</b> at <b>${lo_serv['price'] / lo_serv['servings']:.2f}/serving</b> "
      f"({lo_serv['protein_per_serving_g']} g protein per serving) — check the per-gram ranking too, since servings aren't a fixed size.</p>",
      serving_table,
      q1="Which protein powder is the cheapest per serving?")



# ---- buyer-intent pages: budget caps, jobs (home backup, CPAP), runtime, and named head-to-heads ----
AC_EFF = 0.85   # share of rated Wh that reaches an AC device after inverter losses (assumption stated on each page)


def _hours(x, watts):
    return x["watt_hours"] * AC_EFF / watts


def runtime_table(items, loads, title, n=15, sort_by=None):
    """Hours each power station runs each load, from rated Wh at 85% inverter efficiency."""
    r = sorted([x for x in items if x.get("price")], key=sort_by or (lambda x: x["per"]))[:n]
    head = "".join(f"<th>{e(lbl)}<small>{w} W</small></th>" for lbl, w in loads)
    rows = "".join(
        f'<tr><td><a href="/products/{x["id"]}">{e(_name(x))}</a><small>{x["watt_hours"]:,.0f} Wh, {money(x["price"])}</small></td>'
        + "".join(f"<td>{_hours(x, w):,.1f} h</td>" for _, w in loads) + "</tr>" for x in r)
    return (f'<h2>{e(title)}</h2><div class="tbl"><table><thead><tr><th>Power station</th>{head}</tr></thead>'
            f'<tbody>{rows}</tbody></table></div>'
            '<p class="src">Hours = rated battery Wh × 0.85 (typical inverter loss) ÷ the device\'s average draw. '
            'Your device\'s label or a plug-in watt meter gives its real draw; divide by that instead.</p>')


def gap_table(rows_, unit):
    """(label, ours, cheapest alternative) rows: what the same size costs elsewhere."""
    body = "".join(
        f'<tr><td>{e(lbl)}</td><td><a href="/products/{a["id"]}">{e(_name(a))}</a><small>{money(a["price"])}, ${a["per"]:.3f}/{unit}</small></td>'
        f'<td><a href="/products/{b["id"]}">{e(_name(b))}</a><small>{money(b["price"])}, ${b["per"]:.3f}/{unit}</small></td>'
        f'<td><b>{money(a["price"] - b["price"])}</b> more</td></tr>' for lbl, a, b in rows_)
    return ('<div class="tbl"><table><thead><tr><th>Size</th><th>Battle Born</th><th>Cheapest same size</th>'
            f'<th>Difference</th></tr></thead><tbody>{body}</tbody></table></div>')


def in_stock(xs):
    return [x for x in xs if x.get("price") and x.get("availability", "in") == "in"]


# 1. Home backup (the page built to convert: big batteries, big inverters, runtimes for an outage)
backup = [x for x in pwr if x["watt_hours"] >= 2000 and x.get("output_watts", 0) >= 2000 and x.get("price")]
if len(backup) >= 4:
    bk = sorted(in_stock(backup), key=lambda x: x["per"])
    top = bk[0]
    biggest = max(in_stock(backup), key=lambda x: x["watt_hours"])
    ess = [("Fridge", 60), ("Wi-Fi router", 15), ("LED lights", 40), ("Phone and laptop", 60), ("Essentials together", 175)]
    guide("best-power-station-for-home-backup",
          "Best power station for home backup: 2,000Wh+ ranked by $/Wh",
          "Best power station for home backup",
          "Home backup power stations with 2,000 Wh+ of battery and 2,000 W+ of AC output, ranked by price per watt-hour, "
          "with how long each runs a fridge, Wi-Fi and lights in an outage.",
          backup, "pwr",
          f"<p>For a power outage you need two numbers: enough battery (watt-hours) to last the night, and enough inverter "
          f"(watts) to start a fridge. Every power station here has at least 2,000 Wh and 2,000 W. The best value per watt-hour "
          f"in stock right now is the <b>{e(_name(top))}</b> at <b>${top['per']:.3f}/Wh</b> ({money(top['price'])}); "
          f"the most capacity is the {e(_name(biggest))} at {biggest['watt_hours']:,.0f} Wh.</p>"
          "<h2>How to choose a home backup power station</h2><ol>"
          "<li><b>Add up what must stay on.</b> A modern fridge averages about 40 to 80 W over a day, a Wi-Fi router about 10 to 20 W. "
          "Check the labels on yours.</li>"
          "<li><b>Check the starting watts.</b> Fridges and freezers need a short surge when the compressor starts; "
          "the inverter's output should be well above the running watts.</li>"
          "<li><b>Compare cost per watt-hour, not sticker price.</b> A bigger unit often costs less per Wh.</li>"
          "<li><b>Plan how you will recharge.</b> Wall, car or solar input decides how fast you are back to full.</li></ol>",
          runtime_table(backup, ess, "How long each runs your essentials", n=12)
          + watt_table(backup, n=12),
          q1="Which home backup power station is the best value per watt-hour?",
          qa=[("How long will a power station run a fridge in a power outage?",
               f"At an average draw of 60 W, the {_name(top)} ({top['watt_hours']:,.0f} Wh) runs a fridge for about "
               f"{_hours(top, 60):.0f} hours, using rated capacity and 85% inverter efficiency. Your fridge's own average draw changes this."),
              ("What size power station do I need for home backup?",
               "Add the average watts of everything that must stay on, multiply by the hours you want to cover, and divide by 0.85. "
               "Fridge, router, lights and phone charging together come to about 175 W, so a night of 12 hours needs roughly 2,500 Wh.")]
          + _range_qa(backup, "a home backup power station"))

# 2. CPAP
cpap = [x for x in pwr if x.get("price")]
if len(cpap) >= 6:
    nights = sorted(in_stock(cpap), key=lambda x: x["price"])
    small_ok = [x for x in nights if _hours(x, 40) >= 8]
    first = small_ok[0] if small_ok else nights[0]
    guide("best-power-station-for-cpap",
          "Best power station for a CPAP: nights per charge and price",
          "Best power station for a CPAP machine",
          "How many nights each portable power station runs a CPAP machine, with price and cost per watt-hour.",
          cpap, "pwr",
          "<p>A CPAP machine without its heated humidifier typically draws about 30 to 60 W; with the humidifier and heated tube "
          "it can be several times that. Check the power supply label on yours. The table assumes 40 W for 8 hours a night "
          f"through the AC outlet. The cheapest unit here that covers one such night is the <b>{e(_name(first))}</b> at "
          f"<b>{money(first['price'])}</b>. Running the CPAP from a DC adapter instead of AC saves the inverter loss.</p>",
          runtime_table(cpap, [("CPAP 40 W, hours", 40), ("CPAP 60 W, hours", 60)], "Hours of CPAP per charge",
                        n=20, sort_by=lambda x: x["price"])
          + '<p>Nights at 8 hours = hours ÷ 8.</p>',
          q1="Which power station for a CPAP is the best value per watt-hour?",
          qa=[("How big a power station do I need for a CPAP?",
               "At 40 W for 8 hours you use 320 Wh, so allow about 380 Wh per night after inverter loss. "
               "Heated humidifiers can multiply that; turning the humidifier off stretches a charge the furthest.")])

# 3–5. Budget caps
for cap_, sec_items, kind_, sl, noun, nouns in ((300, pwr, "pwr", "best-power-station-under-300", "power station", "power stations"),
                                                 (300, bat, "bat", "best-lifepo4-battery-under-300", "LiFePO4 battery", "LiFePO4 batteries"),
                                                 (500, bat, "bat", "best-lifepo4-battery-under-500", "LiFePO4 battery", "LiFePO4 batteries")):
    xs = [x for x in sec_items if x.get("price") and x["price"] <= cap_]
    if len(xs) < 3:
        continue
    b0 = sorted(in_stock(xs), key=lambda x: x["per"])[0]
    guide(sl,
          f"Best {noun} under ${cap_}: ranked by cost per watt-hour",
          f"Best {noun} under ${cap_}",
          f"Every {noun} we track that costs ${cap_} or less, ranked by price per watt-hour.",
          xs, kind_,
          f"<p>Got ${cap_} to spend? These are the {len(xs)} {nouns} we track at or under ${cap_} on the brand's own site. "
          f"The most energy for the money is the <b>{e(_name(b0))}</b>: {b0['watt_hours']:,.0f} Wh for {money(b0['price'])} "
          f"(<b>${b0['per']:.3f}/Wh</b>).</p>",
          sticker_table(xs, f"Every {noun} under ${cap_}, cheapest first", n=20),
          q1=f"Which {noun} under ${cap_} is the best value per watt-hour?",
          qa=_range_qa(xs, f"a {noun} under ${cap_}"))

# 6. Is Battle Born worth it?
bb = [x for x in bat if x["brand"] == "Battle Born" and x.get("price")]
gaps = []
for x in bb:
    same = in_stock([y for y in bat if y["brand"] != "Battle Born" and y["voltage"] == x["voltage"] and y["amp_hours"] == x["amp_hours"]])
    if same:
        gaps.append((f'{x["voltage"]}V {x["amp_hours"]:g}Ah', x, min(same, key=lambda y: y["price"])))
if gaps:
    lbl0, a0, b0 = gaps[0]
    bb_items = bb + [g[2] for g in gaps]
    wy = sorted({x.get("warranty_years") for x in bb if x.get("warranty_years")})
    guide("is-battle-born-worth-it",
          "Is Battle Born worth it? Price per Wh against same-size LiFePO4",
          "Is Battle Born worth the money?",
          "Battle Born LiFePO4 batteries set against the cheapest battery of the same voltage and capacity, on price and price per watt-hour.",
          bb_items, "bat",
          f"<p>Battle Born's typical cost is <b>${median([x['per'] for x in bb]):.3f}/Wh</b>, against "
          f"<b>${median([x['per'] for x in bat if x['brand'] != 'Battle Born' and x.get('per')]):.3f}/Wh</b> for the other brands we track. "
          f"Size for size: the {e(_name(a0))} costs <b>{money(a0['price'])}</b>, and the cheapest {e(lbl0)} we track, the "
          f"{e(_name(b0))}, costs <b>{money(b0['price'])}</b>.</p>"
          + gap_table(gaps, "Wh")
          + (f"<p>Battle Born's published warranty on the models we track: {', '.join(f'{w:g}' for w in wy)} years. "
             "Compare it with each alternative's warranty in the table below before deciding.</p>" if wy else ""),
          "",
          q1="Which battery in this comparison is the best value per watt-hour?",
          qa=[("Is Battle Born worth it?",
               f"On price per watt-hour, no: the {_name(b0)} stores the same {a0['watt_hours']:,.0f} Wh for "
               f"{money(a0['price'] - b0['price'])} less. What the difference buys is the brand and its warranty terms, so compare those before you pay it.")])

# 7–8. Named protein head-to-heads people actually search
def _pick(brand, word):
    return [x for x in pro if x["brand"] == brand and word.lower() in x["name"].lower()]

for sl, h1, a_list, b_list in (
        ("naked-whey-vs-gold-standard", "Naked Whey vs Optimum Nutrition Gold Standard",
         _pick("Naked Nutrition", "Naked Whey") , _pick("Optimum Nutrition", "Gold Standard 100% Whey")),
        ("naked-vs-transparent-labs-whey-isolate", "Naked Whey Isolate vs Transparent Labs Whey Isolate",
         _pick("Naked Nutrition", "Whey Isolate"), _pick("Transparent Labs", "Whey Protein Isolate"))):
    a_list = [x for x in a_list if "Isolate" not in x["name"]] if sl == "naked-whey-vs-gold-standard" else a_list
    if not a_list or not b_list:
        continue
    both = a_list + b_list
    ba, bb_ = min(a_list, key=lambda x: x["per_g"]), min(b_list, key=lambda x: x["per_g"])
    lo, hi = (ba, bb_) if ba["per_g"] <= bb_["per_g"] else (bb_, ba)
    pct = round(100 * (1 - lo["per_g"] / hi["per_g"]))
    guide(sl,
          f"{h1}: real cost per gram of protein",
          h1,
          f"{h1} compared on what one gram of protein really costs, tub size for tub size.",
          both, "pro",
          f"<p>Per gram of protein, the <b>{e(_name(lo))}</b> costs <b>${lo['per_g']:.3f}</b>, {pct}% less than the "
          f"{e(_name(hi))} at ${hi['per_g']:.3f}. That is ${lo['per_25g']:.2f} against ${hi['per_25g']:.2f} for a 25 g serving of protein.</p>",
          "",
          q1=f"Which is cheaper per gram, {h1.replace(' vs ', ' or ')}?",
          qa=[(f"Is {_name(lo)} cheaper than {_name(hi)}?",
               f"Yes, per gram of protein: ${lo['per_g']:.3f} against ${hi['per_g']:.3f}, prices checked on each brand's own site.")])

# 9. Plant protein vs whey
plant = [x for x in pro if x["type"] == "Vegan"]
whey = [x for x in pro if x["type"] in ("Concentrate", "Isolate", "Blend")]
if len(plant) >= 3 and len(whey) >= 3:
    mp, mw = median([x["per_g"] for x in plant]), median([x["per_g"] for x in whey])
    cp, cw = min(plant, key=lambda x: x["per_g"]), min(whey, key=lambda x: x["per_g"])
    cheaper = "plant protein" if mp < mw else "whey"
    guide("plant-protein-vs-whey-cost",
          "Plant protein vs whey: which is cheaper per gram of protein?",
          "Plant protein vs whey: which costs less?",
          "Vegan (plant) protein powders and whey powders compared on cost per gram of protein.",
          plant + whey, "pro",
          f"<p>Across the powders we track, the typical plant protein costs <b>${mp:.3f}</b> per gram of protein and the typical "
          f"whey <b>${mw:.3f}</b>, so {cheaper} is cheaper on the middle of the range. The cheapest plant protein is "
          f"{e(_name(cp))} at ${cp['per_g']:.3f}/g and the cheapest whey is {e(_name(cw))} at ${cw['per_g']:.3f}/g.</p>",
          "",
          q1="Which protein powder here is the cheapest per gram?",
          qa=[("Is plant protein cheaper than whey?",
               f"In our {month_of(plant + whey)} check the typical plant protein cost ${mp:.3f} per gram of protein and the typical whey ${mw:.3f}.")])

# 10. Runtime chart for everyday devices
devices = [("Phone charge", 10), ("CPAP", 40), ("Fridge", 60), ("TV", 100), ("Microwave", 1000)]
guide("power-station-runtime-chart",
      "Power station runtime chart: how long it runs a fridge, TV, CPAP",
      "Power station runtime chart",
      "How many hours each portable power station runs a fridge, TV, CPAP, phone charging and a microwave, with price per watt-hour.",
      [x for x in pwr if x.get("price")], "pwr",
      "<p>How long will a power station last? Divide its usable energy by what your device draws. This chart does that for every "
      "power station we track, using rated capacity and 85% inverter efficiency. A microwave also needs an inverter rated above "
      "its draw, so check the output column on each product page.</p>",
      runtime_table(pwr, devices, "Hours per full charge", n=45, sort_by=lambda x: x["watt_hours"]),
      q1="Which power station is the best value per watt-hour?",
      qa=[("How long will a 1000Wh power station run a fridge?",
           f"About {1000 * AC_EFF / 60:.0f} hours at an average draw of 60 W, after inverter loss."),
          ("How long will a power station run a TV?",
           f"A 100 W TV runs about {1000 * AC_EFF / 100:.1f} hours on a 1,000 Wh power station.")])


# ---- brand pages: every product of one brand, ranked, and set against the rest of its section ----
BRAND_SECTION = {"bat": (bat, "LiFePO4 batteries", "battery prices"), "pwr": (pwr, "power stations", "power station prices"),
                 "pro": (pro, "protein powders", "protein powder prices")}


def brand_vs_section(b, xs, allx, kind):
    unit = UNIT_WORD[kind]
    sym = UNIT[kind]
    others = [x["per"] for x in allx if x["brand"] != b and x.get("per")]
    mine = [x["per"] for x in xs if x.get("per")]
    if not others or not mine:
        return ""
    om, bm = median(others), median(mine)
    diff = (bm - om) / om * 100
    word = "less" if diff < 0 else "more"
    return (f'<h2>How {e(b)} compares</h2><p>The typical {e(b)} product costs <b>${bm:.3f}/{sym}</b>. '
            f'The typical product from the other brands we track costs <b>${om:.3f}/{sym}</b>, so {e(b)} is about '
            f'<b>{abs(diff):.0f}% {word}</b> per {unit}.</p>')


for kind, (allx, noun, what) in BRAND_SECTION.items():
    by = {}
    for x in allx:
        by.setdefault(x["brand"], []).append(x)
    for b, xs in sorted(by.items()):
        if len(xs) < 3:
            continue
        guide(f"{slug(b)}-{slug(what)}",
              f"{b} {what}: every model ranked by cost per {UNIT[kind]}",
              f"{b} {what} compared",
              f"Every {b} product we track, ranked by price per {UNIT_WORD[kind]}, and how {b} compares with other brands.",
              xs, kind,
              f"<p>These are all {len(xs)} {e(b)} {noun} we track, ranked by what one {UNIT_WORD[kind]} costs, "
              f"using prices from {e(b)}'s own site.</p>",
              extra=brand_vs_section(b, xs, allx, kind) + '<h2>Model pages</h2><ul class="rel">' + "".join(
                  f'<li><a href="/products/{x["id"]}">{e(b)} {e(x["name"])}</a></li>' for x in xs if x.get("per") is not None) + "</ul>",
              q1=f"Which {b} product is the best value per {UNIT_WORD[kind]}?")


# ---------------------------------------------------------------- page shell

HEAD = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | PricePerBuck</title><meta name="description" content="{desc}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@100..125,400..900&display=optional" rel="stylesheet">
<link rel="canonical" href="{canon}">
<meta property="og:type" content="article"><meta property="og:site_name" content="PricePerBuck"><meta property="og:title" content="{title}"><meta property="og:description" content="{desc}"><meta property="og:url" content="{canon}"><meta name="twitter:card" content="summary">
{ld}
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="stylesheet" href="/style.css"></head><body class="nooptimize">
<header><a class="logo" href="/"><img src="/logo.svg" width="28" height="28" alt="">PricePerBuck</a><nav><a href="/protein">Protein</a><a href="/batteries">Batteries</a><a href="/power">Power stations</a><a href="/guides">Guides</a><a href="/about">About</a></nav></header>
<main>"""
FOOT = """</main>
<footer><p>PricePerBuck may earn a commission from some links, at no extra cost to you. As an Amazon Associate PricePerBuck earns from qualifying purchases.</p><p><a href="/privacy">Privacy</a></p></footer>
<script src="/share.js" defer></script>
<script>var vglnk={key:"73596690dd324bb75ec37dd99642105f"};(function(d,t){var s=d.createElement(t);s.async=true;s.src="https://cdn.viglink.com/api/vglnk.js";var r=d.getElementsByTagName(t)[0];r.parentNode.insertBefore(s,r);}(document,"script"));</script></body></html>"""


def ld_tag(data):
    return "".join('<script type="application/ld+json">' + json.dumps(d).replace("</", "<\\/") + "</script>" for d in data)


def ld_json(name, path, crumbs, items, modified):
    """WebPage date + ItemList (each item points at its product page, where the price markup lives) + breadcrumb."""
    order = sorted(items, key=lambda x: (x["per"] is None, x["per"] or 0))
    return ld_tag([
        {"@context": "https://schema.org", "@type": "WebPage", "name": name, "url": f"{SITE}{path}",
         "dateModified": modified.isoformat()},
        {"@context": "https://schema.org", "@type": "ItemList", "name": name, "itemListOrder": "https://schema.org/ItemListOrderAscending",
         "numberOfItems": len(order),
         "itemListElement": [dict({"@type": "ListItem", "position": i, "name": f'{x["brand"]} {x["name"]}'},
                                  **({"url": f'{SITE}/products/{x["id"]}'} if x.get("per") is not None else {}))
                             for i, x in enumerate(order, 1)]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": n, "item": f"{SITE}{p}"} for i, (n, p) in enumerate(crumbs, 1)]},
    ])


def top_pick_desc(items, kind):
    if kind == "pro":
        r = sorted([x for x in items if x["per"] is not None], key=lambda x: x["per"])
    else:
        r = [x for x in sorted(items, key=lambda x: x["per"]) if x.get("availability") == "in"]
    if not r:
        return ""
    p = r[0]
    return f' Lowest in {month_of(items)}: {p["brand"]} {p["name"]} at ${p["per"]:.3f}/{UNIT[kind]}.'


def related(cur):
    same = [g for g in GUIDES if g["kind"] == cur["kind"] and g["slug"] != cur["slug"]]
    return ('<h2>Related comparisons</h2><ul class="rel">' +
            "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in same) + "</ul>")


TITLE_MAX = 60  # Google cuts titles off at roughly 60 characters
TITLE_STEPS = [
    (r" \| PricePerBuck$", ""),
    (r" \((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{4}\)", ""),
    (r": Real \$/(Wh|g) Breakdown", r": $/\1 compared"),
    (r": every model ranked by cost per (Wh|g)", r" ranked by $/\1"),
    (r" protein powders?(?= prices|:)", ""),
    (r" power stations(?=:)", ""),
    (r": real cost per gram of protein", ": cost per gram"),
    (r" price per (Wh|g): (\$[0-9.]+/(?:Wh|g))$", r": \2"),
    (r" \([^)]*\)", ""),
    (r": cost per (Wh|watt-hour) compared$", ""),
    (r" Bluetooth\b", " BT"),
    (r": (?:\$/(?:Wh|g) compared|cost per gram)$", ""),
]


def short_title(t):
    """Shorten a page title step by step, stopping as soon as it fits."""
    t = html.unescape(t)
    for pat, rep in TITLE_STEPS:
        if len(t) <= TITLE_MAX:
            break
        t = re.sub(pat, rep, t)
    return html.escape(t, quote=False)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = re.sub(r"<title>(.*?)</title>", lambda m: f"<title>{short_title(m.group(1))}</title>", text, count=1, flags=re.S)
    path.write_text(text)


def method_note(kind):
    m = {"pro": "Cost per gram = price ÷ (protein per serving × servings), from the brand's nutrition label.",
         "bat": "Cost per Wh = price ÷ (nominal voltage × amp-hours).",
         "pwr": "Cost per Wh = price ÷ rated battery capacity. Usable energy is lower than the rating."}[kind]
    return (f'<p class="src">Prices are from each brand\'s own site; Amazon and sale prices may differ, so check before you buy. '
            f'{m} <a href="/about">How we calculate</a>.</p>')


# ---------------------------------------------------------------- head-to-head ("X vs Y") pages

def size_classes(items, kind):
    """Groups of products that are fair to compare head to head."""
    priced = [x for x in items if x["per"] is not None]
    if kind == "pro":
        out = {}
        for x in priced:
            out.setdefault(x["type"], []).append(x)
        return [(f"{t} protein", xs) for t, xs in out.items()]
    if kind == "bat":
        out = {}
        for x in priced:
            out.setdefault((x["voltage"], x["amp_hours"]), []).append(x)
        return [(f"{v}V {ah:g}Ah", xs) for (v, ah), xs in sorted(out.items())]
    # power stations: cluster by capacity, each cluster spanning at most 15%
    out, cur = [], []
    for x in sorted(priced, key=lambda x: x["watt_hours"]):
        if cur and x["watt_hours"] > cur[0]["watt_hours"] * 1.15:
            out.append(cur)
            cur = []
        cur.append(x)
    if cur:
        out.append(cur)

    def label(xs):
        lo, hi = xs[0]["watt_hours"], xs[-1]["watt_hours"]
        return f"{lo:,.0f} Wh" if lo == hi else f"{lo:,.0f} to {hi:,.0f} Wh"
    return [(label(xs), xs) for xs in out]


def best_of(xs):
    """Cheapest per unit, preferring something in stock."""
    ins = [x for x in xs if x.get("availability", "in") == "in"]
    return min(ins or xs, key=lambda x: x["per"])


def unit_cost(x):
    return f'${x["per"]:.3f}/{UNIT[x["kind"]]}'


def cap(x):
    if x["kind"] == "pro":
        return f'{x["grams"]:,} g protein'
    return f'{x["watt_hours"]:,.0f} Wh'


def full_table(items, kind, path=None):
    if kind == "pro":
        return pro_table(items, path)
    return table(items, bat_spec if kind == "bat" else pwr_spec, path)


def pct_cheaper(lo, hi):
    return round(100 * (1 - lo["per"] / hi["per"]))


COMPARE = []

for sec, items in DATA.items():
    kind = KIND[sec]
    classes = size_classes(items, kind)
    # brand vs brand, only where both brands make at least one comparable size
    brands = sorted({x["brand"] for x in items if x["per"] is not None})
    for a, b in itertools.combinations(brands, 2):
        shared = []
        for label, xs in classes:
            xa = [x for x in xs if x["brand"] == a]
            xb = [x for x in xs if x["brand"] == b]
            if xa and xb:
                shared.append((label, best_of(xa), best_of(xb)))
        if shared:
            COMPARE.append(dict(type="brand", kind=kind, a=a, b=b, shared=shared,
                                items=[x for x in items if x["brand"] in (a, b) and x["per"] is not None],
                                slug=f"{slug(a)}-vs-{slug(b)}-{slug(NOUN[kind][1])}",
                                h1=f"{a} vs {b} {NOUN[kind][1]}"))
    # model vs model: each brand's best model in a size class, against every other brand's.
    # Protein is left to brand pages: flavor and tub-size pairs would be near-duplicates.
    if kind != "pro":
        for label, xs in classes:
            by = {}
            for x in xs:
                by.setdefault(x["brand"], []).append(x)
            picks = sorted((best_of(v) for v in by.values()), key=lambda x: x["id"])
            for x, y in itertools.combinations(picks, 2):
                COMPARE.append(dict(type="model", kind=kind, x=x, y=y, label=label, slug=f'{x["id"]}-vs-{y["id"]}',
                                    h1=f'{x["brand"]} {x["name"]} vs {y["brand"]} {y["name"]}'))


def rel_list(title, comps):
    if not comps:
        return ""
    return (f'<h2>{e(title)}</h2><ul class="rel">' +
            "".join(f'<li><a href="/compare/{o["slug"]}">{e(o["h1"])}</a></li>' for o in comps) + "</ul>")


def brand_page(c):
    kind, a, b, items = c["kind"], c["a"], c["b"], c["items"]
    one, many = NOUN[kind]
    u, uw = UNIT[kind], UNIT_WORD[kind]
    ba, bb = best_of([x for x in items if x["brand"] == a]), best_of([x for x in items if x["brand"] == b])
    lo, hi = (ba, bb) if ba["per"] <= bb["per"] else (bb, ba)
    title = f"{a} vs {b} {many}: Real $/{u} Breakdown ({month_of(items)})"
    desc = (f"{a} vs {b} {many}, size for size, on price per {uw} from each brand's own site. "
            f"Best value in {month_of(items)}: {lo['brand']} {lo['name']} at {unit_cost(lo)}.")
    path = f'/compare/{c["slug"]}'
    rows, wins = [], {a: 0, b: 0}

    def cell(x):
        return (f'<a href="{e(x["url"])}" rel="nofollow sponsored">{e(x["name"])}</a>'
                f'<small>{money(x["price"])}, {unit_cost(x)}</small>{pd_link(x)}{deal_link(x)}')
    for label, xa, xb in c["shared"]:
        w, l = (xa, xb) if xa["per"] <= xb["per"] else (xb, xa)
        wins[w["brand"]] += 1
        verdict = "Same" if w["per"] == l["per"] else f'{e(w["brand"])}, {pct_cheaper(w, l)}% less'
        rows.append(f"<tr><td>{e(label)}</td><td>{cell(xa)}</td><td>{cell(xb)}</td><td>{verdict}</td></tr>")
    matched = (f'<h2>Size for size</h2><p>The cheapest model per {uw} from each brand, in every size both make.</p>'
               f'<div class="tbl"><table><thead><tr><th>Size</th><th>{e(a)}</th><th>{e(b)}</th><th>Cheaper per {u}</th></tr></thead>'
               f'<tbody>{"".join(rows)}</tbody></table></div>')
    n = len(c["shared"])
    tally = (f" {a} is cheaper per {uw} in {wins[a]} of the {n} sizes both brands make, {b} in {wins[b]}." if n > 1 else "")
    pick = (f'<p class="pick">Best value of the two: <b>{e(lo["brand"])} {e(lo["name"])}</b> at <b>{unit_cost(lo)}</b>, '
            f'{pct_cheaper(lo, hi)}% less per {uw} than {e(hi["brand"])}\'s best ({e(hi["name"])}, {unit_cost(hi)}).{e(tally)}</p>')
    extra = ""
    if kind != "pro":
        wy = {br: median(x.get("warranty_years") for x in items if x["brand"] == br) for br in (a, b)}
        if all(wy.values()):
            extra = f'<p>Warranty: {e(a)} {wy[a]:g} years, {e(b)} {wy[b]:g} years (typical across the models we track).</p>'
    others = [o for o in COMPARE if o is not c and o["kind"] == kind and
              ((o["type"] == "brand" and {a, b} & {o["a"], o["b"]}) or
               (o["type"] == "model" and {o["x"]["brand"], o["y"]["brand"]} == {a, b}))]
    body = (f'<h1>{e(c["h1"])}</h1>{share_row(path, title)}'
            f'<p>Every {e(a)} and {e(b)} {e(one)} we track, compared on price per {uw}. '
            f'Prices checked {e(checked_dates(items))} on each brand\'s own site.</p>{pick}{matched}{extra}'
            f'<h2>All {e(a)} and {e(b)} {e(many)}, ranked</h2>{full_table(items, kind, path)}'
            f'{method_note(kind)}'
            f'<p><a class="cta" href="/{SECTION[kind]}">Open the full {e(one)} comparison</a></p>'
            + rel_list("More head-to-heads", others))
    ld = ld_json(c["h1"], path, [("Compare", "/compare"), (c["h1"], path)], items, latest_date(items))
    return HEAD.format(title=e(title), desc=e(desc), canon=SITE + path, ld=ld) + body + FOOT


def spec_rows(x, y):
    kind = x["kind"]
    fields = [("Price", lambda p: money(p["price"])), ("Capacity", cap), ("Cost per " + UNIT[kind], unit_cost)]
    if kind == "bat":
        fields += [("Voltage", lambda p: f'{p["voltage"]}V'), ("Amp-hours", lambda p: f'{p["amp_hours"]:g}Ah'),
                   ("Continuous amps (BMS)", lambda p: f'{p["bms_a"]}A' if p.get("bms_a") else None)]
    else:
        fields += [("Output", lambda p: f'{p["output_watts"]:,} W' if p.get("output_watts") else None),
                   ("Surge", lambda p: f'{p["surge_watts"]:,} W' if p.get("surge_watts") else None),
                   ("Chemistry", lambda p: p.get("chemistry"))]
    fields += [("Weight", lambda p: f'{p["weight_lb"]:g} lb' if p.get("weight_lb") else None),
               ("Size (in)", lambda p: " × ".join(f"{d:g}" for d in p["dims_in"]) if p.get("dims_in") else None),
               ("Warranty", lambda p: f'{p["warranty_years"]} years' if p.get("warranty_years") else None)]
    if kind == "bat":
        fields += [("Cold charging", lambda p: "Self-heating" if p.get("heated") else "Low-temp cutoff" if p.get("low_temp_cutoff") else None),
                   ("Bluetooth", lambda p: "Yes" if p.get("bluetooth") else None),
                   ("Talks to inverter", lambda p: p.get("comms"))]
    else:
        fields += [("Phone app", lambda p: "Yes" if p.get("app") else None)]
    fields += [("Water/dust rating", lambda p: p.get("ip")),
               ("Stock at check", lambda p: AVAIL.get(p.get("availability"))),
               ("Price checked", lambda p: p.get("price_date"))]
    out = []
    for name, f in fields:
        va, vb = f(x), f(y)
        if va is None and vb is None:
            continue
        out.append(f'<tr><th scope="row">{e(name)}</th><td>{e(va or "Not published")}</td><td>{e(vb or "Not published")}</td></tr>')
    return "".join(out)


def deal_box(p):
    d = p["deal"]
    name = f'{p["brand"]} {p["name"]}'
    return (f'<div class="deal-box {d["type"]}"><b>{d["label"]}: {e(name)}</b>' + deal_body(d)
            + deal_share(SECTION[p["kind"]], p, d) + "</div>")


def model_page(c):
    x, y, kind = c["x"], c["y"], c["kind"]
    one, many = NOUN[kind]
    nx, ny = f'{x["brand"]} {x["name"]}', f'{y["brand"]} {y["name"]}'
    lo, hi = (x, y) if x["per"] <= y["per"] else (y, x)
    title = f"{nx} vs {ny}: Real $/Wh Breakdown ({month_of([x, y])})"
    desc = (f"{nx} vs {ny} ({c['label']} {many}) compared on price per watt-hour and published specs. "
            f"{lo['brand']} {lo['name']} costs {pct_cheaper(lo, hi)}% less per Wh ({month_of([x, y])}).")
    path = f'/compare/{c["slug"]}'
    gap = abs(x["price"] - y["price"])
    upfront = (f' Up front it is {money(gap)} {"cheaper" if lo["price"] < hi["price"] else "dearer"}.' if gap else "")
    verdict = (f'<p class="pick"><b>{e(lo["brand"])} {e(lo["name"])}</b> costs <b>{unit_cost(lo)}</b>, '
               f'{pct_cheaper(lo, hi)}% less per watt-hour than the {e(hi["brand"])} {e(hi["name"])} ({unit_cost(hi)}).{upfront}</p>')
    tbl = (f'<div class="tbl"><table class="vs"><thead><tr><th></th><th><a href="/products/{x["id"]}">{e(nx)}</a></th>'
           f'<th><a href="/products/{y["id"]}">{e(ny)}</a></th></tr></thead>'
           f'<tbody>{spec_rows(x, y)}</tbody></table></div>')
    buys = '<p class="buy">' + " ".join(
        f'<a class="cta" href="{e(p["url"])}" rel="nofollow sponsored noopener" target="_blank">{e(buy_text(p))}</a>'
        for p in (x, y)) + "</p>"
    shares = '<p class="buy">' + " ".join(
        share_btn(f'/{SECTION[kind]}#p-{p["id"]}', f'{p["brand"]} {p["name"]}', label=f'Share the {p["brand"]}')
        for p in (x, y)) + "</p>"
    catches = "".join(deal_box(p) for p in (x, y) if p.get("deal"))
    qa = [(f"Which is cheaper per watt-hour, the {nx} or the {ny}?",
           f"The {lo['brand']} {lo['name']} at {unit_cost(lo)}, which is {pct_cheaper(lo, hi)}% less per watt-hour than the "
           f"{hi['brand']} {hi['name']} at {unit_cost(hi)}, using prices checked on each brand's site ({month_of([x, y])})."),
          (f"How much do the {nx} and {ny} cost?",
           f"The {nx} is {money(x['price'])} for {x['watt_hours']:,} Wh and the {ny} is {money(y['price'])} for {y['watt_hours']:,} Wh.")]
    faq_html = '<h2>Questions</h2><div class="faq">' + "".join(f'<h3>{e(q)}</h3><p>{e(a)}</p>' for q, a in qa) + "</div>"
    faq_ld = ld_tag([{"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}])
    brand_pg = [o for o in COMPARE if o["type"] == "brand" and o["kind"] == kind and {o["a"], o["b"]} == {x["brand"], y["brand"]}]
    same_class = [o for o in COMPARE if o is not c and o["type"] == "model" and o["kind"] == kind and o["label"] == c["label"]]
    body = (f'<h1>{e(c["h1"])}</h1>{share_row(path, title)}'
            f'<p>Both are {e(c["label"])} {e(many)}. Here is what each costs per watt-hour and what each brand publishes about it. '
            f'Fields a brand doesn\'t publish are marked, not guessed.</p>{verdict}{buys}{tbl}{catches}{shares}'
            f'{faq_html}{method_note(kind)}'
            + rel_list("More comparisons", brand_pg + same_class)
            + f'<p><a href="/{SECTION[kind]}">See every {e(one)} ranked</a></p>')
    ld = ld_json(c["h1"], path, [("Compare", "/compare"), (c["h1"], path)], [x, y], latest_date([x, y])) + faq_ld
    return HEAD.format(title=e(title), desc=e(desc), canon=SITE + path, ld=ld) + body + FOOT


# ---------------------------------------------------------------- category pages (pre-rendered list)

def chips(p):
    c = []
    if p.get("availability") == "preorder":
        c.append(("Pre-order", "warn"))
    if p.get("availability") == "out":
        c.append(("Sold out at check", "warn"))
    if p.get("bms_a"):
        c.append((f'{p["bms_a"]}A continuous', ""))
    if p.get("weight_lb"):
        c.append((f'{plain_num(p["weight_lb"])} lb', ""))
    if p.get("dims_in"):
        c.append((" × ".join(plain_num(d) for d in p["dims_in"]) + " in", ""))
    if p.get("chemistry"):
        c.append((p["chemistry"], ""))
    if p.get("bluetooth"):
        c.append(("Bluetooth app", ""))
    if p.get("app"):
        c.append(("Phone app", ""))
    if p.get("heated"):
        c.append(("Self-heating", ""))
    elif p.get("low_temp_cutoff"):
        c.append(("Low-temp charge cutoff", ""))
    if p.get("ip"):
        c.append((p["ip"], ""))
    if p.get("comms"):
        c.append((p["comms"], ""))
    if p.get("warranty_years"):
        c.append((f'{p["warranty_years"]}-yr warranty' + (f' ({p["warranty_note"]})' if p.get("warranty_note") else ""), ""))
    return c


def instock_alt(x, section_items):
    """The in-stock product closest in cost per unit, among the same kind of product (or the whole list)."""
    if x.get("availability", "in") == "in" or x.get("per") is None:
        return None
    group, _ = peers(x, section_items)
    pool = [y for y in group if y is not x and y.get("per") is not None and y.get("availability", "in") == "in" and y.get("url")]
    if not pool:
        pool = [y for y in section_items if y is not x and y.get("per") is not None and y.get("availability", "in") == "in" and y.get("url")]
    return min(pool, key=lambda y: abs(y["per"] - x["per"])) if pool else None


def alt_html(x, section_items):
    y = instock_alt(x, section_items)
    if not y:
        return ""
    return (f'<p class="alt-buy"><b>In stock instead:</b> <a href="/products/{y["id"]}">{e(y["brand"])} {e(y["name"])}</a> '
            f'at ${y["per"]:.3f}/{UNIT[y["kind"]]} '
            f'<a class="btn sm" href="{e(y["url"])}" rel="sponsored nofollow noopener" target="_blank">'
            f'{e(buy_text(y))}</a></p>')


def product_li(sec, p):
    kind = KIND[sec]
    name = f'{p["brand"]} {p["name"]}'
    pid_ = p["id"]
    if p.get("url"):
        title = f'<a href="{e(p["url"])}" rel="sponsored nofollow noopener" target="_blank">{e(name)}</a>'
    else:
        title = f"<strong>{e(name)}</strong>"
    if kind == "pro":
        specs = f'{p["type"]}, {p["pct"]:.0f}% protein, {plain_num(p["protein_per_serving_g"])} g × {p["servings"]} servings'
    elif kind == "bat":
        specs = f'{p["voltage"]}V, {plain_num(p["amp_hours"])} Ah, {plain_num(p["watt_hours"])} Wh'
    else:
        surge = f' ({plain_num(p["surge_watts"])} W surge)' if p.get("surge_watts") else ""
        specs = f'{plain_num(p["watt_hours"])} Wh, {plain_num(p["output_watts"])} W output{surge}'
    av = p.get("availability", "in")
    badge = {"out": '<span class="oos-badge">Out of stock</span>', "preorder": '<span class="oos-badge pre">Pre-order</span>'}.get(av, "")
    info = [f'<div class="nm">{title}{badge}{share_btn(f"/{sec}#p-{pid_}", name, label="Share", cls="share sm")}</div>',
            f"<small>{e(specs)}</small>" + (f" {pd_link(p)}" if p.get("per") is not None else "")]
    if kind != "pro":
        cs = chips(p)
        if cs:
            info.append('<ul class="chips">' + "".join(
                (f'<li class="{c}">' if c else "<li>") + f"{e(t)}</li>" for t, c in cs) + "</ul>")
    if kind == "bat":
        info.append(f'<small class="lead">Same usable energy as about {p["watt_hours"] / 600:.1f} × 12V 100Ah lead-acid (run to 50%)</small>')
    if p.get("price"):
        t = f'Price checked {p["price_date"]} on {p["price_source"]} site' + (f' ({p["note"]})' if p.get("note") else "") + "."
        pd_ = pdate(p.get("price_date"))
        if pd_ and (datetime.date.today() - pd_).days > 14:
            t += " This price is over 2 weeks old, so check the store."
        if "amazon." in p.get("url", ""):
            t += " Amazon price may differ."
        lo = low30(sec, p)
        if lo is not None:
            t += f" 30-day low ${plain_num(lo)}." if lo < p["price"] else " Lowest price in the last 30 days."
        info.append(f'<small class="checked">{e(t)}</small>')
    # A clear button to the store on every row, so nobody has to guess that the product name is the link.
    go = []
    if p.get("url"):
        go.append(f'<a class="btn sm" href="{e(p["url"])}" rel="sponsored nofollow noopener" target="_blank">'
                  f'{e(buy_text(p))}</a>')
    go += [f'<a class="btn sm alt" href="{e(o["url"])}" rel="sponsored nofollow noopener" target="_blank">{e(also_text(o))}</a>'
           for o in p.get("also", [])]
    if go:
        info.append('<p class="go">' + "".join(go) + "</p>")
    if av != "in":
        info.append(alt_html(p, DATA[sec]))
    d = p.get("deal")
    if d:
        info.append(
            f'<details class="deal {d["type"]}" id="{d["anchor"]}"><summary>{e(d["summary"])}</summary>'
            + deal_body(d) + deal_share(sec, p, d) + "</details>")
    unit = "per gram" if kind == "pro" else "per Wh"
    val = f'${p["per"]:.3f}' if p["per"] is not None else "–"
    value = f' value="{plain_num(p["price"])}"' if p.get("price") else ""
    inp = f'<input type="number" min="0" step="0.01" inputmode="decimal" aria-label="Price for {e(name)}"{value}>'
    return (f'<li id="p-{pid_}" data-id="{pid_}"{' class="oos"' if av == "out" else ""}><div>{"".join(info)}</div>'
            f'<div class="unit"><b>{val}</b><span>{unit}</span></div><label>Price $ {inp}</label></li>')


def replace_block(text, name, content):
    pat = re.compile(rf"(<!--b:{name}-->).*?(<!--/b:{name}-->)", re.S)
    if not pat.search(text):
        raise SystemExit(f"marker b:{name} missing")
    return pat.sub(lambda m: m.group(1) + content + m.group(2), text)


CAT_NAME = {"protein": "Protein powder ranked by cost per gram", "batteries": "LiFePO4 batteries ranked by cost per watt-hour",
            "power": "Power stations ranked by cost per watt-hour"}


def build_category(sec):
    kind = KIND[sec]
    items = DATA[sec]
    path = PUB / f"{sec}.html"
    text = path.read_text()
    # same default order as the tool: in stock first, then cost per unit
    order = sorted(items, key=lambda x: (x["per"] is None, x.get("availability", "in") != "in", x["per"] or 0))
    text = replace_block(text, "list", "".join(product_li(sec, p) for p in order))
    priced = [x for x in items if x.get("price")]
    deals = list(DEAL.get(sec, {}).values())
    n_good = sum(d["type"] == "good" for d in deals)
    n_catch = len(deals) - n_good
    tally = "".join(f", {n} {w}" for n, w in ((n_good, "Good Buy" if n_good == 1 else "Good Buys"),
                                              (n_catch, "with a catch")) if n)
    meta = (f'<p class="meta">Prices checked {e(checked_dates(priced))} on each brand\'s own site. '
            f'{len(items)} products{tally}. '
            + share_btn(f"/{sec}", f"{CAT_NAME[sec]} | PricePerBuck", label="Share this list") + "</p>")
    best = [x for x in order if x.get("per") is not None and x.get("availability", "in") == "in" and x.get("url")]
    if best:
        b = best[0]
        meta = (f'<p class="topbuy">Best value in stock: <a href="/products/{b["id"]}"><b>{e(b["brand"])} {e(b["name"])}</b></a> '
                f'at <b>${b["per"]:.3f}/{UNIT[kind]}</b> ({money(b["price"])}) '
                f'<a class="btn sm" href="{e(b["url"])}" rel="sponsored nofollow noopener" target="_blank">'
                f'{e(buy_text(b))}</a></p>') + meta
    text = replace_block(text, "meta", meta)
    text = replace_block(text, "ld", ld_json(CAT_NAME[sec], f"/{sec}", [("Home", "/"), (CAT_NAME[sec], f"/{sec}")],
                                               items, latest_date(priced)))
    brand = [c for c in COMPARE if c["kind"] == kind and c["type"] == "brand"]
    models = [c for c in COMPARE if c["kind"] == kind and c["type"] == "model"]
    vs = ""
    if brand:
        vs = ('<h2>Head-to-head</h2><ul class="rel">' +
              "".join(f'<li><a href="/compare/{c["slug"]}">{e(c["a"])} vs {e(c["b"])}</a></li>' for c in brand) +
              '<li><a href="/compare">All comparisons</a></li></ul>')
    if models:
        vs += ('<h2>Model vs model</h2><ul class="rel">' +
               "".join(f'<li><a href="/compare/{c["slug"]}">{e(c["h1"])}</a></li>' for c in models) + "</ul>")
    vs += ('<h2>Guides</h2><ul class="rel">' +
           "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in GUIDES if g["kind"] == kind) + "</ul>")
    text = replace_block(text, "vs", vs)
    path.write_text(text)


def faq(g):
    """A short FAQ built only from the data on the page, shown on the page and marked up as FAQPage."""
    items, kind, h1 = g["items"], g["kind"], g["h1"]
    unit = "gram of protein" if kind == "pro" else "watt-hour"
    sym = UNIT[kind]
    if kind == "pro":
        r = sorted([x for x in items if x["per"] is not None], key=lambda x: x["per"])
    else:
        r = [x for x in ranked(items) if x.get("availability") == "in"] or ranked(items)
    if not r:
        return "", ""
    lo, hi = r[0], r[-1]
    qa = list(g.get("qa") or [])
    if g.get("q1"):
        q1 = g["q1"]
    elif " vs " in h1:
        brands = sorted({x["brand"] for x in items})
        q1 = f'Which is cheaper per {unit}: {", ".join(brands[:-1])} or {brands[-1]}?'
    else:
        q1 = f'What is the {h1[0].lower() + h1[1:]}?'
    extra = f' ({money(lo["price"])} for {cap(lo)})' if kind != "pro" else f', about ${lo["per_25g"]:.2f} per 25 g of protein'
    stock = " among those in stock" if kind != "pro" else ""
    qa.append((q1, f'In our {month_of(items)} check, the lowest cost per {unit}{stock} is the {lo["brand"]} {lo["name"]} '
                   f'at ${lo["per"]:.3f}/{sym}{extra}.'))
    if len(r) > 1 and hi["per"] > lo["per"]:
        qa.append((f'How much do prices per {unit} vary here?',
                   f'From ${lo["per"]:.3f}/{sym} ({lo["brand"]} {lo["name"]}) to ${hi["per"]:.3f}/{sym} ({hi["brand"]} {hi["name"]}). '
                   f'The most expensive costs {hi["per"] / lo["per"]:.1f} times as much for the same amount.'))
    method = {"pro": "Price divided by total grams of protein in the tub (protein per serving times servings, from the nutrition label).",
              "bat": "Price divided by watt-hours, where watt-hours are nominal voltage times amp-hours.",
              "pwr": "Price divided by the rated battery capacity in watt-hours. Usable energy is lower than the rating."}[kind]
    qa.append((f'How is cost per {unit} calculated?', method))
    qa.append(("Where do the prices come from?",
               f"Each brand's own website, checked {checked_dates(items)}. Amazon and sale prices may differ, so check before you buy."))
    html = ('<h2>Questions</h2><div class="faq">' +
            "".join(f'<h3>{e(q)}</h3><p>{e(a)}</p>' for q, a in qa) + "</div>")
    ld = ld_tag([{"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}])
    return html, ld


# ---------------------------------------------------------------- write everything

TOOLS = {"bat": ("/batteries", "battery"), "pwr": ("/power", "power station"), "pro": ("/protein", "protein")}
OUT.mkdir(exist_ok=True)
for g in GUIDES:
    items = g["items"]
    tool, tool_name = TOOLS[g["kind"]]
    gpath = f'/guides/{g["slug"]}'
    faq_html, faq_ld = faq(g)
    if g["kind"] == "pro":
        body = (f'<h1>{e(g["h1"])}</h1>{share_row(gpath, g["title"])}{g["intro"]}{pro_pick(items)}{g["extra"]}'
                f'<h2>Ranked by cost per gram of protein</h2>{pro_table(items, gpath)}'
                f'<p class="src">Prices checked {e(checked_dates(items))} on each brand\'s own site; Amazon and sale prices may differ, so check before you buy. '
                f'Cost per gram = price ÷ (protein per serving × servings), using the brand\'s nutrition label. '
                f'<a href="/about">How we calculate</a>.</p>'
                f'<p><a class="cta" href="{tool}">Open the protein comparison tool</a> to enter your own prices.</p>'
                f'{faq_html}{related(g)}')
    else:
        method = ("Cost per Wh = price ÷ (nominal voltage × amp-hours)." if g["kind"] == "bat"
                  else "Cost per Wh = price ÷ rated battery capacity. Usable energy is lower than the rating.")
        body = (f'<h1>{e(g["h1"])}</h1>{share_row(gpath, g["title"])}{g["intro"]}{pick_line(items)}{spread(items)}{g["extra"]}'
                f'<h2>Ranked by cost per watt-hour</h2>{table(items, bat_spec if g["kind"] == "bat" else pwr_spec, gpath)}'
                f'<p class="src">Prices checked {e(checked_dates(items))} on each brand\'s own site; Amazon and sale prices may differ, so check before you buy. '
                f'{method} Specs come from brand spec sheets; anything a brand doesn\'t publish is left out. '
                f'<a href="/about">How we calculate</a>.</p>'
                f'<p><a class="cta" href="{tool}">Open the {tool_name} comparison tool</a> to filter by size, features and your own prices.</p>'
                f'{faq_html}{related(g)}')
    desc = g["desc"] + top_pick_desc(items, g["kind"])
    ld = ld_json(g["h1"], gpath, [("Guides", "/guides"), (g["h1"], gpath)], items, latest_date(items)) + faq_ld
    gtitle = g["title"] if re.search(r"20\d\d", g["title"]) else f'{g["title"]} ({month_of(items)})'
    write(OUT / f'{g["slug"]}.html', HEAD.format(title=e(gtitle), desc=e(desc), canon=SITE + gpath, ld=ld) + body + FOOT)

idx = ('<h1>Cost-per-unit guides</h1><p>Ranked comparisons built from the same data as our comparison tools. '
       'For brand against brand, see the <a href="/compare">head-to-head comparisons</a>.</p>'
       '<h2>Protein powder</h2><ul class="rel">' +
       "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in GUIDES if g["kind"] == "pro") +
       '</ul><h2>LiFePO4 batteries</h2><ul class="rel">' +
       "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in GUIDES if g["kind"] == "bat") +
       '</ul><h2>Portable power stations</h2><ul class="rel">' +
       "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in GUIDES if g["kind"] == "pwr") + "</ul>")
write(OUT / "index.html", HEAD.format(title="Cost-per-unit guides", desc="Ranked cost-per-gram and cost-per-watt-hour comparisons of protein powder, LiFePO4 batteries and portable power stations.",
                                      canon=f"{SITE}/guides", ld="") + idx + FOOT)


# homepage: link every ranked guide and the brand head-to-heads, so each is one click from the most visited page
home_kinds = (("bat", "LiFePO4 battery guides"), ("pwr", "Power station guides"), ("pro", "Protein powder guides"))
home = ['<h2>Popular comparisons</h2><ul class="rel">' + "".join(
    f'<li><a href="{h}">{e(t)}</a></li>' for h, t in (
        ("/guides/best-value-12v-100ah-lifepo4-battery", "Best value 12V 100Ah LiFePO4 battery"),
        ("/guides/cheapest-lifepo4-battery-per-wh", "Cheapest LiFePO4 battery per watt-hour"),
        ("/guides/ecoflow-vs-bluetti-vs-jackery-vs-anker", "EcoFlow vs Bluetti vs Jackery vs Anker"),
        ("/guides/cheapest-power-station-per-wh", "Cheapest power station per watt-hour"),
        ("/guides/cheapest-protein-powder-per-gram", "Cheapest protein powder per gram"),
        ("/compare/litime-vs-redodo-lifepo4-batteries", "LiTime vs Redodo"),
        ("/guides/best-power-station-for-home-backup", "Best power station for home backup"),
        ("/guides/power-station-runtime-chart", "Power station runtime chart"),
        ("/guides/naked-whey-vs-gold-standard", "Naked Whey vs Gold Standard"))) + "</ul>"]
best_now = []
for sec_, head_ in (("batteries", "LiFePO4 batteries"), ("power", "Power stations"), ("protein", "Protein powder")):
    xs_ = sorted([x for x in DATA[sec_] if x.get("per") is not None and x.get("availability", "in") == "in"], key=lambda x: x["per"])[:3]
    best_now.append(f"<li><b>{head_}:</b> " + ", ".join(
        f'<a href="/products/{x["id"]}">{e(_name(x))}</a> (${x["per"]:.3f}/{UNIT[x["kind"]]}'
        + ")" + (f' <a class="btn sm" href="{e(x["url"])}" rel="sponsored nofollow noopener" target="_blank">BUY</a>' if x.get("url") else "") for x in xs_) + "</li>")
home.append('<h2>Best value right now</h2><ul class="rel">' + "".join(best_now) + "</ul>")
DIRECT = {"LiTime", "EcoFlow", "Bluetti", "Anker"}
mv = [c for c in COMPARE if c["type"] == "model" and DIRECT & {c["x"]["brand"], c["y"]["brand"]}][:12]
if mv:
    home.append('<h2>Model vs model</h2><ul class="rel">' +
                "".join(f'<li><a href="/compare/{c["slug"]}">{e(c["h1"])}</a></li>' for c in mv) + "</ul>")
for kind, head in home_kinds:
    home.append(f"<h2>{head}</h2><ul class=\"rel\">" +
                "".join(f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in GUIDES if g["kind"] == kind) + "</ul>")
home.append('<p><a href="/compare">All head-to-head comparisons</a> · <a href="/guides">All guides</a></p>')
hp = PUB / "index.html"
hp.write_text(replace_block(hp.read_text(), "home", "".join(home)))

# compare pages: clear old ones first, so a pair that no longer exists doesn't linger
CMP.mkdir(exist_ok=True)
for old_page in CMP.glob("*.html"):
    old_page.unlink()
for c in COMPARE:
    write(CMP / f'{c["slug"]}.html', brand_page(c) if c["type"] == "brand" else model_page(c))

cidx = ['<h1>Head-to-head comparisons</h1><p>Brand against brand and model against model, size for size, on what you pay per '
        'gram of protein or per watt-hour. Built from the same checked prices as our comparison tools.</p>']
for kind, head in (("bat", "LiFePO4 batteries"), ("pwr", "Portable power stations"), ("pro", "Protein powder")):
    cs = [c for c in COMPARE if c["kind"] == kind]
    if not cs:
        continue
    cidx.append(f"<h2>{head}</h2>")
    for t, sub in (("brand", "Brand vs brand"), ("model", "Model vs model")):
        sel = [c for c in cs if c["type"] == t]
        if sel:
            cidx.append(f'<h3>{sub}</h3><ul class="rel">' +
                        "".join(f'<li><a href="/compare/{c["slug"]}">{e(c["h1"])}</a></li>' for c in sel) + "</ul>")
write(CMP / "index.html", HEAD.format(title="Head-to-head comparisons: brand vs brand, model vs model",
                                      desc="LiFePO4 battery, power station and protein powder brands and models compared head to head on cost per watt-hour or per gram of protein.",
                                      canon=f"{SITE}/compare", ld="") + "".join(cidx) + FOOT)

for sec in DATA:
    build_category(sec)

# ---------------------------------------------------------------- one page per product

PROD = PUB / "products"
for old_page in PROD.glob("*.html"):
    old_page.unlink()
PRODUCTS = []
SCHEMA_AVAIL = {"in": "https://schema.org/InStock", "out": "https://schema.org/OutOfStock", "preorder": "https://schema.org/PreOrder"}


def prod_path(x):
    return f'/products/{x["id"]}'


def size_of(x):
    if x["kind"] == "pro":
        return f'{x["grams"]:,} g of protein ({x["servings"]} servings of {x["protein_per_serving_g"]} g)'
    return f'{x["watt_hours"]:,} Wh'


def per_txt(x):
    return f'${x["per"]:.3f}/{UNIT[x["kind"]]}'


for sec, allx in DATA.items():
    kind = KIND[sec]
    priced = sorted([y for y in allx if y.get("per") is not None], key=lambda y: y["per"])
    for x in priced:
        name = f'{x["brand"]} {x["name"]}'
        path = prod_path(x)
        unit_w = UNIT_WORD[kind]
        group, glabel = peers(x, allx)
        g_sorted = sorted(group, key=lambda y: y["per"])
        rank_all = priced.index(x) + 1
        rank_grp = g_sorted.index(x) + 1 if x in g_sorted else None
        med = median([y["per"] for y in group if y is not x]) if len(group) > 1 else None
        spec = {"bat": bat_spec, "pwr": pwr_spec}.get(kind, lambda y: f'{y["type"]}, {y["protein_per_serving_g"]} g protein per {y["serving_g"]} g scoop ({y["pct"]:.0f}%)')(x)
        stock = AVAIL.get(x["availability"], "") if x.get("availability") else ""
        title = f'{name} price per {UNIT[kind]}: {per_txt(x)}'
        desc = (f'{name}: {money(x["price"])} for {size_of(x)}, so {per_txt(x)}. '
                f'Ranked #{rank_all} of {len(priced)} {NOUN[kind][1]} we track by cost per {unit_w}.')
        cmp_line = ""
        if med:
            diff = (x["per"] - med) / med * 100
            cmp_line = (f'<p>Against other {e(glabel)} we track (typical cost <b>${med:.3f}/{UNIT[kind]}</b>), '
                        f'this costs about <b>{abs(diff):.0f}% {"less" if diff < 0 else "more"}</b> per {unit_w}'
                        + (f', ranking #{rank_grp} of {len(g_sorted)}.' if rank_grp else '.') + '</p>')
        cheaper = [y for y in g_sorted if y["per"] < x["per"] and y.get("availability", "in") == "in" and y is not x][:3]
        alt = ""
        if cheaper:
            alt = ('<h2>Cheaper per ' + unit_w + ' among ' + e(glabel) + '</h2><ul class="rel">' + "".join(
                f'<li><a href="{prod_path(y)}">{e(y["brand"])} {e(y["name"])}</a>: {per_txt(y)} ({money(y["price"])})</li>'
                for y in cheaper) + '</ul>')
        oos_alt = alt_html(x, allx)
        h2h = [c for c in COMPARE if c["type"] == "model" and (c["x"] is x or c["y"] is x)][:3]
        if len(h2h) < 3:
            h2h += [c for c in COMPARE if c["type"] == "brand" and c["kind"] == kind and x["brand"] in (c["a"], c["b"])][:3 - len(h2h)]
        h2h_html = ('<h2>Head to head</h2><ul class="rel">' + "".join(
            f'<li><a href="/compare/{c["slug"]}">{e(c["h1"])}</a></li>' for c in h2h) + '</ul>') if h2h else ""
        in_guides = [g for g in GUIDES if any(y is x for y in g["items"])][:6]
        rel = ('<h2>Where it appears</h2><ul class="rel">' + "".join(
            f'<li><a href="/guides/{g["slug"]}">{e(g["h1"])}</a></li>' for g in in_guides) +
            f'<li><a href="/{sec}">All {NOUN[kind][1]}, sortable</a></li></ul>')
        qa = [(f'How much does the {name} cost per {unit_w}?',
               f'{money(x["price"])} for {size_of(x)}, which is {per_txt(x)}, on {x.get("price_source") or x["brand"]}\'s site on {x.get("price_date", "")}.')]
        if med:
            qa.append((f'Is the {name} good value?',
                       f'It costs {per_txt(x)}. The typical price among other {glabel} we track is ${med:.3f}/{UNIT[kind]}, '
                       f'so it is about {abs(diff):.0f}% {"cheaper" if diff < 0 else "more expensive"} per {unit_w}.'))
        if cheaper:
            qa.append((f'What costs less per {unit_w} than the {name}?',
                       "; ".join(f'{y["brand"]} {y["name"]} at {per_txt(y)}' for y in cheaper) + "."))
        else:
            qa.append((f'What costs less per {unit_w} than the {name}?',
                       f'Nothing in stock among the {glabel} we track costs less per {unit_w}.'))
        faq_html = ('<h2>Questions</h2><div class="faq">' + "".join(f'<h3>{e(q)}</h3><p>{e(a)}</p>' for q, a in qa) + "</div>")
        offer = {"@type": "Offer", "price": f'{x["price"]:.2f}', "priceCurrency": "USD", "url": x["url"]}
        if x.get("availability") in SCHEMA_AVAIL:
            offer["availability"] = SCHEMA_AVAIL[x["availability"]]
        product_ld = {"@context": "https://schema.org", "@type": "Product", "name": name,
                      "brand": {"@type": "Brand", "name": x["brand"]}, "description": desc, "url": f"{SITE}{path}",
                      "offers": offer,
                      "additionalProperty": [{"@type": "PropertyValue", "name": f"Price per {unit_w}",
                                              "value": f'{x["per"]:.3f}', "unitText": f"USD per {UNIT[kind]}"}]}
        ld = ld_tag([
            {"@context": "https://schema.org", "@type": "WebPage", "name": title, "url": f"{SITE}{path}", "dateModified": TODAY.isoformat()},
            product_ld,
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/"},
                {"@type": "ListItem", "position": 2, "name": NOUN[kind][1].capitalize(), "item": f"{SITE}/{sec}"},
                {"@type": "ListItem", "position": 3, "name": name, "item": f"{SITE}{path}"}]},
            {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}])
        deal = x.get("deal")
        body = (f'<h1>{e(name)}: price per {e(UNIT[kind])}</h1>{share_row(path, title)}'
                f'<p class="pick"><b>{money(x["price"])}</b> for {e(size_of(x))} = <b>{per_txt(x)}</b>'
                f'{", about $" + format(x["per_25g"], ".2f") + " per 25 g of protein" if kind == "pro" else ""}.{" " + e(stock) + "." if stock else ""}</p>'
                f'<p>{e(spec)}.</p>'
                f'<p>Ranked <b>#{rank_all} of {len(priced)}</b> {e(NOUN[kind][1])} we track by cost per {unit_w}.</p>{cmp_line}'
                + oos_alt + (deal_body(deal) if deal else "") +
                f'<p><a class="btn" href="{e(x["url"])}" rel="nofollow sponsored noopener" target="_blank">{e(buy_text(x))} · {money(x["price"])}</a>'
                + "".join(f' <a class="btn alt" href="{e(o["url"])}" rel="nofollow sponsored noopener" target="_blank">{e(also_text(o))}</a>' for o in x.get("also", []))
                + '</p>'
                f'<p><small>Price checked {e(x.get("price_date", ""))} on {e(x.get("price_source") or x["brand"])}\'s own site. '
                f'Prices change, so check before you buy.'
                + (' This price is over 2 weeks old.' if pdate(x.get("price_date")) and (datetime.date.today() - pdate(x.get("price_date"))).days > 14 else "")
                + '</small></p>'
                f'{alt}{h2h_html}{faq_html}{rel}')
        write(PROD / f'{x["id"]}.html', HEAD.format(title=e(title), desc=e(desc), canon=SITE + path, ld=ld) + body + FOOT)
        PRODUCTS.append(x["id"])


# ---------------------------------------------------------------- header and dropdown menu, on every page

NAV_START = [("/protein", "Protein"), ("/batteries", "Batteries"), ("/power", "Power stations")]
NAV_END = [("/about", "About")]


def dropdowns():
    """The dropdown menus in the header, in order.
    Each is (label, paths it covers, sections); each section is (title, groups) and each group is
    (heading or None, [(href, link text), ...]).
    To add a section or a menu, add it here and re-run this script: every page gets it."""
    kinds = (("bat", "LiFePO4 batteries"), ("pwr", "Power stations"), ("pro", "Protein powder"))
    h2h = []
    for kind, head in kinds:
        links = [(f'/compare/{c["slug"]}', f'{c["a"]} vs {c["b"]}') for c in COMPARE if c["kind"] == kind and c["type"] == "brand"]
        if links:
            h2h.append((head, links))
    h2h.append((None, [("/compare", f"All {len(COMPARE)} head-to-heads, including model vs model")]))
    ranked_guides = []
    for kind, head in kinds:
        links = [(f'/guides/{g["slug"]}', g["h1"]) for g in GUIDES if g["kind"] == kind]
        if links:
            ranked_guides.append((head, links))
    ranked_guides.append((None, [("/guides", "All ranked guides")]))
    return [("Head to Head & Guides", ("/compare", "/guides"),
             [("Head to Head", h2h), ("Ranked Guides", ranked_guides)])]


def header_html(current):
    def link(href, text):
        cur = " aria-current=page" if href == current else ""
        return f'<a href="{href}"{cur}>{e(text)}</a>'
    menus = []
    for label, covers, sections in dropdowns():
        cur = " current" if current in covers else ""
        body = ""
        for title, groups in sections:
            body += f'<p class="dd-t">{e(title)}</p>'
            for head, links in groups:
                if head:
                    body += f'<p class="dd-h">{e(head)}</p>'
                body += "".join(link(h, t) for h, t in links)
        menus.append(f'<details class="dd{cur}"><summary>{e(label)}</summary><div class="dd-menu">{body}</div></details>')
    return ('<header><a class="logo" href="/"><img src="/logo.svg" width="28" height="28" alt="">PricePerBuck</a><nav>'
            + "".join(link(h, t) for h, t in NAV_START) + "".join(menus) + "".join(link(h, t) for h, t in NAV_END)
            + "</nav></header>")


HEADER_RE = re.compile(r"<header>.*?</header>", re.S)
SHARE_JS = '<script src="/share.js" defer></script>'
for f in sorted([*PUB.glob("*.html"), *OUT.glob("*.html"), *CMP.glob("*.html"), *PROD.glob("*.html")]):
    rel = f.relative_to(PUB).with_suffix("").as_posix()
    if rel == "index":
        current = "/"
    elif rel.startswith("guides/"):
        current = "/guides"
    elif rel.startswith("compare/"):
        current = "/compare"
    else:
        current = "/" + rel
    t = f.read_text()
    if not HEADER_RE.search(t):
        continue
    t = HEADER_RE.sub(lambda m: header_html(current), t, count=1)
    if SHARE_JS not in t:   # share.js also opens and closes the dropdown
        t = t.replace("</footer>", "</footer>\n" + SHARE_JS, 1)
    f.write_text(t)


# ---------------------------------------------------------------- sitemap with real change dates

paths = (["", "protein", "batteries", "power", "guides", "compare"] + [f'guides/{g["slug"]}' for g in GUIDES]
         + [f'compare/{c["slug"]}' for c in COMPARE] + [f"products/{i}" for i in PRODUCTS] + ["about", "privacy"])


def file_for(p):
    if p == "":
        return PUB / "index.html"
    f = PUB / f"{p}.html"
    return f if f.exists() else PUB / p / "index.html"


LM = ROOT / "lastmod.json"
old = json.loads(LM.read_text()) if LM.exists() else {}
new = {}
for p in paths:
    h = hashlib.sha256(file_for(p).read_bytes()).hexdigest()[:16]
    prev = old.get(p)
    new[p] = prev if prev and prev[0] == h else [h, TODAY.isoformat()]
LM.write_text(json.dumps(new, indent=1, sort_keys=True) + "\n")

sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
sm += "".join(f"  <url><loc>{SITE}/{p}</loc><lastmod>{new[p][1]}</lastmod></url>\n" for p in paths)
sm += "</urlset>\n"
(PUB / "sitemap.xml").write_text(sm)
print(f"{len(GUIDES)} guides, {len(COMPARE)} comparisons, "
      f"{sum(len(v) for v in DEAL.values())} Good Buys and Catches; sitemap has {len(paths)} URLs")
for g in GUIDES:
    print(f'  {len(g["items"]):2d} items  /guides/{g["slug"]}')
for c in COMPARE:
    print(f'  /compare/{c["slug"]}')
for sec, cs in DEAL.items():
    for i, c in cs.items():
        print(f"  {c['type']:5} {sec}: {i} ({c['pct']}% below)")

# ---------------------------------------------------------------- owner dashboard data (src/owner_data.json)
import runpy
runpy.run_path(str(ROOT / "scripts" / "owner_data.py"), run_name="__main__")
