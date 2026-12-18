// The product list is pre-rendered into the page by build_guides.py, so it works without JavaScript and
// search engines see every product. This script adds sorting, filters, your own prices and share links on top.
const list = document.getElementById('list');
const brandSel = document.getElementById('brand');
const note = document.getElementById('note');
const resort = document.getElementById('resort');
const protein = KIND === 'protein';
const $ = id => document.getElementById(id);
let rows = [], filter = 'all', sortKey = 'cost';

// Same id rule as build_guides.py pid()
const slug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');

const cost = r => {
  const price = parseFloat(r.input.value);
  const units = protein ? r.p.protein_per_serving_g * r.p.servings : r.p.watt_hours;
  return price > 0 && units > 0 ? price / units : null;
};
const num = id => { const e = $(id); const v = e ? parseFloat(e.value) : NaN; return v > 0 ? v : null; };
const on = id => { const e = $(id); return !!(e && e.checked); };

// Does a battery fit in the space? Height must fit as-is; length and width may swap.
function fits(p, L, W, H) {
  if (!p.dims_in) return null;
  const [l, w, h] = p.dims_in;
  if (H && h > H) return false;
  if (!L && !W) return true;
  const a = L || Infinity, b = W || Infinity;
  return (l <= a && w <= b) || (w <= a && l <= b);
}

function show(r) {
  const c = cost(r);
  r.out.textContent = c === null ? '–' : '$' + c.toFixed(3);
}

const group = p => {
  if (protein) return p.type;
  if (KIND === 'batteries') return String(p.voltage);
  return p.watt_hours < 500 ? 'small' : p.watt_hours < 1500 ? 'mid' : 'large';
};

function val(r) {
  const p = r.p;
  switch (sortKey) {
    case 'cost': return cost(r) ?? Infinity;
    case 'pct': return -p.protein_per_serving_g / p.serving_g;
    case 'wh': return -p.watt_hours;
    case 'watts': return -p.output_watts;
    case 'weight': return p.weight_lb ?? Infinity;
    case 'whlb': return p.weight_lb ? -p.watt_hours / p.weight_lb : Infinity;
    case 'amps': return -(p.bms_a ?? 0);
    case 'warranty': return -(p.warranty_years ?? 0);
    default: return -p.amp_hours;
  }
}

function render() {
  const L = num('fitL'), W = num('fitW'), H = num('fitH'), amps = num('minAmps');
  let unknownSize = 0, unknownAmps = 0;
  const shown = rows.filter(({ p }) => {
    if (filter !== 'all' && group(p) !== filter) return false;
    if (brandSel && brandSel.value && p.brand !== brandSel.value) return false;
    if (on('instock') && p.availability && p.availability !== 'in') return false;
    if (on('fBt') && !(p.bluetooth || p.app)) return false;
    if (on('fHeat') && !p.heated) return false;
    if (on('fCold') && !(p.heated || p.low_temp_cutoff)) return false;
    if (on('fComms') && !p.comms) return false;
    if (on('fLfp') && p.chemistry !== 'LiFePO4') return false;
    if (L || W || H) {
      const f = fits(p, L, W, H);
      if (f === null) { unknownSize++; return false; }
      if (!f) return false;
    }
    if (amps) {
      if (!p.bms_a) { unknownAmps++; return false; }
      if (p.bms_a < amps) return false;
    }
    return true;
  });
  list.replaceChildren(...[...shown].sort((a, b) => val(a) - val(b) || 0).map(r => r.li));
  if (!shown.length) {
    const li = document.createElement('li');
    li.textContent = 'Nothing matches these filters yet.';
    list.append(li);
  }
  if (note) {
    const bits = [];
    if (unknownSize) bits.push(`${unknownSize} hidden because the brand doesn't publish dimensions`);
    if (unknownAmps) bits.push(`${unknownAmps} hidden because the brand doesn't publish a continuous amp rating`);
    note.textContent = bits.length ? bits.join('; ') + '.' : '';
  }
  if (resort) resort.hidden = true;
}

// Open a shared link: #p-<id> scrolls to a product, #good-<id> opens its Good Buy, #catch-<id> opens its catch.
// An older #catch- link to a product that is now a Good Buy (or the other way round) opens whichever it has.
function openFromHash() {
  const m = location.hash.match(/^#(p|catch|good)-([a-z0-9-]+)$/);
  if (!m) return;
  const r = rows.find(r => r.li.dataset.id === m[2]);
  if (!r) return;
  if (!list.contains(r.li)) { // a filter hides it: clear filters so the shared item shows
    filter = 'all';
    for (const b of $('filters').children) b.setAttribute('aria-pressed', b.dataset.f === 'all');
    if (brandSel) brandSel.value = '';
    const more = $('more');
    if (more) for (const i of more.querySelectorAll('input')) { if (i.type === 'checkbox') i.checked = false; else i.value = ''; }
    render();
  }
  for (const li of list.querySelectorAll('.hl')) li.classList.remove('hl');
  r.li.classList.add('hl');
  const d = m[1] !== 'p' && r.li.querySelector('details.deal');
  if (d) d.open = true;
  (d || r.li).scrollIntoView({ block: 'start' });
}

fetch('/' + KIND + '.json').then(r => r.json()).then(data => {
  const byId = new Map([...list.querySelectorAll(':scope > li[data-id]')].map(li => [li.dataset.id, li]));
  rows = data.map(p => {
    const li = byId.get(slug(p.brand + ' ' + p.name));
    if (!li) return null;
    const r = { p, li, input: li.querySelector('input'), out: li.querySelector('.unit b') };
    r.input.addEventListener('input', () => { show(r); if (resort && sortKey === 'cost') resort.hidden = false; });
    return r;
  }).filter(Boolean);
  if (brandSel) for (const b of [...new Set(data.map(p => p.brand))].sort()) brandSel.append(new Option(b, b));
  render();
  openFromHash();
}).catch(() => {}); // the pre-rendered list stays as it is

window.addEventListener('hashchange', openFromHash);

$('filters').addEventListener('click', e => {
  if (!e.target.dataset.f) return;
  filter = e.target.dataset.f;
  for (const b of e.currentTarget.children) b.setAttribute('aria-pressed', b === e.target);
  render();
});
$('sortbar').addEventListener('click', e => {
  const b = e.target.closest('[data-sort]');
  if (!b) return;
  sortKey = b.dataset.sort;
  for (const x of e.currentTarget.querySelectorAll('[data-sort]')) x.setAttribute('aria-pressed', x === b);
  render();
});
if (resort) resort.addEventListener('click', render);
if (brandSel) brandSel.addEventListener('change', render);
const more = $('more');
if (more) {
  more.addEventListener('change', render);
  more.addEventListener('input', render);
}
