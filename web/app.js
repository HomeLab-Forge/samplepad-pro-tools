// spadweb: the drummer's screen. Events from the box arrive as Server-Sent Events (GET events); commands go out as
// POST api/... . With ?demo in the address the page runs on made-up data (demo.js) and needs no box or unit.
'use strict';
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const DEMO = new URLSearchParams(location.search).has('demo');
const ROLE_ORDER = ['CR', 'RD', 'HH', 'T1', 'T2', 'SN', 'FT', 'KK', 'KP', 'E1A', 'E1B', 'E2', 'E1'];
const ROLE_NAMES = { CR: 'Crash', RD: 'Ride', HH: 'Hi-hat', T1: 'Tom 1', T2: 'Tom 2', SN: 'Snare', FT: 'Floor tom',
  KK: 'Kick', KP: 'Kick', E1A: 'Ext 1A', E1B: 'Ext 1B', E2: 'Ext 2', E1: 'Ext 1' };
const LOC_NAMES = ['', 'Crash', 'Ride', 'Tom 1', 'Tom 2', 'Floor tom', 'Kick pad', 'Snare', 'Pad 8', 'Ext 1A', 'Ext 1B',
  'Ext 2', 'Kick', 'Hi-hat', 'Hi-hat', 'Hi-hat', 'Hi-hat pedal', 'Splash'];
const KIND_NAMES = { guided: 'Guided', wait: 'Wait for me', grad: 'Graduation', free: 'Free' };
const TITLES = { today: 'Today', lessons: 'Lessons', practice: 'Practice', jam: 'Jam', free: 'Free play',
  metronome: 'Metronome', progress: 'Progress', settings: 'Settings', replay: 'Replay' };
const LANE_ALIAS = { KP: 'KK', E1A: 'E1', E1B: 'E1' };
const WORDS = { CR: 'crash', RD: 'ride', HH: 'hi-hat', T1: 'tom 1', T2: 'tom 2', SN: 'snare', FT: 'floor tom', KK: 'kick' };

const LS = {
  get(k, d) { try { const v = JSON.parse(localStorage.getItem('spadweb.' + k)); return v == null ? d : v; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem('spadweb.' + k, JSON.stringify(v)); } catch (e) { /* private mode */ } },
};
const PREF = Object.assign({ tips: true, break: 12, lead: 'L', text: 'large', voice: 'ipad', demo: true }, LS.get('prefs', {}));
const S = {
  box: false, online: false, why: '', version: null, state: {}, train: null, clock: null, kits: [], unitLessons: [],
  lessons: [], run: null, lastBar: null, tip: null, jam: null, jamTip: null, settings: {}, plan: null, records: [],
  offset: null, hits: [], view: 'today', pick: { lesson: 1, kind: 'guided', notes: '1/4', bpm: null },
  planChoice: {}, planDone: {}, planRun: null, sessionStart: null, breakShown: false,
  memory: null, picked: false, feed: [], feedClearedAt: 0, jamPane: 'now', lastTake: null, replay: null, jamHits: [], jamRaf: null,
};

// --- talking to the box ---------------------------------------------------------------------------------------------

async function getJSON(path) {
  if (DEMO) return window.Demo.get(path);
  const r = await fetch(path, { cache: 'no-store' });
  return r.json();
}

async function post(path, body) {
  try {
    const out = DEMO ? await window.Demo.post(path, body || {}) : await (await fetch('api/' + path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })).json();
    if (!out.ok) note('That did not go through', friendly(out.error), null, 5000);
    return out;
  } catch (e) {
    note('That did not go through', 'The box is not answering right now. It will be back.', null, 5000);
    return { ok: false };
  }
}

function friendly(err) {
  if (!err) return '';
  if (/offline/.test(err)) return 'The unit is not on USB right now.';
  if (/busy/.test(err)) return 'The unit is busy (a menu open, or a kit loading). Try again in a moment.';
  return err.replace(/^NAK to \w+: /, '');
}

function connect() {
  const es = DEMO ? window.Demo.source() : new EventSource('events');
  es.onopen = () => { S.box = true; renderStatus(); sendVoice(); };
  es.onmessage = (m) => { try { on(JSON.parse(m.data)); } catch (e) { console.error(e); } };
  es.onerror = () => { S.box = false; renderStatus(); };      // EventSource tries again by itself
}

function serverNow() { return Date.now() - (S.offset || 0); }

function on(ev) {
  if (ev.ts) { const d = Date.now() - ev.ts; S.offset = S.offset == null ? d : Math.min(S.offset, d); }
  S.box = true;
  switch (ev.type) {
    case 'status': S.online = ev.online; S.why = ev.why; S.version = ev.version; S.via = ev.via; renderStatus(); renderSettings(); break;
    case 'state': S.state = ev; renderState(); break;
    case 'train': S.train = ev.mode && ev.mode !== 'off' ? ev : null; renderPractice(); renderLessons(); break;
    case 'clock': S.clock = ev; break;
    case 'kits': S.kits = ev.kits || []; renderState(); break;
    case 'unit_lessons': S.unitLessons = ev.lessons || []; renderLessons(); break;
    case 'hit': onHit(ev); break;
    case 'bar': tempoUp(ev); S.lastBar = ev; renderPractice(); break;
    case 'run': S.run = ev.active ? ev : null; renderPractice(); break;
    case 'run_end': saveRecord(ev.record); loadMemory(); if (ev.take) { S.lastTake = ev.take; renderPractice(); } break;
    case 'feed': onFeed(ev); break;
    case 'feed_item': addFeed([ev.item]); if (ev.item.kind === 'idea') Speech.say('An idea to try: ' + ev.item.text, ev.item.ts); break;
    case 'tip': S.tip = ev; if (ev.by === 'jam') S.jamTip = ev.text; renderTips(); Speech.say(ev.text, ev.ts); break;
    case 'news':
      if (ev.key === 'resume') note(ev.text, 'Close to where you left off.',
        [{ label: 'Start at ' + ev.start, go: () => post('tempo', { bpm: ev.start }) }], 8000);
      else note(ev.text, '', null, 6000);
      break;
    case 'jam': S.jam = ev; if (ev.suggestion) S.jamTip = ev.suggestion.text; renderJam(); break;
    case 'settings': S.settings = ev; renderSettings(); break;
    default: break;
  }
}

// --- the note grid (canvas) -------------------------------------------------------------------------------------------

const C = {};
function colours() {
  const cs = getComputedStyle(document.documentElement);
  for (const k of ['bg', 'panel', 'panel2', 'line', 'text', 'muted', 'on', 'blue', 'near', 'loose', 'glow'])
    C[k] = cs.getPropertyValue('--' + k).trim();
}

function fit(cv) {
  const dpr = window.devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
  }
  const g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  return [g, w, h];
}

function rr(g, x, y, w, h, r) {
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}

// o: lanes [{role, name, cells}], start (step at the left edge), steps (visible), spb, spbeat, head (0..1 or null),
// hits [{lane, pos, cls, v, ring}], changed (Set of 'role:step'), label (false: no lane names). A position is a time in
// steps: a note on time at step s has position s and is drawn in the middle of its cell, as is the playhead.
function drawGrid(cv, o) {
  if (!cv.clientWidth) return;
  const [g, W, H] = fit(cv);
  g.clearRect(0, 0, W, H);
  g.fillStyle = '#101c30'; rr(g, 0, 0, W, H, 14); g.fill();
  const n = Math.max(1, o.lanes.length), L = o.label === false ? 0 : 112, lh = H / n, sw = (W - L) / o.steps;
  const x = (s) => L + (s - o.start) * sw;
  const headStep = o.head == null ? null : o.start + o.head * o.steps;
  g.save(); g.beginPath(); g.rect(L, 0, W - L, H); g.clip();
  for (let s = Math.floor(o.start); s <= o.start + o.steps + 1; s++) {
    if (s % o.spb === 0) { g.fillStyle = '#2d4469'; g.fillRect(x(s) - 1.5, 0, 3, H); }
    else if (s % o.spbeat === 0) { g.fillStyle = '#22365a'; g.fillRect(x(s), 0, 1, H); }
  }
  o.lanes.forEach((ln, i) => {
    const N = ln.cells.length;
    for (let s = Math.floor(o.start) - 1; s < o.start + o.steps + 1; s++) {
      const c = N ? ln.cells[((s % N) + N) % N] : '-';
      const note = c !== '-' && c !== '.';
      const pad = Math.min(8, sw * 0.12), top = i * lh + lh * 0.2, hh = lh * 0.6;
      g.globalAlpha = headStep != null && s + 0.5 <= headStep ? 0.45 : 1;
      g.fillStyle = !note ? '#1b2b45' : c === 'X' ? '#5b7fb6' : c === 'g' ? '#2c4166' : '#3a5784';
      rr(g, x(s) + pad, top, sw - 2 * pad, hh, Math.min(10, sw / 4)); g.fill();
      if ('oOhH'.includes(c) && note) { g.strokeStyle = C.glow; g.lineWidth = 3; g.stroke(); }
      if (o.changed && o.changed.has(ln.role + ':' + s)) {      // the one change: an added note amber, a removed one ringed
        g.globalAlpha = 1;
        if (note) { g.fillStyle = C.near; g.fill(); } else { g.strokeStyle = C.near; g.lineWidth = 2; g.stroke(); }
      }
    }
    g.globalAlpha = 1;
    g.fillStyle = '#1c2c47'; g.fillRect(L, (i + 1) * lh - 1, W - L, 2);
  });
  if (headStep != null) {
    g.shadowColor = 'rgba(255,255,255,.5)'; g.shadowBlur = 14; g.fillStyle = C.text;
    g.fillRect(x(headStep + 0.5) - 2, 0, 4, H); g.shadowBlur = 0;
  }
  const base = Math.max(5, Math.min(13, sw * 0.42));
  for (const h of o.hits || []) {
    const cx = x(h.pos + 0.5), cy = h.lane * lh + lh / 2;
    if (cx < L + 4 || cx > W + 20) continue;
    let rad = h.v != null ? base * (0.6 + 0.4 * Math.min(127, h.v) / 127) : base;   // a harder hit, a bigger dot
    if (h.cls === 'extra' || h.cls === 'double') rad = Math.max(4, base * 0.45);
    g.beginPath(); g.arc(cx, cy, rad, 0, Math.PI * 2);
    if (h.ring) {                                              // a note not played: a hollow ring where it belongs
      g.lineWidth = 3; g.strokeStyle = C.text; g.setLineDash([5, 4]); g.stroke(); g.setLineDash([]);
      continue;
    }
    g.fillStyle = { on: C.on, near: C.near, early: C.loose, late: C.loose, extra: '#8090a8', double: '#8090a8' }[h.cls] || C.loose; g.fill();
    g.lineWidth = rad > 8 ? 3 : 2; g.strokeStyle = '#0e1726'; g.stroke();
  }
  g.restore();
  if (L) {
    g.font = '700 19px -apple-system, system-ui, sans-serif'; g.fillStyle = C.muted; g.textBaseline = 'middle';
    o.lanes.forEach((ln, i) => g.fillText(ln.name, 14, i * lh + lh / 2));
  }
  if (!o.lanes.length && o.empty) {
    g.font = '600 22px -apple-system, system-ui, sans-serif'; g.fillStyle = C.muted; g.textAlign = 'center';
    g.textBaseline = 'middle'; g.fillText(o.empty, W / 2, H / 2); g.textAlign = 'left';
  }
}

function lanesOf(rows) {
  return ROLE_ORDER.filter((r) => rows && rows[r] != null).map((r) => ({ role: r, name: ROLE_NAMES[r], cells: rows[r] }));
}

// --- text helpers ------------------------------------------------------------------------------------------------------

function swapHands(w) { return PREF.lead === 'R' ? w.replace(/[LR]/g, (c) => (c === 'L' ? 'R' : 'L')) : w; }
function niceName(name) {
  return (name || '').split(' ').map((w, k) => (/^[LR.]+$/.test(w) && k ? swapHands(w)
    : k ? w.toLowerCase() : w.charAt(0) + w.slice(1).toLowerCase())).join(' ');
}
function notesLabel(n) { return !n || /written/i.test(n) || n === 'as_written' ? 'As written' : n; }
function notesKey(n) { return !n || /written/i.test(n) ? 'as_written' : n; }
function lessonFile(n) { return S.lessons.find((l) => l.number === n); }
function windowMs(win, bpm, stepMs) {
  const tol = Math.min(50, Math.floor((35 * 150 + Math.floor(bpm / 2)) / bpm));
  const easy = Math.max(40, (420 - 2 * bpm) / 3);
  const ms = { GENTLE: Math.max(80, 2 * easy), EASY: easy, NORMAL: tol, TIGHT: tol / 2 }[(win || 'GENTLE').toUpperCase()] || easy;
  return stepMs ? Math.min(ms, stepMs / 2) : ms;
}
function h(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

// --- the banners: one for the box and unit, one for notes (breaks, the plan, news) ---------------------------------------

let noteEl = null, noteTimer = null;
function note(title, text, btn, ms) {
  if (!noteEl) {
    noteEl = h('div', 'banner note');
    noteEl.innerHTML = '<span class="bicon">✓</span><div class="grow"><b></b><br><span class="muted"></span></div>';
    $('main').appendChild(noteEl);
  }
  noteEl.querySelector('b').textContent = title;
  noteEl.querySelector('.muted').textContent = text || '';
  noteEl.querySelectorAll('button').forEach((b) => b.remove());
  for (const b of btn || []) {
    const e = h('button', 'btn small', b.label);
    e.addEventListener('click', () => { hideNote(); b.go && b.go(); });
    noteEl.appendChild(e);
  }
  noteEl.hidden = false;
  clearTimeout(noteTimer);
  if (ms) noteTimer = setTimeout(hideNote, ms);
}
function hideNote() { if (noteEl) noteEl.hidden = true; }

function renderStatus() {
  const pill = $('#status'), ban = $('#banner');
  if (!S.box) {
    pill.classList.add('off'); $('#statustext').textContent = 'Box offline · reconnecting';
    ban.hidden = false; $('#bannertitle').textContent = 'Can\'t reach the box right now.';
    $('#bannertext').textContent = 'This page keeps trying by itself. Your progress is kept on this iPad too.';
  } else if (!S.online) {
    pill.classList.add('off'); $('#statustext').textContent = 'Unit offline · waiting for USB';
    ban.hidden = false; $('#bannertitle').textContent = 'The unit is not on USB right now.';
    $('#bannertext').textContent = 'Card swap? That\'s fine. Everything picks up again when it\'s back.';
  } else {
    pill.classList.remove('off');
    $('#statustext').textContent = ({ usb: 'Unit on USB', network: 'Unit over network' }[S.via] || 'Unit online') +
      (S.state.kit_name ? ' · ' + S.state.kit_name : '');
    ban.hidden = true;
  }
}

// --- hits ----------------------------------------------------------------------------------------------------------------

function clockPos(t) {
  const c = S.clock;
  if (!c || !S.train) return null;
  return c.lesson_bar * c.steps_per_bar + (t - c.bar_start) / c.bar_ms * c.steps_per_bar;
}

function onHit(ev) {
  if (!S.sessionStart) { S.sessionStart = Date.now(); S.breakShown = false; }
  if (S.train && S.train.mode === 'run' && ev.verdict) {
    const pos = clockPos(ev.t);
    if (pos != null) S.hits.push({ role: ev.role, pos, cls: ev.verdict, t: ev.t });
    if (S.hits.length > 200) S.hits.splice(0, S.hits.length - 200);
  }
  // the pad view
  for (const el of $$('[data-loc]')) {
    if (el.dataset.loc.split(' ').includes(String(ev.loc))) {
      el.style.setProperty('--v', (ev.vel / 127).toFixed(2));
      el.classList.add('lit');
      const v = el.querySelector('.v'); if (v) v.textContent = 'velocity ' + ev.vel;
      clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove('lit'), 450);
    }
  }
  $('#lasthit').textContent = (LOC_NAMES[ev.loc] || ev.name) + ' · ' + ev.vel;
  if (ev.role && !(S.train && S.train.mode === 'run')) {      // the jam grid: every hit as it lands
    const r = ev.role.replace(/^E1[AB]$/, 'E1').replace(/^KP$/, 'KK');
    S.jamHits.push({ role: r, t: ev.t, v: ev.vel });
    while (S.jamHits.length && S.jamHits[0].t < ev.t - 12000) S.jamHits.shift();
    if (S.view === 'jam' && S.jamPane === 'now') liveJam();
  }
}

// The jam grid, live: the groove the coach heard (once it has), the hits of the last two bars on it as they land, and a
// playhead. Before a groove is heard: the hits on a two-bar timeline at the last tempo (80 to start with).
// The lesson demo: one switch for the Lessons page, on by default. While on, the unit plays the picked lesson with
// the picked note value and tempo when the page opens and after each change (a moment after the last tap).
function playDemo() {
  const L = lessonFile(S.pick.lesson) || {};
  post('lesson/demo', { lesson: S.pick.lesson, notes: S.pick.notes, bpm: S.pick.bpm || L.bpm_start || 40 });
}
function demoAgain() {
  if (!PREF.demo || S.view !== 'lessons' || !lessonFile(S.pick.lesson)) return;
  clearTimeout(S.demoT); S.demoT = setTimeout(playDemo, 600);
}
function renderDemo() {
  const b = $('#pkdemo'); if (!b) return;
  b.innerHTML = PREF.demo ? '⏸ Demo is on <span class="muted" style="font-size:18px">tap to pause</span>'
    : '🔊 Demo is paused <span class="muted" style="font-size:18px">tap to play</span>';
  b.classList.toggle('sel', !!PREF.demo);
}
function toggleDemo() {
  PREF.demo = !PREF.demo; LS.set('prefs', PREF); renderDemo();
  if (PREF.demo) demoAgain(); else { clearTimeout(S.demoT); post('lesson/demo/stop', {}); }
}

function liveJam() {
  const cv = $('#jamnow'); if (!cv) return;
  const j = S.jam || {}, g = j.groove;
  const step = j.step_ms || 60000 / (j.bpm || 80) / 4, bar = 16 * step;
  const now = serverNow();
  const last = S.jamHits.length ? S.jamHits[S.jamHits.length - 1].t : now;
  if (now - last > 4 * bar) { if (S.jamRaf) { cancelAnimationFrame(S.jamRaf); S.jamRaf = null; } return; }
  let bar0 = j.bar0;
  if (bar0 == null || !g) bar0 = S.jamHits.length ? S.jamHits[0].t : now;
  const posNow = (now - bar0) / step;
  const start = (Math.floor(posNow / 16) - 1) * 16;
  const lanes = g ? lanesOf(g.rows) : [];
  for (const hh of S.jamHits) if (!lanes.some((l) => l.role === hh.role) && ROLE_NAMES[hh.role])
    lanes.push({ role: hh.role, name: ROLE_NAMES[hh.role], cells: '' });
  lanes.sort((a, b) => ROLE_ORDER.indexOf(a.role) - ROLE_ORDER.indexOf(b.role));
  const hits = [];
  for (const hh of S.jamHits) {
    const pos = (hh.t - bar0) / step - 0.5, lane = lanes.findIndex((l) => l.role === hh.role);
    if (lane < 0 || pos < start - 1) continue;
    const off = (pos + 0.5 - Math.round(pos + 0.5)) * step;
    const cell = (lanes[lane].cells || '')[((Math.round(pos + 0.5) % 16) + 16) % 16] || '-';
    const cls = g && (cell === '-' || cell === '.') ? 'extra' : Math.abs(off) <= 45 ? 'on' : off < 0 ? 'early' : 'late';
    hits.push({ lane, pos, v: hh.v, cls });
  }
  drawGrid(cv, { lanes, start, steps: 32, spb: 16, spbeat: 4, head: Math.min(1, (posNow - start) / 32), hits,
    empty: 'Play a few bars' });
  if (!S.jamRaf) S.jamRaf = requestAnimationFrame(() => { S.jamRaf = null; if (S.view === 'jam' && S.jamPane === 'now') liveJam(); });
}

// --- views ----------------------------------------------------------------------------------------------------------------

function show(v) {
  if (!TITLES[v]) v = 'today';
  if (v === 'replay' && !S.replay) v = 'jam';
  if (v !== 'lessons' && S.view === 'lessons' && PREF.demo) { clearTimeout(S.demoT); post('lesson/demo/stop', {}); }
  const toLessons = v === 'lessons' && S.view !== 'lessons';
  S.view = v;
  if (toLessons) demoAgain();
  $$('.view').forEach((e) => e.classList.toggle('on', e.id === 'v-' + v));
  $$('nav button').forEach((b) => b.classList.toggle('on', b.dataset.v === v || (v === 'replay' && b.dataset.v === (S.replay || {}).from)));
  $('#title').textContent = TITLES[v];
  $('#jamseg').hidden = v !== 'jam';
  if (v === 'replay') startReplay();
  if (location.hash.slice(1) !== v) history.replaceState(null, '', location.pathname + location.search + '#' + v);
  if (v === 'today') loadPlan();
  if (v === 'progress') loadProgress();
  if (v === 'today' || v === 'lessons' || v === 'progress') loadMemory();
  if (v === 'lessons') renderLessons();
  if (v === 'jam') { renderJam(); renderJamPane(); }
  if (v === 'practice') renderPractice();
  renderState();
}

function renderState() {
  const st = S.state || {};
  renderStatus();
  $('#kitnum').textContent = st.kit || '–';
  $('#kitname').textContent = st.kit_name || '–';
  $('#fkitnum').textContent = st.kit ? 'Kit ' + st.kit : 'Kit';
  $('#fkitname').textContent = st.kit_name || '–';
  $('#mbpm').textContent = st.tempo || '–';
  const t = $('#mtoggle');
  t.textContent = st.metro ? '■ Click is on' : '▶ Click is off';
  t.classList.toggle('go', !!st.metro);
  for (const el of $$('[data-help]')) el.querySelector('.sw').classList.toggle('on', !!st[el.dataset.help]);
  selectSeg('window', (st.window || '').toLowerCase());
  selectSeg('boost', ['off', 'on', 'full'][st.boost || 0]);
  const w = (st.window || 'GENTLE');
  $('#winnote').textContent = w.charAt(0) + w.slice(1).toLowerCase() + ': ±' + Math.round(windowMs(w, st.tempo || 60)) +
    ' ms at ' + (st.tempo || 60) + ' BPM counts as on time.';
  renderPractice();
}

function selectSeg(group, val) {
  for (const seg of $$('[data-pick="' + group + '"]'))
    for (const b of seg.querySelectorAll('button')) b.classList.toggle('sel', b.dataset.val === String(val));
}

// Lessons
function lessonList() {
  const files = S.lessons;
  const unit = S.unitLessons.length ? S.unitLessons : files.map((l) => ({ number: l.number, name: l.name, bad: !!l.error }));
  return unit.map((u) => Object.assign({}, lessonFile(u.number) || {}, { number: u.number, name: u.name, bad: u.bad }));
}

// What the box remembers of each lesson (api/memory, worked out from the practice log): status, mode, notes, tempo
async function loadMemory() {
  try {
    const m = await getJSON('api/memory');
    if (m && m.lessons) { S.memory = m; if (!DEMO) LS.set('memory', m); }
  } catch (e) { /* the box is away: keep the last one */ }
  renderMemory();
}
function renderMemory() {
  const last = S.memory && S.memory.last;
  if (last && !S.picked) pickLesson(last.lesson, true);
  renderContinue(); renderLessons();
  if (S.view === 'progress') renderProgress();
}
function memo(n) { return ((S.memory && S.memory.lessons) || []).find((m) => m.lesson === n && m.runs) || null; }
function startBpm(n) { return (lessonFile(n) || {}).bpm_start || 40; }
function tempoFor(n, notes) { const m = memo(n); return (m && m.by_notes[notes]) || startBpm(n); }

// Pick a lesson as it was last played; one never played starts Guided, a rudiment at 1/4, a groove as written
function pickLesson(n, auto) {
  const m = memo(n);
  if (!auto) S.picked = true;
  S.pick = { lesson: n, kind: m ? m.kind : 'guided', notes: m ? m.notes : n < 10 ? '1/4' : 'as_written', bpm: null };
  S.pick.bpm = tempoFor(n, S.pick.notes);
}

// Start a lesson; the tempo is sent only when it is not the lesson's own (bpm null: from the beginning)
function startAt(n, kind, notes, bpm) {
  const o = { lesson: n, kind, notes };
  if (bpm && bpm !== (lessonFile(n) || {}).bpm_start) o.bpm = bpm;
  return startLesson(o);
}

// Today's one big button: the last lesson, as it was played
function renderContinue() {
  const m = S.memory && S.memory.last, start = $('#planstart');
  $('#controw').hidden = !m;
  start.classList.toggle('go', !m); start.classList.toggle('primary', !!m);
  if (!m) return;
  $('#contwhat').textContent = [niceName(m.name), KIND_NAMES[m.kind] || m.kind, notesLabel(m.notes), m.bpm + ' BPM'].join(' · ');
  $('#contfresh').hidden = m.bpm <= m.start;
}

function renderLessons() {
  const el = $('#lessonlist');
  if (!el) return;
  el.innerHTML = '';
  const groups = { 1: 'Rudiments: one pad, the sticking in the name', 10: 'Grooves: one new thing at a time', 22: 'Further on' };
  for (const l of lessonList()) {
    if (groups[l.number]) el.appendChild(h('div', 'label group', groups[l.number]));
    const m = memo(l.number), done = m && m.status === 'done';
    const b = h('button', 'lesson' + (l.number === S.pick.lesson ? ' sel' : '') + (done ? ' done' : ''));
    b.appendChild(h('b', '', done ? '✓' : String(l.number)));
    const s = h('span', '', niceName(l.name));
    s.appendChild(h('small', '', l.bad ? 'this file has an error' : m ? m.status + ' · ' + m.last_bpm : l.bpm_start ? l.bpm_start + '-' + l.bpm_goal + ' BPM' : ''));
    b.appendChild(s);
    b.addEventListener('click', () => { pickLesson(l.number); renderLessons(); demoAgain(); });
    el.appendChild(b);
  }
  const L = lessonFile(S.pick.lesson) || {};
  const shown = lessonList().find((x) => x.number === S.pick.lesson) || L;
  $('#pknum').textContent = 'Lesson ' + S.pick.lesson;
  $('#pkname').textContent = swapHands(shown.name || '–');
  $('#pkmore').textContent = L.bpm_start ? (L.beats + '/4 · ' + L.bpm_start + ' to ' + L.bpm_goal + ' BPM · ' + L.bars +
    (L.bars === 1 ? ' bar' : ' bars')) : '';
  $('#pkbpm').textContent = S.pick.bpm || L.bpm_start || 40;
  $('#pkfresh').hidden = !S.pick.bpm || S.pick.bpm <= (L.bpm_start || 40);
  selectSeg('kind', S.pick.kind); selectSeg('notes', S.pick.notes);
  if (S.view === 'lessons' && L.rows)
    drawGrid($('#preview'), { lanes: lanesOf(L.rows), start: 0, steps: Math.min(L.steps, 32), spb: L.grid,
      spbeat: L.grid / L.beats, head: null, label: Object.keys(L.rows).length > 1 });
  const running = S.train && S.train.mode === 'run';
  $('#pkstart').textContent = running ? '▶ Start this one instead' : '▶ Start';
}

// Graduation raises the tempo by itself: say so, and offer to stay. In Guided the click keeps one tempo.
function tempoUp(ev) {
  const was = S.lastBar, t = S.train;
  if (!t || t.mode !== 'run' || t.kind !== 'grad' || !was || !(ev.tempo > was.tempo) || ev.bars <= was.bars) return;
  const o = [t.file, 'guided', notesKey(S.state.notes), ev.tempo - 2];
  note('The click is now a little faster: ' + ev.tempo + ' BPM', 'Graduation goes up 2 after a row of good bars.',
    [{ label: 'Stay at ' + (ev.tempo - 2), go: () => startAt(...o) }, { label: 'OK' }], 9000);
}

// The last session, measured (api/insights): the numbers, its course, what keeps coming back, one suggestion
async function loadInsights() {
  try { const r = await getJSON('api/insights'); if (r && 'insights' in r) S.insights = r.insights; } catch (e) { /* keep the last one */ }
  renderInsights();
}
function handWords(t) { return t.replace(/\{([LR])\}/g, (_, c) => (swapHands(c) === 'L' ? 'left' : 'right')); }
function renderInsights() {
  const x = S.insights;
  $('#insight').hidden = $('#nextcard').hidden = !x;
  if (!x) return;
  const n = x.now, u = x.usual, today = S.plan && S.plan.day === x.day;
  $('#insday').textContent = 'How you played ' + (today ? 'today' : 'last time');
  const box = $('#insnums'); box.innerHTML = '';
  const num = (val, what, sub) => {
    const d = h('div', 'num'); d.appendChild(h('b', '', val)); d.appendChild(h('span', '', what));
    d.appendChild(h('small', '', sub || '')); box.appendChild(d);
  };
  num(n.on + ' %', 'on the click', u && 'was ' + u.on + '\u00a0%');
  num(Math.abs(n.bias) < 10 ? 'centred' : Math.abs(n.bias) + ' ms', Math.abs(n.bias) < 10 ? 'on average' : n.bias < 0 ? 'early on average' : 'late on average');
  num('±' + n.spread + ' ms', 'spread', u && 'was ±' + u.spread);
  num(String(n.bounces), 'double touches', 'per 100');
  const c = $('#inscourse'); c.innerHTML = '';
  x.course.forEach((p, i) => {
    const d = h('div'), bar = h('i'); bar.style.height = Math.max(4, p.on * 0.44) + 'px'; bar.className = p.on >= 75 ? 'good' : '';
    d.title = p.bpm + ' BPM: ' + p.on + ' % on the click';
    d.appendChild(bar); d.appendChild(h('small', '', i && x.course[i - 1].bpm === p.bpm ? ' ' : String(p.bpm))); c.appendChild(d);
  });
  $('#inscap').textContent = 'on the click, by tempo through the session' + (x.part ? ' (recorded part)' : '');
  const l = $('#insfound'); l.innerHTML = '';
  for (const f of x.patterns.slice(0, 3)) l.appendChild(h('div', f.good ? 'good' : '', handWords(f.text)));
  if (!x.patterns.length) l.appendChild(h('div', '', 'A few more minutes of a lesson and there is more to say.'));
  const s = x.next, L = lessonFile(s.lesson) || {};
  $('#nexttitle').textContent = s.title; $('#nextwhy').textContent = s.why;
  $('#nextgo').textContent = '▶ ' + niceName(L.name) + ' · ' + notesLabel(s.notes) + ' · ' + s.bpm;
}

async function startLesson(o) {
  const out = await post('train/start', o);
  if (out.ok) { S.hits = []; show('practice'); }
  return out;
}

// Practice
const EASIER = { '1/16': '1/8', '1/8': '1/4' };
function renderPractice() {
  const t = S.train, st = S.state || {};
  const run = t && t.mode === 'run';
  $('#prname').textContent = run ? niceName(t.name) : t ? 'Getting ready…' : 'Pick a lesson to start';
  $('#prsub').textContent = run ? 'Lesson ' + t.lesson + ' · ' + (KIND_NAMES[t.kind] || t.kind) + ' · ' + notesLabel(st.notes)
    : 'No lesson running';
  $('#prbpm').textContent = (run ? t.tempo : st.tempo) || '–';
  const r = S.run;
  $('#prgood').textContent = r ? r.good_bars : 0;
  const lb = S.lastBar;
  $('#prgoodmore').textContent = r && r.bars ? (r.streak ? r.streak + ' in a row' : 'keep going') +
    (lb ? ' · last bar ' + lb.on_time + ' of ' + lb.expected : '') : 'play along, every good bar counts';
  const e = EASIER[st.notes];
  $('#easierwhat').textContent = e ? st.notes + ' → ' + e : '';
  $('#easier').disabled = !run || !e;
  $('#easier').classList.toggle('dim', !run || !e);
  $('#slower').classList.toggle('dim', !run);
  $('#prstop').classList.toggle('dim', !t);
  $('#prreplay').classList.toggle('dim', !S.lastTake);
  renderTips();
}

function renderTips() {
  const tip = S.tip && PREF.tips ? S.tip.text : null;
  if (tip && (!S.tip.by || S.tip.by === 'coach' || S.view !== 'jam')) $('#prtip').textContent = cap(tip);
  if (S.jamTip && PREF.tips) $('#jtip').textContent = cap(S.jamTip);
}
function cap(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? '' : '.') : s; }

function frame() {
  requestAnimationFrame(frame);
  if (S.view === 'practice') drawPractice();
  if (S.view === 'replay') drawReplay();
  if (S.view === 'practice' || S.view === 'metronome') drawBeats();
  tickTimer();
}

function drawPractice() {
  const cv = $('#pgrid'), t = S.train;
  const L = t && t.file ? lessonFile(t.file) : lessonFile(S.pick.lesson);
  if (!t || t.mode !== 'run' || !L || !L.rows) {
    drawGrid(cv, { lanes: [], start: 0, steps: 16, spb: 16, spbeat: 4, head: null,
      empty: t ? 'The lesson starts after the count-in' : 'Start a lesson from Today or Lessons' });
    return;
  }
  const spb = t.steps_per_bar || L.grid, total = spb * (t.bars || 1);
  const visible = Math.max(8, Math.min(spb * 2.5, 32));
  const lanes = lanesOf(L.rows);
  let start = 0, head = null;
  const pos = t.kind !== 'wait' ? clockPos(serverNow()) : null;
  if (pos != null) { start = pos - 0.3 * visible; head = 0.3; }
  else if (t.step != null) { start = Math.floor(t.step / spb) * spb; head = (t.step - start) / visible; }
  const idx = Object.fromEntries(lanes.map((l, i) => [l.role, i]));
  const hits = [];
  for (const x of S.hits) {
    let lane = idx[x.role];
    if (lane == null && x.role === 'KP') lane = idx.KK;
    if (lane == null && x.role === 'KK') lane = idx.KP;
    if (lane != null && x.pos > start - 2) hits.push({ lane, pos: x.pos, cls: x.cls });
  }
  drawGrid(cv, { lanes, start, steps: visible, spb, spbeat: spb / (t.beats || 4), head, hits, total });
}

function drawBeats() {
  const n = (S.train && S.train.beats) || S.state.beats || 4;
  let now = -1;
  const c = S.clock;
  if (c && S.state.metro) now = Math.floor((((serverNow() - c.bar_start) / c.bar_ms) % 1 + 1) % 1 * c.beats);
  for (const id of ['#pbeats', '#mbeats']) {
    const el = $(id);
    if (el.children.length !== n) { el.innerHTML = ''; for (let i = 0; i < n; i++) el.appendChild(h('i', i === 0 ? 'one' : '')); }
    [...el.children].forEach((b, i) => b.classList.toggle('now', i === now));
  }
}

// Jam
function renderJam() {
  const j = S.jam;
  if (!j) return;
  $('#jbpm').textContent = j.bpm || '–';
  $('#jsteady').textContent = 'about ' + j.bpm + ', ' + j.steady + (j.source === 'metronome' ? ' (with the click)' : '');
  $('#jmeter').style.width = Math.max(8, 100 - Math.min(92, j.steady_ms * 1.5)) + '%';
  const hears = $('#jhears'); hears.innerHTML = '';
  for (const [r, d] of Object.entries(j.stats || {})) {
    const s = h('div', '', ROLE_NAMES[r] + ' ');
    const b = h('b', '', d.words); b.style.color = /^(even|steady)$/.test(d.words) ? 'var(--on)' : 'var(--near)';
    s.appendChild(b); hears.appendChild(s);
  }
  if (!hears.children.length) hears.appendChild(h('span', 'muted', 'listening'));
  const g = j.groove;
  $('#jphrase').textContent = g ? 'Repeating ' + j.phrase + '-bar groove · ' + j.repeats + (j.repeats === 1 ? ' time' : ' times') +
    (j.loosens_at_bar ? ' · it loosens a little in bar ' + j.loosens_at_bar : '') + (j.drift ? ' · ' + j.drift : '')
    : 'Free playing, no repeating groove yet';
  $('#jname').innerHTML = '';
  if (g) {
    $('#jname').append(g.name + ' ');
    if (g.like_lesson) { const s = h('span', 'muted', 'like lesson ' + g.like_lesson); s.style.fontSize = '22px'; $('#jname').append(s); }
  } else $('#jname').textContent = 'Listening…';
  if (S.view !== 'jam') return;
  const o = (rows, changed) => ({ lanes: lanesOf(rows), start: 0, steps: rows ? Object.values(rows)[0].length : 16, spb: 16,
    spbeat: 4, head: null, changed, empty: 'Play a few bars' });
  if (S.jamHits.length && serverNow() - S.jamHits[S.jamHits.length - 1].t < 6000) liveJam();
  else drawGrid($('#jamnow'), g ? o(g.rows) : { lanes: [], start: 0, steps: 16, spb: 16, spbeat: 4, empty: 'Play a few bars' });
  const v = j.variation;
  if (v) {
    drawGrid($('#jamtry'), o(v.rows, changedCells(g.rows, v.rows)));
    $('#jtryname').textContent = v.text;
  } else {
    drawGrid($('#jamtry'), { lanes: [], start: 0, steps: 16, spb: 16, spbeat: 4, empty: 'An idea shows up here' });
    $('#jtryname').textContent = '–';
  }
  $('#hear').classList.toggle('dim', !v);
  $('#hearwhat').textContent = 'The unit plays it: 2 bars at ' + (j.bpm || '–');
  renderTips();
}

// Today
async function loadPlan() {
  loadInsights();
  try { S.plan = await getJSON('api/plan'); } catch (e) { /* offline: keep the last one */ }
  renderPlan();
}

function planSteps() {
  return ((S.plan && S.plan.steps) || []).map((s, i) => {
    const c = S.planChoice[i] === 'try' && s.hint ? s.hint : {};
    return Object.assign({}, s, { notes: c.notes || s.notes, kind: c.kind || s.kind, lesson: c.lesson || s.lesson,
      done: s.done || !!S.planDone[i], idx: i });
  });
}

function renderPlan() {
  const p = S.plan;
  if (!p) return;
  const box = $('#plansteps'); box.innerHTML = '';
  const steps = planSteps();
  const cur = steps.find((s) => !s.done);
  $('#plantitle').textContent = 'Today\'s plan · ' + p.minutes + ' minutes';
  for (const s of steps) {
    const el = h('div', 'pstep' + (s.done ? ' done' : s === cur ? ' now' : ''));
    el.appendChild(h('span', 'k', s.done ? '✓' : String(s.idx + 1)));
    const body = h('div', 'grow');
    const name = s.type === 'jam' ? s.name : (s.what ? s.what + ': ' : '') + niceName(s.lesson === (S.plan.steps[s.idx] || {}).lesson ? s.name
      : (lessonFile(s.lesson) || {}).name || s.name);
    body.appendChild(h('div', 't', name));
    body.appendChild(h('div', 'd', s.type === 'jam' ? s.what + ' · ' + s.minutes + ' minutes'
      : notesLabel(s.notes) + ' · ' + (KIND_NAMES[s.kind] || s.kind) + ' · ' + s.minutes + ' minutes'));
    if (s.hint && !s.done) {
      const row = h('div', 'row hints');
      row.appendChild(h('span', 'hint', s.hint.text));
      for (const [label, val] of [[s.hint.keep, 'keep'], [s.hint.label, 'try']]) {
        const b = h('button', 'btn small' + ((S.planChoice[s.idx] || 'keep') === val ? ' sel' : ''), label);
        b.addEventListener('click', () => { S.planChoice[s.idx] = val; renderPlan(); });
        row.appendChild(b);
      }
      body.appendChild(row);
    }
    el.appendChild(body);
    box.appendChild(el);
  }
  $('#planstartwhat').textContent = cur ? 'step ' + (cur.idx + 1) : ': all done for today';
  $('#planstart').classList.toggle('dim', !cur);
  const y = p.yesterday;
  $('#yday').textContent = y ? y.minutes + ' minutes' : 'A fresh start';
  $('#ydaymore').textContent = y ? y.good_bars + ' good bars' + (y.bpm ? ' · best tempo ' + y.bpm : '') : 'Today is a good day to play.';
  $('#wdays').textContent = p.week.days + (p.week.days === 1 ? ' day' : ' days');
  $('#wmore').textContent = p.week.minutes + ' minutes. ' + (p.week.days >= 3 ? 'Steady practice. Lovely.' : 'Every bit counts.');
  $('#breaknote').textContent = PREF.break ? 'A break is suggested every ' + PREF.break + ' minutes. Stop whenever your hands feel tired.'
    : 'Stop whenever your hands feel tired.';
}

async function runStep(s) {
  if (!s) return;
  S.planRun = { idx: s.idx, until: Date.now() + s.minutes * 60000, name: s.type === 'jam' ? 'the jam' : niceName((lessonFile(s.lesson) || s).name) };
  if (s.type === 'jam') {
    if (S.train) await post('train/stop');
    show('jam');
    return;
  }
  await startAt(s.lesson, s.kind, s.notes, tempoFor(s.lesson, s.notes));
}

function checkPlanRun() {
  const r = S.planRun;
  if (!r || Date.now() < r.until) return;
  S.planRun = null;
  S.planDone[r.idx] = true;
  const next = planSteps().find((s) => !s.done);
  note('That\'s ' + Math.round(((S.plan.steps[r.idx] || {}).minutes || 0)) + ' minutes on ' + r.name + '. Nice work.',
    next ? 'Next: ' + (next.type === 'jam' ? 'Jam' : niceName((lessonFile(next.lesson) || next).name)) + ', when you are ready.'
      : 'That was the whole plan for today. Well done.',
    next ? [{ label: 'Next', go: () => runStep(next) }, { label: 'Not now' }] : [{ label: 'OK' }]);
  renderPlan();
}

// Progress
function saveRecord(r) {
  if (!r || !r.id) return;
  const local = LS.get('runs', []);
  if (!local.some((x) => x.id === r.id)) { local.push(r); LS.set('runs', local.slice(-2000)); }
  mergeRecords([r]);
  if (S.view === 'progress') renderProgress();
  if (S.view === 'today') loadPlan();
}

function mergeRecords(more) {
  const seen = new Map(S.records.map((r) => [r.id, r]));
  for (const r of more) seen.set(r.id, r);
  S.records = [...seen.values()].sort((a, b) => a.start - b.start);
}

async function loadProgress() {
  mergeRecords(LS.get('runs', []));
  try { mergeRecords((await getJSON('api/progress')).records || []); } catch (e) { /* the box is away: local only */ }
  renderProgress();
}

function dayKey(d) { return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }

function playedS(r) { return r.played_s != null ? r.played_s : r.seconds || 0; }

function renderProgress() {
  const recs = S.records.filter((r) => r.played_s !== 0), today = new Date();      // 0: nobody played in it
  const byDay = {};
  for (const r of recs) { const d = byDay[r.day] || (byDay[r.day] = { s: 0, good: 0 }); d.s += playedS(r); d.good += r.good_bars || 0; }
  let wmin = 0, wdays = 0, wgood = 0;
  const days = $('#days'); days.innerHTML = '';
  const mins = [];
  for (let k = 13; k >= 0; k--) {
    const d = new Date(today); d.setDate(today.getDate() - k);
    const v = byDay[dayKey(d)];
    const m = v ? Math.round(v.s / 60) : 0;
    mins.push([d, m]);
    if (k < 7 && v) { wmin += m; wdays += 1; wgood += v.good; }
  }
  const top = Math.max(15, ...mins.map((x) => x[1]));
  for (const [d, m] of mins) {
    const c = h('div');
    c.appendChild(h('em', '', m ? String(m) : ''));
    const bar = h('i', m ? '' : 'zero'); bar.style.height = (m / top * 150) + 'px'; c.appendChild(bar);
    c.appendChild(h('small', '', 'SMTWTFS'[d.getDay()]));
    days.appendChild(c);
  }
  $('#pgmin').textContent = wmin;
  $('#pgdays').textContent = 'minutes on ' + wdays + (wdays === 1 ? ' day' : ' days');
  $('#pggood').textContent = wgood;
  const by = {};
  for (const r of recs) {
    const k = r.file || r.lesson;
    const x = by[k] || (by[k] = { name: r.name, notes: new Set(), days: new Set(), s: 0, good: 0, lo: 999, hi: 0 });
    x.notes.add(notesLabel(r.notes)); x.days.add(r.day); x.s += playedS(r); x.good += r.good_bars || 0;
    x.lo = Math.min(x.lo, r.bpm_start || 999); x.hi = Math.max(x.hi, r.bpm_top || 0);
  }
  const tb = $('#pgtable'); tb.innerHTML = '';
  for (const k of Object.keys(by).sort((a, b) => a - b)) {
    const x = by[k], tr = h('tr'), m = memo(Number(k));
    const hi = m ? m.best_bpm || 0 : x.hi;                     // the best tempo played well, not one only tried
    for (const [v, num] of [[k + ' · ' + niceName(x.name), 0], [[...x.notes].join(' · '), 0], [x.days.size, 1],
      [Math.round(x.s / 60), 1], [x.good, 1], [x.lo < 999 ? (hi > x.lo ? x.lo + ' → ' + hi : x.lo) : '–', 1]]) {
      const td = h('td', num ? 'num' : '', String(v)); tr.appendChild(td);
    }
    tb.appendChild(tr);
  }
  $('#pgempty').hidden = recs.length > 0;
  const mv = $('#pgmoved'), moved = ((S.memory && S.memory.moved) || []).slice(0, 3);
  mv.innerHTML = '';
  for (const x of moved) {
    const el = h('div', 'moved');
    el.appendChild(h('b', '', niceName(x.name))); el.appendChild(h('span', '', cap(x.text)));
    mv.appendChild(el);
  }
  if (!moved.length) mv.appendChild(h('div', 'muted', 'Play a little and it shows up here.'));
  const runs = $('#pgruns'); runs.innerHTML = '';
  const playable = recs.filter((r) => r.replay).slice(-30).reverse();
  for (const r of playable) {
    const el = h('div', 'runitem');
    const d = h('div', 'grow');
    d.appendChild(h('b', '', niceName(r.name)));
    const when = new Date(r.start * 1000);
    d.appendChild(h('small', '', (r.day === dayKey(new Date()) ? 'today ' : r.day.slice(5) + ' ') +
      String(when.getHours()).padStart(2, '0') + ':' + String(when.getMinutes()).padStart(2, '0') + ' · ' + r.good_bars + ' good bars'));
    el.appendChild(d);
    const b = h('button', 'btn small', '↺ Replay');
    b.addEventListener('click', () => openRun(r.id));
    el.appendChild(b);
    runs.appendChild(el);
  }
  $('#pgnoruns').hidden = playable.length > 0;
}

async function openRun(id) {
  try {
    const j = await getJSON('api/take?id=' + encodeURIComponent(id));
    if (j && j.take) return openReplay(j.take, 'progress');
  } catch (e) { /* the box is away */ }
  note('That replay is on the box', 'It opens when the box can be reached.', null, 5000);
}

// The jam feed: what the coach heard, kept (the box keeps it in its log, this iPad keeps a copy)
function onFeed(ev) {
  if (ev.cleared) { S.feed = []; S.feedClearedAt = ev.ts || Date.now(); LS.set('feedClearedAt', S.feedClearedAt); }
  if (ev.cleared_at) { S.feedClearedAt = Math.max(S.feedClearedAt, ev.cleared_at); LS.set('feedClearedAt', S.feedClearedAt); }
  addFeed(ev.items || [], true);
}

function addFeed(items, rebuild) {
  const seen = new Map(S.feed.map((x) => [x.id, x]));
  let fresh = false;
  for (const it of items) { if (!seen.has(it.id)) fresh = true; seen.set(it.id, it); }
  S.feed = [...seen.values()].filter((x) => x.ts > S.feedClearedAt).sort((a, b) => a.ts - b.ts).slice(-300);
  LS.set('feed', S.feed.slice(-150));
  if (rebuild || fresh) renderFeed(rebuild ? null : items);
}

function clock(ts) { const d = new Date(ts); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); }

function feedEl(it) {
  const el = h('div', 'fitem k-' + it.kind);
  el.dataset.id = it.id;
  const when = h('div', 'fwhen'); when.appendChild(h('b', '', clock(it.ts))); when.appendChild(h('small', '', it.bpm ? it.bpm + ' BPM' : ''));
  el.appendChild(when);
  const body = h('div', 'grow'); body.style.minWidth = '0';
  const act = h('div', 'fact');
  if (it.kind === 'phrase') {
    const t = h('div', 'ft', it.name + ' ');
    t.appendChild(h('span', '', '· ' + it.phrase + '-bar groove, ' + it.steady + (it.like_lesson ? ' · like lesson ' + it.like_lesson : '')));
    body.appendChild(t);
    const m = it.take && it.take.marks;
    if (m) body.appendChild(h('div', 'fs', m.windows[0].summary));
    const cv = h('canvas', 'grid mini'); body.appendChild(cv); el._draw = () => drawTake(cv, it.take, 0, null, null);
    const b = h('button', 'btn primary', '↺ Replay'); b.addEventListener('click', () => openReplay(it.take, 'jam', it)); act.appendChild(b);
  } else if (it.kind === 'idea') {
    const t = h('div', 'ft', 'Idea: ' + it.text + ' '); if (it.name) t.appendChild(h('span', '', '· for the ' + it.name.toLowerCase()));
    body.appendChild(t);
    const cv = h('canvas', 'grid mini'); body.appendChild(cv);
    el._draw = () => drawGrid(cv, { lanes: lanesOf(it.rows), start: 0, steps: Object.values(it.rows)[0].length, spb: 16, spbeat: 4,
      head: null, changed: changedCells(it.base, it.rows) });
    const b = h('button', 'btn', '🔊 Hear it'); b.addEventListener('click', () => post('jam/hear', { rows: it.rows, bpm: it.bpm })); act.appendChild(b);
  } else {
    body.appendChild(h('div', 'ft', cap(it.text)));
  }
  el.appendChild(body);
  if (act.children.length) el.appendChild(act);
  return el;
}

function renderFeed(added) {
  const list = $('#feedlist');
  $('#feedn').textContent = S.feed.length ? String(S.feed.length) : '';
  $('#feedinfo').textContent = S.feed.length ? S.feed.length + ' kept · newest on top · tap Replay to see and hear a groove again'
    : 'Everything the coach hears stays here, newest on top. Play a little and it fills up.';
  if (added) {
    for (const it of added) { if (list.querySelector('[data-id="' + it.id + '"]')) continue; const el = feedEl(it); list.prepend(el); if (S.view === 'jam' && S.jamPane === 'feed' && el._draw) el._draw(); }
    return;
  }
  list.innerHTML = '';
  for (const it of [...S.feed].reverse()) list.appendChild(feedEl(it));
  if (S.view === 'jam' && S.jamPane === 'feed') drawFeed();
}
function drawFeed() { for (const el of $$('#feedlist .fitem')) if (el._draw) el._draw(); }

function renderJamPane() {
  $('#jampane-now').hidden = S.jamPane !== 'now';
  $('#jampane-feed').hidden = S.jamPane !== 'feed';
  selectJamSeg();
  if (S.jamPane === 'feed') drawFeed(); else renderJam();
}
function selectJamSeg() { for (const b of $$('#jamseg button')) b.classList.toggle('sel', b.dataset.jam === S.jamPane); }

function changedCells(base, rows) {
  const ch = new Set();
  for (const [r, cells] of Object.entries(rows || {}))
    for (let i = 0; i < cells.length; i++) {
      const was = base && base[r] ? base[r][i] : '-';
      if ((was === '-') !== (cells[i] === '-')) ch.add(r + ':' + i);
    }
  return ch;
}

// Replay: a take (bars as played, against the grid) drawn and animated at its own tempo, played on the unit if asked
function laneIdx(lanes, r) {
  const i = lanes.findIndex((l) => l.role === r);
  if (i >= 0) return i;
  const a = LANE_ALIAS[r] || r;
  return lanes.findIndex((l) => (LANE_ALIAS[l.role] || l.role) === a);
}

function takeView(take, first, count, ideal) {
  const spb = take.steps_per_bar, bars = take.bars.slice(first, first + count);
  const lanes = lanesOf(take.rows).map((ln) => ({ role: ln.role, name: ln.name, cells: bars.map((b) => {
    let s = ''; const N = ln.cells.length;
    for (let j = 0; j < spb; j++) s += ln.cells[((b.lb || 0) * spb + j) % N];
    return s;
  }).join('') }));
  const marks = [], edges = [];
  let t0 = 0;
  bars.forEach((bar, k) => {
    const mk = take.marks.bars[first + k], step = bar.ms / spb;
    edges.push(t0);
    for (const n of mk.notes) {
      const lane = laneIdx(lanes, n.r); if (lane < 0) continue;
      if (ideal) marks.push({ lane, pos: k * spb + n.s, cls: 'on', v: n.v || 96, at: t0 + n.s * step });
      else if (n.st === 'missed') marks.push({ lane, pos: k * spb + n.s, ring: true, at: t0 + n.s * step });
      else marks.push({ lane, pos: k * spb + n.t / step, cls: n.near ? 'near' : n.st, v: n.v, at: t0 + n.t });
    }
    if (!ideal) for (const x of mk.extras) {
      const lane = laneIdx(lanes, x.r); if (lane < 0) continue;
      marks.push({ lane, pos: k * spb + x.t / step, cls: 'extra', v: x.v, at: t0 + x.t });
    }
    t0 += bar.ms;
  });
  edges.push(t0);
  return { lanes, marks, dur: t0, edges, spb, steps: bars.length * spb, beats: take.beats || 4 };
}

function drawTake(cv, take, first, count, at, ideal) {
  const w = take.marks.windows[0];
  const tv = takeView(take, first || 0, count || (w ? w.count : take.bars.length), ideal);
  let head = null, hits = tv.marks;
  if (at != null && at < tv.dur) {
    const k = tv.edges.findIndex((e, i) => at >= e && at < tv.edges[i + 1]);
    const pos = (k + (at - tv.edges[k]) / (tv.edges[k + 1] - tv.edges[k])) * tv.spb;
    head = pos / tv.steps;
    hits = tv.marks.filter((m) => m.at <= at);
  }
  drawGrid(cv, { lanes: tv.lanes, start: 0, steps: tv.steps, spb: tv.spb, spbeat: tv.spb / tv.beats, head, hits });
  return tv;
}

function openReplay(take, from, item) {
  if (!take || !take.marks) return;
  S.replay = { take, from: from || S.view, item, win: take.marks.show || 0, t0: null, ideal: false };
  show('replay');
}

function startReplay(ideal) {
  const r = S.replay; if (!r) return;
  const tk = r.take, w = tk.marks.windows[r.win] || tk.marks.windows[0];
  r.ideal = !!ideal;
  r.t0 = performance.now() + 400;
  $('#rptitle').textContent = tk.kind === 'run' ? niceName(tk.title) : tk.title;
  $('#rpsub').textContent = (tk.kind === 'run' ? 'Lesson ' + (tk.lesson || '') + ' · ' + notesLabel(tk.notes) : 'Jam') + ' · ' +
    (tk.bpm ? tk.bpm + ' BPM' : '') + (r.item ? ' · ' + clock(r.item.ts) : '');
  const many = tk.marks.windows.length > 1;
  $('#rpwin').textContent = w.count === 1 ? 'bar ' + (w.first + 1) : 'bars ' + (w.first + 1) + '–' + (w.first + w.count) +
    (many ? ' of ' + tk.bars.length : '');
  $('#rpprev').classList.toggle('dim', r.win === 0); $('#rpnext').classList.toggle('dim', r.win >= tk.marks.windows.length - 1);
  $('#rpprev').hidden = $('#rpnext').hidden = !many;
  $('#rpsummary').textContent = r.ideal ? 'This is how it is written: every note on its step.' : w.summary;
  $('#rpunit').classList.toggle('dim', !S.online);
  $('#rpright').classList.toggle('dim', !S.online);
}

function drawReplay() {
  const r = S.replay; if (!r) return;
  const w = r.take.marks.windows[r.win] || r.take.marks.windows[0];
  const at = r.t0 == null ? null : performance.now() - r.t0;
  drawTake($('#rpgrid'), r.take, w.first, w.count, at == null ? null : Math.max(0, at), r.ideal);
}

async function replayOnUnit(which) {
  const r = S.replay; if (!r) return;
  const w = r.take.marks.windows[r.win] || r.take.marks.windows[0];
  const out = await post('replay', { id: r.take.id, which, first: w.first, count: w.count });
  if (out.ok) startReplay(which === 'right');
}

function holdToClear(btn, ms, go) {
  let timer = null;
  const stop = () => { clearTimeout(timer); timer = null; btn.classList.remove('holding'); };
  btn.addEventListener('pointerdown', (e) => {
    e.preventDefault(); btn.classList.add('holding');
    timer = setTimeout(() => { stop(); go(); }, ms);
  });
  for (const ev of ['pointerup', 'pointerleave', 'pointercancel']) btn.addEventListener(ev, stop);
  btn.addEventListener('click', () => { if (!timer) note('Hold the button to clear the feed', 'A single tap keeps everything.', null, 3500); });
}

// The coach's voice from the iPad (Web Speech): only the newest waiting tip is spoken, one older than 3 s is dropped,
// as the box's speaker does. Safari speaks only after a tap, so the first tap anywhere unlocks it.
const Speech = {
  unlocked: false, pending: null, speaking: false, timer: null,
  ok() { return 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window; },
  on() { return PREF.voice === 'ipad' || PREF.voice === 'both'; },
  unlock() {
    if (this.unlocked || !this.ok()) return;
    const u = new SpeechSynthesisUtterance(' '); u.volume = 0;
    window.speechSynthesis.speak(u);
    this.unlocked = true;
    renderVoiceChip();
    this.pump();
  },
  voice() {
    const vs = window.speechSynthesis.getVoices() || [];
    return vs.find((v) => /^en[-_](GB|US)/i.test(v.lang) && /samantha|daniel|serena|google/i.test(v.name)) ||
      vs.find((v) => /^en/i.test(v.lang)) || null;
  },
  say(text, ts, force) {
    if (!text || !this.ok() || (!force && !this.on())) return;
    this.pending = { text: cap(text), ts: ts || serverNow() };
    this.pump();
  },
  pump() {
    if (this.speaking || !this.pending) return;
    if (!this.unlocked) { renderVoiceChip(); return; }
    const p = this.pending; this.pending = null;
    if (serverNow() - p.ts > 3000) return;                     // stale: something newer will come
    const u = new SpeechSynthesisUtterance(p.text);
    const v = this.voice(); try { if (v) u.voice = v; } catch (e) { /* not a voice this browser knows */ }
    u.lang = v ? v.lang : 'en-GB'; u.rate = 0.95; u.pitch = 1;
    const done = () => { clearTimeout(this.timer); this.speaking = false; this.pump(); };
    u.onend = done; u.onerror = done;
    this.speaking = true;
    this.timer = setTimeout(done, 15000);                     // in case the end never comes
    window.speechSynthesis.speak(u);
  },
};

function renderVoiceChip() { $('#voicechip').hidden = Speech.unlocked || !Speech.on() || !Speech.ok(); }

async function sendVoice(test) {
  if (DEMO) return;
  const box = PREF.voice === 'box' || PREF.voice === 'both';
  try {
    await fetch('api/voice', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(test ? { box, test: true } : { box }) });
  } catch (e) { /* the box is away: sent again when it is back */ }
}

// Settings
function renderSettings() {
  const st = S.settings || {};
  for (const el of $$('[data-set]')) {
    const k = el.dataset.set;
    el.querySelector('.sw').classList.toggle('on', !!st[k]);
    el.classList.toggle('dim', (k === 'voice' && !st.speech) || (k === 'ai' && !st.ai_available));
  }
  for (const el of $$('[data-local]')) el.querySelector('.sw').classList.toggle('on', !!PREF[el.dataset.local]);
  selectSeg('often', st.often || 'calm');
  selectSeg('voice', PREF.voice);
  $('#voicenote').textContent = { box: 'from the box, into the headphones', ipad: 'spoken by this iPad',
    both: 'from the box and this iPad', off: 'tips on screen only' }[PREF.voice] +
    ((PREF.voice === 'box' || PREF.voice === 'both') && !st.speech ? ' (the box has no speaker set up)' : '');
  renderVoiceChip();
  selectSeg('break', PREF.break); selectSeg('lead', PREF.lead); selectSeg('text', PREF.text);
  document.body.classList.toggle('larger', PREF.text === 'larger');
  $('#boxstate').textContent = !S.box ? 'Not reachable' : S.online ? 'Connected' : 'Waiting for the unit';
  $('#boxmore').innerHTML = '';
  $('#boxmore').append(S.online ? 'SamplePad Pro · firmware ' + (S.version || '?') +
    ({ usb: ' · on USB', network: ' · over the network' }[S.via] || '') : (S.why || ''));
  $('#boxmore').appendChild(h('br'));
  $('#boxmore').append((S.unitLessons.length || S.lessons.length) + ' lessons' + (S.unitLessons.length ? ' on the card' : ''));
  if (DEMO) { $('#boxmore').appendChild(h('br')); $('#boxmore').append('Demo: made-up data, no unit'); }
}

// Break reminder and the session timer
function tickTimer() {
  const now = Date.now();
  if (!tickTimer.last || now - tickTimer.last > 1000) {
    tickTimer.last = now;
    checkPlanRun();
    const m = S.sessionStart ? Math.floor((now - S.sessionStart) / 60000) : null;
    $('#timertext').textContent = m == null ? 'ready when you are' : m + ' min' + (PREF.break ? ' · break at ' + PREF.break : '');
    if (m != null && PREF.break && m >= PREF.break && !S.breakShown) {
      S.breakShown = true;
      note(PREF.break + ' minutes. Time for a short break?', 'Shake out the hands, have a drink. Everything waits for you.',
        [{ label: 'OK', go: () => { S.sessionStart = null; } }]);
    }
  }
}

// --- the controls ------------------------------------------------------------------------------------------------------------

function wire() {
  $$('nav button').forEach((b) => b.addEventListener('click', () => show(b.dataset.v)));
  for (const seg of $$('[data-pick]')) {
    seg.addEventListener('click', async (e) => {
      const b = e.target.closest('button'); if (!b) return;
      const group = seg.dataset.pick, val = b.dataset.val;
      if (group === 'kind' || group === 'notes') {
        S.pick[group] = val; S.picked = true;
        if (group === 'notes') S.pick.bpm = tempoFor(S.pick.lesson, val);      // each note value has its own tempo
        renderLessons(); if (group === 'notes') demoAgain();
      }
      else if (group === 'boost') { selectSeg(group, val); await post('boost', { value: val }); }
      else if (group === 'window') { selectSeg(group, val); await post('window', { value: val }); }
      else if (group === 'often') { selectSeg(group, val); await post('coach', { often: val }); }
      else if (group === 'voice') { PREF.voice = val; LS.set('prefs', PREF); renderSettings(); Speech.unlock(); sendVoice(); }
      else {
        PREF[group] = group === 'break' ? Number(val) : val; LS.set('prefs', PREF);
        S.breakShown = false; renderSettings(); renderLessons(); renderPlan();
      }
    });
  }
  $('#pkminus').addEventListener('click', () => { S.picked = true; const L = lessonFile(S.pick.lesson) || {}; S.pick.bpm = Math.max(30, (S.pick.bpm || L.bpm_start || 40) - 2); renderLessons(); demoAgain(); });
  $('#pkplus').addEventListener('click', () => { S.picked = true; const L = lessonFile(S.pick.lesson) || {}; S.pick.bpm = Math.min(280, (S.pick.bpm || L.bpm_start || 40) + 2); renderLessons(); demoAgain(); });
  $('#pkdemo').addEventListener('click', toggleDemo); renderDemo();
  $('#pkstart').addEventListener('click', () => startAt(S.pick.lesson, S.pick.kind, S.pick.notes, S.pick.bpm));
  $('#pkfresh').addEventListener('click', () => startAt(S.pick.lesson, S.pick.kind, S.pick.notes, null));
  $('#nextgo').addEventListener('click', () => { const s = S.insights && S.insights.next; if (s) startAt(s.lesson, s.kind, s.notes, s.bpm); });
  for (const [id, fresh] of [['#continue', false], ['#contfresh', true]]) $(id).addEventListener('click', () => {
    const m = S.memory && S.memory.last;
    if (m) { S.planRun = null; startAt(m.lesson, m.kind, m.notes, fresh ? null : m.bpm); }
  });
  $('#slower').addEventListener('click', () => { const t = (S.train && S.train.tempo) || S.state.tempo; if (t) post('tempo', { bpm: Math.max(30, t - 4) }); });
  $('#easier').addEventListener('click', () => {
    const t = S.train, e = EASIER[S.state.notes];
    if (t && e) startLesson({ lesson: t.lesson, kind: t.kind, notes: e, bpm: t.tempo });
  });
  $('#prstop').addEventListener('click', () => post('train/stop'));
  $('#prreplay').addEventListener('click', () => { if (S.lastTake) openReplay(S.lastTake, 'practice'); });
  for (const b of $$('#jamseg button')) b.addEventListener('click', () => { S.jamPane = b.dataset.jam; renderJamPane(); });
  holdToClear($('#feedclear'), 1500, async () => {
    const out = await post('feed/clear', { confirm: true });
    if (out.ok) { onFeed({ cleared: true, items: [], ts: Date.now() }); note('The feed is cleared', 'New grooves and tips will fill it again.', null, 4000); }
  });
  $('#rpback').addEventListener('click', () => { const f = (S.replay || {}).from || 'jam'; show(f); });
  $('#rpplay').addEventListener('click', () => startReplay(false));
  $('#rpunit').addEventListener('click', () => replayOnUnit('played'));
  $('#rpright').addEventListener('click', () => replayOnUnit('right'));
  $('#rpprev').addEventListener('click', () => { const r = S.replay; if (r && r.win > 0) { r.win -= 1; startReplay(); } });
  $('#rpnext').addEventListener('click', () => { const r = S.replay; if (r && r.win < r.take.marks.windows.length - 1) { r.win += 1; startReplay(); } });
  $('#hear').addEventListener('click', () => { const v = S.jam && S.jam.variation; if (v) post('jam/hear', { rows: v.rows, bpm: S.jam.bpm }); });
  $('#kitprev').addEventListener('click', () => post('kit', { step: -1 }));
  $('#kitnext').addEventListener('click', () => post('kit', { step: 1 }));
  $('#mminus').addEventListener('click', () => post('tempo', { step: -1 }));
  $('#mplus').addEventListener('click', () => post('tempo', { step: 1 }));
  $('#mminus5').addEventListener('click', () => post('tempo', { bpm: Math.max(30, (S.state.tempo || 60) - 5) }));
  $('#mplus5').addEventListener('click', () => post('tempo', { bpm: Math.min(280, (S.state.tempo || 60) + 5) }));
  $('#mtoggle').addEventListener('click', () => post('metro', { on: !S.state.metro }));
  for (const el of $$('[data-help]')) el.addEventListener('click', () => post('help', { name: el.dataset.help, on: !S.state[el.dataset.help] }));
  for (const el of $$('[data-set]')) el.addEventListener('click', () => post('coach', { [el.dataset.set]: !S.settings[el.dataset.set] }));
  for (const el of $$('[data-local]')) el.addEventListener('click', () => { PREF[el.dataset.local] = !PREF[el.dataset.local]; LS.set('prefs', PREF); renderSettings(); renderTips(); });
  $('#planstart').addEventListener('click', () => runStep(planSteps().find((s) => !s.done)));
  $('#homebtn').addEventListener('click', () => { $('#homehow').hidden = !$('#homehow').hidden; });
  $('#testvoice').addEventListener('click', () => {
    Speech.unlock();
    if (Speech.on()) Speech.say('This is the coach. Nice and easy, you are doing well.', serverNow(), true);
    if (PREF.voice === 'box' || PREF.voice === 'both') sendVoice(true);
    if (PREF.voice === 'off') note('The voice is off', 'Pick Box, iPad or Both to hear the tips.', null, 4000);
  });
  for (const ev of ['click', 'touchend']) document.addEventListener(ev, () => Speech.unlock(), true);
  window.addEventListener('hashchange', () => show(location.hash.slice(1)));
  window.addEventListener('resize', () => { renderLessons(); renderJam(); drawFeed(); });
}

async function boot() {
  colours();
  wire();
  for (const src of DEMO ? ['demo-feed.js', 'demo.js'] : [])
    await new Promise((ok) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = ok; document.head.appendChild(s); });
  try { const j = await getJSON('api/lessons'); S.lessons = j.lessons || []; } catch (e) { /* offline */ }
  mergeRecords(LS.get('runs', []));
  if (!DEMO) S.memory = LS.get('memory', null);
  renderMemory();
  S.feedClearedAt = LS.get('feedClearedAt', 0);
  addFeed(LS.get('feed', []), true);
  connect();
  show(location.hash.slice(1) || 'today');
  renderSettings();
  requestAnimationFrame(frame);
  if ('serviceWorker' in navigator && !DEMO) navigator.serviceWorker.register('sw.js').catch(() => {});
}
window.spadweb = S;          // for the page test (firmware/test_spadweb_page.js)
boot();
