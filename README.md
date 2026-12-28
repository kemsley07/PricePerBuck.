# PricePerBuck.
## Guides
Prices on products with a "check" entry are refreshed weekly by .github/workflows/price-check.yml (scripts/price_check.py), which also appends to public/price_history.json.

Run `python3 build_guides.py` after editing protein.json, batteries.json or power.json to rebuild /guides and sitemap.xml.

Good Buy and The Catch labels are worked out in build_guides.py (`deal_for`, `catches_of`); thresholds are `GOOD_BELOW` and `CATCH_BELOW`.
The header, including the Head to Head dropdown, is written into every page by build_guides.py. To add a dropdown or a link, edit `dropdowns()` (sections "Head to Head" and "Ranked Guides"), or `NAV_START` / `NAV_END`, and re-run it.

## Owner dashboard
`/owner` is a private dashboard: every product with its affiliate link and network, when its price was last checked, store clicks, visits, top pages and sources, and site health. It opens only with the owner key, a Cloudflare secret named `OWNER_KEY` on this Worker (never commit it). An optional secret `AWIN_TOKEN` adds Awin's clicks, sales and commission.
Visits and store clicks are counted by `share.js` and `src/worker.js` into a Durable Object (`Stats`). Product and site-health data is `src/owner_data.json`, rebuilt by `scripts/owner_data.py` at the end of `build_guides.py`.

## Affiliate links
`docs/affiliate-checklist.md` lists every product that still has a plain store link (paid only through Sovrn), by brand. When a brand approves you, fill its line in `scripts/affiliate_swaps.json` (Awin: `mid`; other networks: a `link` template with `{url}`), set `enabled` to true, then run `python3 scripts/apply_affiliates.py && python3 build_guides.py`.

## Price sources
A `check` entry is read weekly. Shopify stores use `{"url", "variant"}`; any other store uses `{"type": "ldjson", "url", "sku"}`, which reads the page's schema.org Product markup. Sunwarrior blocks the price bot, so its prices are entered by hand.
