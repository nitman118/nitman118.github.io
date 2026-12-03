// Interactive pieces for "AI opportunities in manufacturing": seat calculator,
// one use case on six platforms, where-should-AI-run ladder, build-or-buy
// helper and the department × horizon use-case explorer.

import { initTerms, initGlossaryLists } from '../shared/terms.js';
import { DEPTS, HZ, PATTERNS, EFFORT, USE_CASES, ENVS, DOC_TABS, BB_QUESTIONS, BB_OUTCOME, GLOSSARY } from './data.js';

const $ = (sel, root = document) => root.querySelector(sel);
function h(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
const ENV = Object.fromEntries(ENVS.map((e) => [e.id, e]));
const eur = (n) => `€${Math.round(n).toLocaleString('en-GB')}`;

function bbBadge(bb) {
  return h('span', `bb bb-${bb.toLowerCase()}`, bb);
}

function factList(rows) {
  const dl = h('dl', 'facts');
  for (const [k, v] of rows) {
    if (!v) continue;
    dl.append(h('dt', null, k));
    const dd = h('dd');
    if (Array.isArray(v)) {
      const ul = h('ul');
      v.forEach((x) => ul.append(h('li', null, x)));
      dd.append(ul);
    } else dd.textContent = v;
    dl.append(dd);
  }
  return dl;
}

/* ---------- Is a seat worth it? ---------- */

function initSeatCalc() {
  const ids = ['people', 'mins', 'adopt', 'rate', 'seat'];
  const el = Object.fromEntries(ids.map((k) => [k, $(`#sc-${k}`)]));
  if (!el.people) return;
  const DAYS = 220;
  function update() {
    const people = +el.people.value;
    const mins = +el.mins.value;
    const adopt = +el.adopt.value / 100;
    const rate = +el.rate.value;
    const seat = +el.seat.value;
    $('#sc-people-v').textContent = people;
    $('#sc-mins-v').textContent = `${mins} min`;
    $('#sc-adopt-v').textContent = `${Math.round(adopt * 100)}%`;
    $('#sc-rate-v').textContent = `€${rate}`;
    $('#sc-seat-v').textContent = `€${seat}`;
    const value = people * adopt * (mins / 60) * DAYS * rate;
    const cost = people * seat * 12;
    const net = value - cost;
    const breakEven = adopt > 0 && rate > 0 ? (seat * 12 * 60) / (DAYS * rate * adopt) : Infinity;
    $('#sc-value').textContent = eur(value);
    $('#sc-cost').textContent = eur(cost);
    const n = $('#sc-net');
    n.textContent = `${net >= 0 ? '+' : '−'}${eur(Math.abs(net))}`;
    n.classList.toggle('neg', net < 0);
    $('#sc-be').textContent = Number.isFinite(breakEven) ? `${breakEven < 10 ? breakEven.toFixed(1) : Math.round(breakEven)} minutes` : '—';
    const max = Math.max(value, cost, 1);
    $('#sc-bar-v').style.width = `${(value / max) * 100}%`;
    $('#sc-bar-c').style.width = `${(cost / max) * 100}%`;
  }
  ids.forEach((k) => el[k].addEventListener('input', update));
  update();
}

/* ---------- One use case, six places to run it ---------- */

function initDocTabs() {
  const tabs = $('#dt-tabs');
  const panel = $('#dt-panel');
  if (!tabs) return;
  const btns = DOC_TABS.map((t, i) => {
    const b = h('button', null, t.name);
    b.type = 'button';
    b.setAttribute('role', 'tab');
    b.addEventListener('click', () => show(i));
    tabs.append(b);
    return b;
  });
  function show(i) {
    const t = DOC_TABS[i];
    btns.forEach((b, j) => {
      b.classList.toggle('on', j === i);
      b.setAttribute('aria-selected', String(j === i));
    });
    const env = ENV[t.env];
    panel.innerHTML = '';
    const head = h('div', 'dt-head');
    head.append(h('span', 'dt-env', `${env.ic} ${env.name}`), bbBadge(env.bb));
    const ol = h('ol', 'dt-flow');
    t.flow.forEach((s) => ol.append(h('li', null, s)));
    const side = h('div', 'dt-side');
    side.append(factList([['You need', t.need], ['Good when', t.good], ['Watch out', t.watch]]));
    const body = h('div', 'dt-body');
    body.append(ol, side);
    panel.append(head, body);
  }
  show(0);
}

/* ---------- Where should AI run? ---------- */

function initEnvLadder() {
  const row = $('#env-row');
  const detail = $('#env-detail');
  if (!row) return;
  const btns = ENVS.map((e, i) => {
    const b = h('button', `env-step env-${e.bb.toLowerCase()}`);
    b.type = 'button';
    b.append(h('i', null, e.ic), h('b', null, e.name), bbBadge(e.bb));
    b.addEventListener('click', () => show(i));
    row.append(b);
    return b;
  });
  function show(i) {
    const e = ENVS[i];
    btns.forEach((b, j) => b.classList.toggle('on', j === i));
    detail.innerHTML = '';
    const top = h('div', 'env-top');
    top.append(h('h3', null, `${e.ic} ${e.name}`), bbBadge(e.bb));
    detail.append(top, h('p', 'env-ex', e.ex), factList([
      ['Best for', e.best], ['Where the data lives', e.data], ['Cost model', e.cost], ['Skills needed', e.skills], ['Watch out', e.watch],
    ]));
  }
  show(0);
}

/* ---------- Build, configure or buy? ---------- */

function initBuildBuy() {
  const box = $('#bb');
  if (!box) return;
  let step = 0;
  const answers = [];
  function render() {
    box.innerHTML = '';
    const prog = h('div', 'bb-prog');
    BB_QUESTIONS.forEach((_, i) => prog.append(h('span', i < step ? 'done' : i === step ? 'on' : '')));
    box.append(prog);
    const card = h('div', 'card bb-card');
    const q = BB_QUESTIONS[step];
    card.append(h('div', 'bb-n', `Question ${step + 1} of ${BB_QUESTIONS.length}`), h('p', 'bb-q', q.q));
    const opts = h('div', 'bb-opts');
    const yes = h('button', 'btn primary', 'Yes');
    const no = h('button', 'btn', 'No');
    yes.type = no.type = 'button';
    yes.addEventListener('click', () => answer(true));
    no.addEventListener('click', () => answer(false));
    opts.append(yes, no);
    if (step > 0) {
      const back = h('button', 'btn bb-back', '← Back');
      back.type = 'button';
      back.addEventListener('click', () => { step -= 1; answers.pop(); render(); });
      opts.append(back);
    }
    card.append(opts);
    box.append(card);
  }
  function answer(yes) {
    const q = BB_QUESTIONS[step];
    answers.push(yes);
    const out = yes ? q.yes : q.no;
    if (out) return result(out);
    step += 1;
    render();
  }
  function result(envId) {
    const env = ENV[envId];
    const o = BB_OUTCOME[envId];
    box.innerHTML = '';
    const card = h('div', 'card bb-result');
    const top = h('div', 'env-top');
    top.append(h('h3', null, `${env.ic} ${env.name}`), bbBadge(o.bb));
    const trail = h('ol', 'bb-trail');
    answers.forEach((a, i) => {
      const li = h('li');
      li.append(h('span', null, BB_QUESTIONS[i].q), h('b', a ? 'y' : 'n', a ? 'Yes' : 'No'));
      trail.append(li);
    });
    const again = h('button', 'btn', '↺ Try another use case');
    again.type = 'button';
    again.addEventListener('click', () => { step = 0; answers.length = 0; render(); });
    card.append(top, h('p', 'bb-why', o.why), h('p', 'bb-ex', `Examples: ${env.ex}`), trail, again);
    box.append(card);
  }
  render();
}

/* ---------- Use-case explorer ---------- */

function useCaseDetail(u) {
  const wrap = h('div', 'uc-detail');
  const meta = h('div', 'uc-meta');
  meta.append(h('span', null, `${DEPTS[u.d].ic} ${DEPTS[u.d].name}`), h('span', `hz hz-${u.hz}`, `${HZ[u.hz].name} · ${HZ[u.hz].when}`), bbBadge(u.bb));
  wrap.append(meta, h('h3', null, `${u.ic} ${u.t}`), h('p', 'uc-s', u.s), h('p', 'uc-v', u.v));
  const tech = h('div', 'uc-tech');
  tech.hidden = true;
  tech.append(factList([
    ['Pattern', PATTERNS[u.p]], ['Where it can run', u.run], ['Data needed', u.data],
    ['Effort', EFFORT[u.effort]], ['Watch out', u.watch],
  ]));
  const t = h('button', 'btn small uc-toggle', '⚙️ Technical details');
  t.type = 'button';
  t.setAttribute('aria-expanded', 'false');
  t.addEventListener('click', () => {
    tech.hidden = !tech.hidden;
    t.setAttribute('aria-expanded', String(!tech.hidden));
    t.textContent = tech.hidden ? '⚙️ Technical details' : '⚙️ Hide details';
  });
  wrap.append(t, tech);
  return wrap;
}

function initExplorer() {
  const depts = $('#ux-depts');
  const grid = $('#ux-grid');
  const detail = $('#ux-detail');
  if (!depts) return;
  let dept = 'all';
  let sel = null;

  const deptBtns = [['all', 'All'], ...Object.entries(DEPTS).map(([k, v]) => [k, `${v.ic} ${v.name.split(' ')[0]}`])].map(([k, label]) => {
    const b = h('button', null, label);
    b.type = 'button';
    b.title = k === 'all' ? 'All departments' : DEPTS[k].name;
    b.addEventListener('click', () => { dept = k; render(); });
    depts.append(b);
    return [k, b];
  });

  function render() {
    deptBtns.forEach(([k, b]) => b.classList.toggle('on', k === dept));
    grid.innerHTML = '';
    for (const [hk, hv] of Object.entries(HZ)) {
      const col = h('div', `ux-col hz-${hk}`);
      const head = h('div', 'ux-head');
      head.append(h('b', null, hv.name), h('span', null, hv.when));
      col.append(head);
      USE_CASES.filter((u) => u.hz === hk && (dept === 'all' || u.d === dept)).forEach((u) => {
        const c = h('button', 'ux-chip');
        c.type = 'button';
        c.classList.toggle('on', sel === u.id);
        c.append(h('i', null, u.ic), h('span', null, u.t));
        if (dept === 'all') c.append(h('small', null, DEPTS[u.d].ic));
        c.addEventListener('click', () => { sel = u.id; render(); });
        col.append(c);
      });
      grid.append(col);
    }
    detail.innerHTML = '';
    const u = USE_CASES.find((x) => x.id === sel && (dept === 'all' || x.d === dept));
    if (u) detail.append(useCaseDetail(u));
    else {
      const n = dept === 'all' ? USE_CASES.length : USE_CASES.filter((x) => x.d === dept).length;
      detail.append(h('p', 'ux-empty', `👈 ${n} use cases. Pick one to see what it does — and click “Technical details” for where it runs, what data it needs and whether to build or buy.`));
    }
  }
  render();
}

initTerms(GLOSSARY);
initGlossaryLists(GLOSSARY);
initSeatCalc();
initDocTabs();
initEnvLadder();
initBuildBuy();
initExplorer();
