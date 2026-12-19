// Sends www.priceperbuck.com to priceperbuck.com with a permanent redirect,
// so search engines index one copy of each page. Everything else is served
// straight from the static files in ./public. A model-vs-model page disappears
// when a cheaper model takes its place, so a missing /compare/ page sends
// visitors to the list of comparisons instead of a dead end.
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.hostname === "www.priceperbuck.com") {
      url.hostname = "priceperbuck.com";
      return Response.redirect(url.toString(), 301);
    }
    const res = await env.ASSETS.fetch(request);
    if (res.status === 404 && url.pathname.startsWith("/compare/")) {
      return Response.redirect(`${url.origin}/compare`, 301);
    }
    return res;
  },
};
