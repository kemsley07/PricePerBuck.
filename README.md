# PricePerBuck.
## Guides
Prices on products with a "check" entry are refreshed weekly by .github/workflows/price-check.yml (scripts/price_check.py), which also appends to public/price_history.json.

Run `python3 build_guides.py` after editing protein.json, batteries.json or power.json to rebuild /guides and sitemap.xml.

Good Buy and The Catch labels are worked out in build_guides.py (`deal_for`, `catches_of`); thresholds are `GOOD_BELOW` and `CATCH_BELOW`.
The header, including the Head to Head dropdown, is written into every page by build_guides.py. To add a dropdown or a link, edit `dropdowns()` (sections "Head to Head" and "Ranked Guides"), or `NAV_START` / `NAV_END`, and re-run it.

## Owner dashboard
`/owner` is a private dashboard: every product with its affiliate link and network, when its price was last checked, store clicks, visits, top pages and sources, and site health. It opens only with the owner key, a Cloudflare secret named `OWNER_KEY` on this Worker (never commit it). An optional secret `AWIN_TOKEN` adds Awin's clicks, sales and commission.
Visits and store clicks are counted by `share.js` and `src/worker.js` into a Durable Object (`Stats`). Product and site-health data is `src/owner_data.json`, rebuilt by `scripts/owner_data.py` at the end of `build_guides.py`.
