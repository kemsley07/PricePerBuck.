// One-click sharing for any button with data-share="/path#anchor".
// Uses the phone's own share sheet where the browser has one, otherwise copies the link.
document.addEventListener('click', async e => {
  const b = e.target.closest('[data-share]');
  if (!b) return;
  e.preventDefault();
  const url = new URL(b.dataset.share || location.pathname, location.origin).href;
  const data = { title: b.dataset.title || document.title, url };
  if (b.dataset.text) data.text = b.dataset.text;
  if (navigator.share && (!navigator.canShare || navigator.canShare(data))) {
    try { await navigator.share(data); return; } catch (err) { if (err.name === 'AbortError') return; }
  }
  try {
    await navigator.clipboard.writeText(url);
  } catch {
    window.prompt('Copy this link:', url);
    return;
  }
  const old = b.textContent;
  b.textContent = 'Link copied';
  b.classList.add('copied');
  setTimeout(() => { b.textContent = old; b.classList.remove('copied'); }, 1800);
});
