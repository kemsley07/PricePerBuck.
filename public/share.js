// Sharing and the header dropdown, on every page.
//
// Share: any button with data-share="/path#anchor" shares that exact listing, list, Good Buy or catch.
// On a phone it opens the phone's own share sheet straight away (WhatsApp, Messages and so on).
// On a computer it opens a small menu: WhatsApp, Facebook, X, Telegram, email or copy the link.
(() => {
  const ICON = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M18 16a3 3 0 0 0-2.4 1.2l-6.7-3.4a3 3 0 0 0 0-1.6l6.7-3.4A3 3 0 1 0 15 7l-6.7 3.4a3 3 0 1 0 0 3.2L15 17a3 3 0 1 0 3-1z"/></svg>';
  for (const b of document.querySelectorAll('[data-share]')) b.insertAdjacentHTML('afterbegin', ICON);

  const touch = matchMedia('(pointer: coarse)').matches;
  let menu = null, menuFor = null;

  function closeMenu() {
    if (menu) { menu.remove(); menu = null; }
    if (menuFor) { menuFor.setAttribute('aria-expanded', 'false'); menuFor = null; }
  }

  async function copy(url, b) {
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      window.prompt('Copy this link:', url);
      return;
    }
    if (!b) return;
    b.classList.add('copied');
    const label = b.querySelector('.lbl') || b;
    const old = label.textContent;
    label.textContent = 'Link copied';
    setTimeout(() => { label.textContent = old; b.classList.remove('copied'); }, 1800);
  }

  function openMenu(b, data) {
    closeMenu();
    const msg = (data.text ? data.text + ' ' : (data.title ? data.title + ' ' : '')) + data.url;
    const q = encodeURIComponent;
    const links = [
      ['WhatsApp', 'https://wa.me/?text=' + q(msg)],
      ['Facebook', 'https://www.facebook.com/sharer/sharer.php?u=' + q(data.url)],
      ['X', 'https://twitter.com/intent/tweet?text=' + q(data.text || data.title) + '&url=' + q(data.url)],
      ['Telegram', 'https://t.me/share/url?url=' + q(data.url) + '&text=' + q(data.text || data.title)],
      ['Email', 'mailto:?subject=' + q(data.title) + '&body=' + q(msg)],
    ];
    menu = document.createElement('div');
    menu.className = 'share-menu';
    menu.setAttribute('role', 'menu');
    for (const [name, href] of links) {
      const a = document.createElement('a');
      a.href = href;
      a.textContent = name;
      a.setAttribute('role', 'menuitem');
      if (!href.startsWith('mailto:')) { a.target = '_blank'; a.rel = 'noopener'; }
      a.addEventListener('click', () => setTimeout(closeMenu, 0));
      menu.append(a);
    }
    const c = document.createElement('button');
    c.type = 'button';
    c.textContent = 'Copy link';
    c.setAttribute('role', 'menuitem');
    c.addEventListener('click', async () => { await copy(data.url, b); closeMenu(); });
    menu.append(c);
    if (navigator.share) {
      const more = document.createElement('button');
      more.type = 'button';
      more.textContent = 'More…';
      more.setAttribute('role', 'menuitem');
      more.addEventListener('click', () => { closeMenu(); navigator.share(data).catch(() => {}); });
      menu.append(more);
    }
    document.body.append(menu);
    const r = b.getBoundingClientRect();
    const w = menu.offsetWidth;
    menu.style.top = (window.scrollY + r.bottom + 4) + 'px';
    menu.style.left = Math.max(8, Math.min(window.scrollX + r.left, window.scrollX + document.documentElement.clientWidth - w - 8)) + 'px';
    menuFor = b;
    b.setAttribute('aria-expanded', 'true');
    menu.querySelector('a').focus({ preventScroll: true });
  }

  document.addEventListener('click', async e => {
    const b = e.target.closest('[data-share]');
    if (!b) {
      if (menu && !menu.contains(e.target)) closeMenu();
      return;
    }
    e.preventDefault();
    if (menuFor === b) { closeMenu(); return; }
    const url = new URL(b.dataset.share || location.pathname, location.origin).href;
    const data = { title: b.dataset.title || document.title, url };
    if (b.dataset.text) data.text = b.dataset.text;
    if (touch && navigator.share && (!navigator.canShare || navigator.canShare(data))) {
      try { await navigator.share(data); return; } catch (err) { if (err.name === 'AbortError') return; }
    }
    openMenu(b, data);
  });

  // Header dropdowns: only one open at a time; close on a click outside or Escape.
  const dds = [...document.querySelectorAll('details.dd')];
  for (const d of dds) d.addEventListener('toggle', () => { if (d.open) for (const o of dds) if (o !== d) o.open = false; });
  document.addEventListener('click', e => { for (const d of dds) if (d.open && !d.contains(e.target)) d.open = false; });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (menu) { const b = menuFor; closeMenu(); b && b.focus(); }
    for (const d of dds) if (d.open) { d.open = false; d.querySelector('summary').focus(); }
  });
})();

// Visit and store-click counts for the site owner's dashboard. No cookies and nothing about
// you is stored: just the page, the site that sent you and your country, added up by day.
// The owner can switch counting off for their own browser on the dashboard.
(() => {
  try { if (localStorage.getItem('ppb-owner') === '1') return; } catch {}
  if (!navigator.sendBeacon || location.pathname.startsWith('/owner')) return;
  const send = (u, d) => { try { navigator.sendBeacon(u, JSON.stringify(d)); } catch {} };
  send('/api/hit', { p: location.pathname, r: document.referrer });
  const out = e => {
    if (e.type === 'auxclick' && e.button !== 1) return;
    const a = e.target.closest && e.target.closest('a[href]');
    if (!a || !/^https?:/.test(a.href) || a.host === location.host) return;
    if (a.closest('.share-menu')) return;
    const row = a.closest('[data-id]');
    send('/api/click', { h: a.href, p: location.pathname, id: row ? row.dataset.id : '' });
  };
  document.addEventListener('click', out, true);
  document.addEventListener('auxclick', out, true);
})();
