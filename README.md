# PricePerBuck.
## Guides
Prices on products with a "check" entry are refreshed weekly by .github/workflows/price-check.yml (scripts/price_check.py), which also appends to public/price_history.json.

Run `python3 build_guides.py` after editing protein.json, batteries.json or power.json to rebuild /guides and sitemap.xml.

Good Buy and The Catch labels are worked out in build_guides.py (`deal_for`, `catches_of`); thresholds are `GOOD_BELOW` and `CATCH_BELOW`.
The header, including the Head to Head dropdown, is written into every page by build_guides.py. To add a dropdown or a link, edit `dropdowns()` (sections "Head to Head" and "Ranked Guides"), or `NAV_START` / `NAV_END`, and re-run it.
