const list = document.getElementById('list');
const sort = document.getElementById('sort');
const protein = KIND === 'protein';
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
function show(r) {
  const c = cost(r);
  r.out.textContent = c === null ? '–' : '$' + c.toFixed(3);
}
function render() {
  const val = r => {
    if (sort.value === 'cost') return cost(r) ?? Infinity;
    if (sort.value === 'pct') return -r.p.protein_per_serving_g / r.p.serving_g;
    if (sort.value === 'wh') return -r.p.watt_hours;
    if (sort.value === 'watts') return -r.p.output_watts;
    return -r.p.amp_hours;
  };
  const group = p => {
    if (protein) return p.type;
    if (KIND === 'batteries') return String(p.voltage);
    return p.watt_hours < 500 ? 'small' : p.watt_hours < 1500 ? 'mid' : 'large';
  };
  const shown = rows.filter(r => filter === 'all' || group(r.p) === filter);
  list.replaceChildren(...[...shown].sort((a, b) => val(a) - val(b) || 0).map(r => r.li));
  if (!shown.length) list.append(el('li', 'No products in this category yet.'));
}
fetch(KIND + '.json').then(r => r.json()).then(data => {
  rows = data.map(p => {
    const li = el('li'), info = el('div'), unit = el('div', '', 'unit'), label = el('label', 'Price $ ');
    const name = el(p.url ? 'a' : 'strong', p.brand + ' ' + p.name);
    if (p.url) { name.href = p.url; name.rel = 'sponsored nofollow noopener'; name.target = '_blank'; }
    const specs = protein
      ? `${p.type}, ${(100 * p.protein_per_serving_g / p.serving_g).toFixed(0)}% protein, ${p.protein_per_serving_g} g × ${p.servings} servings`
      : KIND === 'batteries'
        ? `${p.voltage}V, ${p.amp_hours} Ah, ${p.watt_hours} Wh`
        : `${p.watt_hours} Wh, ${p.output_watts} W output`;
    info.append(name, el('small', specs));
    const input = el('input');
    input.type = 'number'; input.min = '0'; input.step = '0.01'; input.inputMode = 'decimal';
    label.append(input);
    const out = el('b', '–');
    unit.append(out, el('span', protein ? 'per gram' : 'per Wh'));
    li.append(info, unit, label);
    const r = { p, li, input, out };
    if (p.price) {
      input.value = p.price;
      info.append(el('small', `Price checked ${p.price_date} on ${p.price_source} site${p.note ? ' (' + p.note + ')' : ''}. Amazon price may differ.`, 'checked'));
      show(r);
    }
    input.addEventListener('input', () => show(r));
    return r;
  });
  render();
}).catch(() => list.append(el('li', 'Products did not load. Refresh the page.')));

document.getElementById('filters').addEventListener('click', e => {
  if (!e.target.dataset.f) return;
  filter = e.target.dataset.f;
  for (const b of e.currentTarget.children) b.setAttribute('aria-pressed', b === e.target);
  render();
});
sort.addEventListener('change', render);
document.getElementById('resort').addEventListener('click', render);
