// Sends www.priceperbuck.com to priceperbuck.com with a permanent redirect,
// so search engines index one copy of each page. Everything else is served
// straight from the static files in ./public. A model-vs-model page disappears
// when a cheaper model takes its place, so a missing /compare/ page sends
// visitors to the list of comparisons instead of a dead end.
//
// Owner dashboard:
//   POST /api/hit    a page view (sent by share.js, no cookies, nothing personal kept)
//   POST /api/click  a click out to a store (sent by share.js)
//   GET  /owner      the dashboard page (holds no data itself)
//   GET  /api/owner  the dashboard data, only with the owner key
// Counts live in a Durable Object (Stats, below). The owner key is a Cloudflare secret
// named OWNER_KEY that the owner sets in the dashboard; it is never in this repo.
// An optional secret AWIN_TOKEN adds Awin's own clicks, sales and commission.
import { DurableObject } from "cloudflare:workers";
import SITE from "./owner_data.json";
import OWNER_PAGE from "./owner.html";

const AWIN_PUBLISHER = "3187066";
const BOT = /bot|crawl|spider|slurp|headless|lighthouse|preview|facebookexternalhit|python|curl|wget|httpclient|monitor|scan|fetch/i;
const KNOWN = new Set(SITE.products.map(p => p.id));
const OUR_HOSTS = new Set(["priceperbuck.com", "www.priceperbuck.com"]);

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.hostname === "www.priceperbuck.com") {
      url.hostname = "priceperbuck.com";
      return Response.redirect(url.toString(), 301);
    }
    if (url.pathname.startsWith("/api/")) return api(request, env, ctx, url);
    if (url.pathname === "/owner" || url.pathname === "/owner/") {
      return new Response(OWNER_PAGE, {
        headers: {
          "content-type": "text/html; charset=utf-8",
          "cache-control": "no-store",
          "x-robots-tag": "noindex, nofollow",
          "referrer-policy": "no-referrer",
        },
      });
    }
    const res = await env.ASSETS.fetch(request);
    if (res.status === 404 && url.pathname.startsWith("/compare/")) {
      return Response.redirect(`${url.origin}/compare`, 301);
    }
    return res;
  },
};

// ---------------------------------------------------------------- API

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", "x-robots-tag": "noindex" },
  });

const today = () => new Date().toISOString().slice(0, 10);
const stats = env => env.STATS.get(env.STATS.idFromName("stats"));

async function body(request) {
  const text = await request.text();
  if (text.length > 4000) return null;
  try { return JSON.parse(text); } catch { return null; }
}

async function api(request, env, ctx, url) {
  const ua = request.headers.get("user-agent") || "";
  const cc = (request.cf && request.cf.country) || "??";

  if (url.pathname === "/api/hit" && request.method === "POST") {
    const b = await body(request);
    if (b && typeof b.p === "string" && !BOT.test(ua) && ua) {
      const path = b.p.slice(0, 200).replace(/\.html$/, "").replace(/(.)\/$/, "$1");
      const src = source(typeof b.r === "string" ? b.r : "");
      ctx.waitUntil(stats(env).hit(today(), path, src, cc));
    }
    return new Response(null, { status: 204 });
  }

  if (url.pathname === "/api/click" && request.method === "POST") {
    const b = await body(request);
    if (b && typeof b.h === "string" && !BOT.test(ua) && ua) {
      const product = match(b.h, typeof b.id === "string" ? b.id : "", typeof b.p === "string" ? b.p : "");
      const page = (typeof b.p === "string" ? b.p : "").slice(0, 200);
      ctx.waitUntil(stats(env).click(today(), product, page, cc, Date.now()));
    }
    return new Response(null, { status: 204 });
  }

  if (url.pathname === "/api/owner" && request.method === "GET") {
    if (!env.OWNER_KEY) return json({ setup: true }, 503);
    const s = stats(env);
    if (await s.locked()) return json({ error: "Too many wrong keys. Try again in an hour." }, 429);
    const given = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
    if (!(await same(given, env.OWNER_KEY))) {
      await s.failed();
      return json({ error: "Wrong key" }, 401);
    }
    const days = Math.min(Math.max(parseInt(url.searchParams.get("days") || "30", 10) || 30, 1), 365);
    const [report, awin] = await Promise.all([s.report(days), awinReport(env, days)]);
    return json({ site: SITE, stats: report, awin, days });
  }

  return json({ error: "Not found" }, 404);
}

async function same(a, b) {
  const enc = new TextEncoder();
  const [x, y] = await Promise.all([crypto.subtle.digest("SHA-256", enc.encode(a)), crypto.subtle.digest("SHA-256", enc.encode(b))]);
  return crypto.subtle.timingSafeEqual(x, y);
}

// Where a visit came from: "direct", "internal" (another page of ours), or the referring site.
function source(ref) {
  if (!ref) return "direct";
  let h;
  try { h = new URL(ref).hostname.toLowerCase(); } catch { return "direct"; }
  if (OUR_HOSTS.has(h)) return "internal";
  h = h.replace(/^(www|m|l|lm)\./, "");
  if (/(^|\.)google\./.test(h)) return "Google";
  if (/(^|\.)bing\.com$/.test(h)) return "Bing";
  if (h === "duckduckgo.com") return "DuckDuckGo";
  if (/(^|\.)yahoo\./.test(h)) return "Yahoo";
  if (/(^|\.)(reddit\.com|redd\.it)$/.test(h)) return "Reddit";
  if (/(^|\.)(facebook\.com|fb\.com)$/.test(h)) return "Facebook";
  if (/(^|\.)(pinterest\.[a-z.]+|pin\.it)$/.test(h)) return "Pinterest";
  if (/(^|\.)(t\.co|x\.com|twitter\.com)$/.test(h)) return "X";
  if (/(^|\.)(chatgpt\.com|openai\.com)$/.test(h)) return "ChatGPT";
  if (/(^|\.)perplexity\.ai$/.test(h)) return "Perplexity";
  return h.slice(0, 80);
}

function norm(u) {
  try {
    const x = new URL(u);
    return (x.hostname.replace(/^www\./, "") + x.pathname.replace(/\/+$/, "")).toLowerCase();
  } catch { return ""; }
}

// Which product a clicked link belongs to. Tracking links are matched by their own address and by
// where they send people (Sovrn's script can rewrite a link to redirect.viglink.com?u=... on click).
function match(href, id, page) {
  // Every Awin link shares the same address before the "?", so a tracking link is matched by where it
  // sends people; only a plain link (or a short link like sovrn.co/abc) is matched by its own address.
  const tries = [];
  try {
    const q = new URL(href).searchParams;
    for (const k of ["u", "ued", "murl", "url"]) if (q.get(k)) tries.push(q.get(k));
  } catch {}
  if (!tries.length) tries.push(href);
  // The listing row a link sits in names its product exactly (a few sizes share one store page),
  // then the product page it was clicked on, then the link itself.
  if (KNOWN.has(id)) return id;
  const m = /^\/products\/([a-z0-9-]+)/.exec(page);
  if (m && KNOWN.has(m[1])) return m[1];
  for (const t of tries) {
    const hit = SITE.link_index[norm(t)];
    if (hit) return hit;
  }
  try { return "other:" + new URL(tries[tries.length - 1]).hostname.replace(/^www\./, "").slice(0, 80); }
  catch { return "other:unknown"; }
}

async function awinReport(env, days) {
  if (!env.AWIN_TOKEN) return { connected: false };
  const end = new Date();
  const start = new Date(end.getTime() - (days - 1) * 86400000);
  const d = x => x.toISOString().slice(0, 10);
  const api = `https://api.awin.com/publishers/${AWIN_PUBLISHER}/reports/advertiser?startDate=${d(start)}&endDate=${d(end)}&region=US&timezone=UTC`;
  try {
    const r = await fetch(api, { headers: { authorization: `Bearer ${env.AWIN_TOKEN}` } });
    if (!r.ok) return { connected: true, error: `Awin answered ${r.status}` };
    return { connected: true, rows: await r.json() };
  } catch (e) {
    return { connected: true, error: String(e).slice(0, 200) };
  }
}

// ---------------------------------------------------------------- counts

export class Stats extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(`
      CREATE TABLE IF NOT EXISTS views (day TEXT, path TEXT, n INTEGER, PRIMARY KEY (day, path));
      CREATE TABLE IF NOT EXISTS sources (day TEXT, source TEXT, n INTEGER, PRIMARY KEY (day, source));
      CREATE TABLE IF NOT EXISTS countries (day TEXT, cc TEXT, n INTEGER, PRIMARY KEY (day, cc));
      CREATE TABLE IF NOT EXISTS clicks (day TEXT, product TEXT, n INTEGER, PRIMARY KEY (day, product));
      CREATE TABLE IF NOT EXISTS click_log (ts INTEGER, product TEXT, page TEXT, cc TEXT);
      CREATE TABLE IF NOT EXISTS fails (hour INTEGER PRIMARY KEY, n INTEGER);
    `);
  }

  add(table, col, day, key) {
    this.sql.exec(`INSERT INTO ${table} (day, ${col}, n) VALUES (?, ?, 1) ON CONFLICT (day, ${col}) DO UPDATE SET n = n + 1`, day, key);
  }

  // A visit is a page view that didn't come from another of our pages.
  hit(day, path, src, cc) {
    this.add("views", "path", day, path);
    if (src !== "internal") {
      this.add("sources", "source", day, src);
      this.add("countries", "cc", day, cc);
    }
  }

  click(day, product, page, cc, ts) {
    this.add("clicks", "product", day, product);
    this.sql.exec("INSERT INTO click_log VALUES (?, ?, ?, ?)", ts, product, page, cc);
    this.sql.exec("DELETE FROM click_log WHERE ts < (SELECT ts FROM click_log ORDER BY ts DESC LIMIT 1 OFFSET 299)");
  }

  hour() { return Math.floor(Date.now() / 3600000); }

  locked() {
    const r = this.sql.exec("SELECT n FROM fails WHERE hour = ?", this.hour()).toArray();
    return r.length > 0 && r[0].n >= 30;
  }

  failed() {
    this.sql.exec("INSERT INTO fails VALUES (?, 1) ON CONFLICT (hour) DO UPDATE SET n = n + 1", this.hour());
    this.sql.exec("DELETE FROM fails WHERE hour < ?", this.hour() - 24);
  }

  report(days) {
    const since = new Date(Date.now() - (days - 1) * 86400000).toISOString().slice(0, 10);
    const keep = new Date(Date.now() - 400 * 86400000).toISOString().slice(0, 10);
    for (const t of ["views", "sources", "countries", "clicks"]) this.sql.exec(`DELETE FROM ${t} WHERE day < ?`, keep);
    const q = (s, ...a) => this.sql.exec(s, ...a).toArray();
    const first = q("SELECT MIN(day) AS d FROM views")[0];
    return {
      since,
      counting_since: first ? first.d : null,
      daily: q(`SELECT day,
                  (SELECT COALESCE(SUM(n),0) FROM views v WHERE v.day = d.day) AS views,
                  (SELECT COALESCE(SUM(n),0) FROM sources s WHERE s.day = d.day) AS visits,
                  (SELECT COALESCE(SUM(n),0) FROM clicks c WHERE c.day = d.day) AS clicks
                FROM (SELECT day FROM views WHERE day >= ? UNION SELECT day FROM clicks WHERE day >= ?) d
                ORDER BY day`, since, since),
      pages: q("SELECT path, SUM(n) AS n FROM views WHERE day >= ? GROUP BY path ORDER BY n DESC LIMIT 100", since),
      sources: q("SELECT source, SUM(n) AS n FROM sources WHERE day >= ? GROUP BY source ORDER BY n DESC LIMIT 50", since),
      countries: q("SELECT cc, SUM(n) AS n FROM countries WHERE day >= ? GROUP BY cc ORDER BY n DESC LIMIT 50", since),
      clicks: q("SELECT product, SUM(n) AS n FROM clicks WHERE day >= ? GROUP BY product ORDER BY n DESC", since),
      clicks_all_time: q("SELECT product, SUM(n) AS n FROM clicks GROUP BY product"),
      recent_clicks: q("SELECT ts, product, page, cc FROM click_log ORDER BY ts DESC LIMIT 50"),
    };
  }
}
