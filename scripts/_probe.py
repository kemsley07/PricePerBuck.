import sys; sys.path.insert(0, "scripts")
import importlib.util
spec = importlib.util.spec_from_file_location("pc", "scripts/price_check.py")
src = open("scripts/price_check.py").read().split("hist = json.loads")[0]
ns = {"__file__": "scripts/price_check.py"}; exec(src, ns)
for u in ["https://www.vitaminshoppe.com/p/-/d4-3005", "https://www.vitacost.com/products/dymatize-iso100-hydrolyzed-100-whey-protein-isolate-gourmet-vanilla-5-lb-2-3-kg-66697"]:
    try: print("LD", u, ns["fetch_ld"](u))
    except Exception as e: print("LDFAIL", u, e)
