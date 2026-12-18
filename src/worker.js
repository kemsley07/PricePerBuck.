// Sends www.priceperbuck.com to priceperbuck.com with a permanent redirect,
// so search engines index one copy of each page. Everything else is served
// straight from the static files in ./public.
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.hostname === "www.priceperbuck.com") {
      url.hostname = "priceperbuck.com";
      return Response.redirect(url.toString(), 301);
    }
    return env.ASSETS.fetch(request);
  },
};
