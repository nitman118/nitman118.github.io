// Tap-to-explain terms: <span class="term" data-t="key"> shows a short definition
// from a glossary on hover, focus or tap — on the scaled slides and in the article.
// Also fills the key-terms flip grid (#gl-grid) and the article glossary (#gl-article).

import { initCards } from './widgets.js';

function h(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

export function initTerms(glossary) {
  const shell = document.getElementById('deck-shell');
  const mk = () => {
    const t = h('div', 'term-pop');
    t.setAttribute('role', 'tooltip');
    t.hidden = true;
    return t;
  };
  const inDeck = mk();
  const inPage = mk();
  shell.appendChild(inDeck);
  document.body.appendChild(inPage);
  let pinned = null;

  document.querySelectorAll('.term').forEach((el) => {
    const g = glossary[el.dataset.t];
    if (!g) return;
    el.tabIndex = 0;
    el.setAttribute('aria-label', `${el.textContent}: ${g[1]}`);
  });

  function show(el) {
    const g = glossary[el.dataset.t];
    if (!g) return;
    const pop = el.closest('#deck-shell') ? inDeck : inPage;
    (pop === inDeck ? inPage : inDeck).hidden = true;
    pop.innerHTML = '';
    pop.append(h('b', null, g[0]), h('span', null, g[1]));
    pop.hidden = false;
    const r = el.getBoundingClientRect();
    const w = Math.min(340, window.innerWidth - 24);
    pop.style.width = `${w}px`;
    let x = r.left + r.width / 2 - w / 2;
    x = Math.max(12, Math.min(window.innerWidth - w - 12, x));
    pop.style.left = `${x}px`;
    const ph = pop.offsetHeight;
    const below = r.bottom + 10 + ph < window.innerHeight;
    pop.style.top = `${below ? r.bottom + 10 : r.top - ph - 10}px`;
  }
  const hide = () => {
    inDeck.hidden = true;
    inPage.hidden = true;
  };

  document.addEventListener('mouseover', (e) => {
    const el = e.target.closest && e.target.closest('.term');
    if (el && !pinned) show(el);
  });
  document.addEventListener('mouseout', (e) => {
    const el = e.target.closest && e.target.closest('.term');
    if (el && !pinned) hide();
  });
  document.addEventListener('focusin', (e) => {
    if (e.target.classList?.contains('term')) show(e.target);
  });
  document.addEventListener('focusout', (e) => {
    if (e.target.classList?.contains('term') && pinned !== e.target) hide();
  });
  document.addEventListener('click', (e) => {
    const el = e.target.closest && e.target.closest('.term');
    if (el) {
      e.preventDefault();
      if (pinned === el) {
        pinned = null;
        hide();
      } else {
        pinned = el;
        show(el);
      }
      return;
    }
    if (pinned) {
      pinned = null;
      hide();
    }
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { pinned = null; hide(); } });
  window.addEventListener('scroll', () => { if (!pinned) hide(); }, { passive: true });
  document.addEventListener('slidechange', () => { pinned = null; hide(); });
}

export function initGlossaryLists(glossary) {
  const grid = document.getElementById('gl-grid');
  if (grid) {
    for (const k of grid.dataset.keys.split(',')) {
      const g = glossary[k.trim()];
      if (!g) continue;
      const c = h('div', 'flip gl');
      const fr = h('div', 'fr');
      fr.appendChild(h('b', null, g[0]));
      c.append(fr, h('div', 'bk', g[1]));
      grid.appendChild(c);
    }
    initCards(grid);
  }
  const dl = document.getElementById('gl-article');
  if (dl) {
    const items = Object.values(glossary).sort((a, b) => a[0].localeCompare(b[0]));
    for (const [t, d] of items) dl.append(h('dt', null, t), h('dd', null, d));
  }
}
