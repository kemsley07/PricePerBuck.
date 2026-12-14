const list = document.getElementById('list');
const sort = document.getElementById('sort');
const brandSel = document.getElementById('brand');
const note = document.getElementById('note');
const protein = KIND === 'protein';
const $ = id => document.getElementById(id);
let rows = [], filter = 'all';

const cost = r => {
  const price = parseFloat(r.input.value);
  const units = protein ? r.p.protein_per_serving_g * r.p.servings : r.p.watt_hours;
  return price > 0 && units > 0 ? price / units : null;
};
const el = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text) e.textContent = text;
  if (cls) e.className = cls;
  return e;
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

function chips(p) {
  const c = [];
  if (p.availability === 'preorder') c.push(['Pre-order', 'warn']);
  if (p.availability === 'out') c.push(['Sold out at check', 'warn']);
  if (p.bms_a) c.push([`${p.bms_a}A continuous`]);
  if (p.weight_lb) c.push([`${p.weight_lb} lb`]);
  if (p.dims_in) c.push([p.dims_in.join(' × ') + ' in']);
  if (p.chemistry) c.push([p.chemistry]);
  if (p.bluetooth) c.push(['Bluetooth app']);
  if (p.app) c.push(['Phone app']);
  if (p.heated) c.push(['Self-heating']);
  else if (p.low_temp_cutoff) c.push(['Low-temp charge cutoff']);
  if (p.ip) c.push([p.ip]);
  if (p.comms) c.push([p.comms]);
  if (p.warranty_years) c.push([`${p.warranty_years}-yr warranty${p.warranty_note ? ' (' + p.warranty_note + ')' : ''}`]);
  return c;
}

function render() {
  const val = r => {
    if (sort.value === 'cost') return cost(r) ?? Infinity;
    if (sort.value === 'pct') return -r.p.protein_per_serving_g / r.p.serving_g;
    if (sort.value === 'wh') return -r.p.watt_hours;
    if (sort.value === 'watts') return -r.p.output_watts;
    if (sort.value === 'weight') return r.p.weight_lb ?? Infinity;
    if (sort.value === 'whlb') return r.p.weight_lb ? -r.p.watt_hours / r.p.weight_lb : Infinity;
    if (sort.value === 'amps') return -(r.p.bms_a ?? 0);
    if (sort.value === 'warranty') return -(r.p.warranty_years ?? 0);
    return -r.p.amp_hours;
  };
  const group = p => {
    if (protein) return p.type;
    if (KIND === 'batteries') return String(p.voltage);
    return p.watt_hours < 500 ? 'small' : p.watt_hours < 1500 ? 'mid' : 'large';
  };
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
  if (!shown.length) list.append(el('li', 'Nothing matches these filters yet.'));
  if (note) {
    const bits = [];
    if (unknownSize) bits.push(`${unknownSize} hidden because the brand doesn't publish dimensions`);
    if (unknownAmps) bits.push(`${unknownAmps} hidden because the brand doesn't publish a continuous amp rating`);
    note.textContent = bits.length ? bits.join('; ') + '.' : '';
  }
}

// 30-day low: only shown once weekly checks cover at least 3 weeks, so it means something.
let history = {};
const low30 = p => {
  const h = history[KIND + ':' + p.brand + ':' + p.name];
  if (!h || h.length < 2) return null;
  const cutoff = Date.now() - 30 * 864e5;
  const recent = h.filter(([d]) => Date.parse(d) >= cutoff);
  if (!recent.length || Date.parse(h[h.length - 1][0]) - Date.parse(recent[0][0]) < 21 * 864e5) return null;
  return Math.min(...recent.map(([, v]) => v));
};
fetch('/price_history.json').then(r => r.ok ? r.json() : {}).catch(() => ({})).then(h => { history = h; return fetch('/' + KIND + '.json'); }).then(r => r.json()).then(data => {
  rows = data.map(p => {
    const li = el('li'), info = el('div'), unit = el('div', '', 'unit'), label = el('label', 'Price $ ');
    const name = el(p.url ? 'a' : 'strong', p.brand + ' ' + p.name);
    if (p.url) { name.href = p.url; name.rel = 'sponsored nofollow noopener'; name.target = '_blank'; }
    const specs = protein
      ? `${p.type}, ${(100 * p.protein_per_serving_g / p.serving_g).toFixed(0)}% protein, ${p.protein_per_serving_g} g × ${p.servings} servings`
      : KIND === 'batteries'
        ? `${p.voltage}V, ${p.amp_hours} Ah, ${p.watt_hours} Wh`
        : `${p.watt_hours} Wh, ${p.output_watts} W output${p.surge_watts ? ` (${p.surge_watts} W surge)` : ''}`;
    info.append(name, el('small', specs));
    if (!protein) {
      const ul = el('ul', '', 'chips');
      for (const [t, cls] of chips(p)) ul.append(el('li', t, cls));
      if (ul.children.length) info.append(ul);
    }
    if (KIND === 'batteries') {
      // Lead-acid is normally run to 50%, so a 100Ah 12V lead-acid gives about 600Wh usable.
      const n = p.watt_hours / 600;
      info.append(el('small', `Same usable energy as about ${n.toFixed(1)} × 12V 100Ah lead-acid (run to 50%)`, 'lead'));
    }
    const input = el('input');
    input.type = 'number'; input.min = '0'; input.step = '0.01'; input.inputMode = 'decimal';
    input.setAttribute('aria-label', 'Price for ' + p.brand + ' ' + p.name);
    label.append(input);
    const out = el('b', '–');
    unit.append(out, el('span', protein ? 'per gram' : 'per Wh'));
    li.append(info, unit, label);
    const r = { p, li, input, out };
    if (p.price) {
      input.value = p.price;
      info.append(el('small', `Price checked ${p.price_date} on ${p.price_source} site${p.note ? ' (' + p.note + ')' : ''}.${p.url && p.url.includes('amazon.') ? ' Amazon price may differ.' : ''}${(() => { const l = low30(p); return l === null ? '' : l < p.price ? ` 30-day low $${l}.` : ' Lowest price in the last 30 days.'; })()}`, 'checked'));
      show(r);
    }
    if (p.also && p.also.length) {
      const also = el('small', 'Also at: ', 'checked also');
      p.also.forEach((o, i) => {
        const a = el('a', o.store);
        a.href = o.url; a.rel = 'sponsored nofollow noopener'; a.target = '_blank';
        if (i) also.append(', ');
        also.append(a);
      });
      info.append(also);
    }
    input.addEventListener('input', () => show(r));
    return r;
  });
  if (brandSel) for (const b of [...new Set(data.map(p => p.brand))].sort()) brandSel.append(new Option(b, b));
  render();
}).catch(() => list.append(el('li', 'Products did not load. Refresh the page.')));

document.getElementById('filters').addEventListener('click', e => {
  if (!e.target.dataset.f) return;
  filter = e.target.dataset.f;
  for (const b of e.currentTarget.children) b.setAttribute('aria-pressed', b === e.target);
  render();
});
sort.addEventListener('change', render);
if (brandSel) brandSel.addEventListener('change', render);
document.getElementById('resort').addEventListener('click', render);
const more = document.getElementById('more');
if (more) {
  more.addEventListener('change', render);
  more.addEventListener('input', render);
}
