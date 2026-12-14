# PricePerBuck.
## Guides
Prices on products with a "check" entry are refreshed weekly by .github/workflows/price-check.yml (scripts/price_check.py), which also appends to public/price_history.json.

Run `python3 build_guides.py` after editing protein.json, batteries.json or power.json to rebuild /guides and sitemap.xml.
