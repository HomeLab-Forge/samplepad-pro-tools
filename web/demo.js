// Demo mode (?demo): made-up data in place of the box, so the page can be tried, and shown, without the unit.
// Commands change the made-up state the way the unit would; hits are played to the lesson on screen.
'use strict';
(function () {
  const NAMES = ['SINGLES L . R .', 'SINGLES L R L R', 'DOUBLE LL..RR..', 'DOUBLES LL RR', 'PARAD LRLL RLRR',
    'P.DIDDLE LRLLRR', 'DBL PARA LRLRLL', 'FIVE LLRRL', 'SEVEN LLRRLLR', 'HI-HAT 8THS', 'HAT + SNARE', 'BASIC ROCK',
    'KICK ON 3 AND', '8TH GROOVES', 'BEAT + CRASH', 'BEAT ON RIDE', 'HALF TIME', 'FLOOR TOM BEAT', 'OPEN HI-HAT',
    'TOM ENDINGS', '8TH FILL', '16TH FILL', 'GHOST NOTES', 'EXAM'];
  const ROWS = { 1: { SN: 'x-x-' }, 2: { SN: 'xxxx' }, 5: { SN: 'xxxxxxxx' }, 10: { HH: 'xxxxxxxx' },
    11: { HH: 'xxxxxxxx', SN: '--x---x-' }, 12: { HH: 'xxxxxxxx', SN: '--x---x-', KK: 'x---x---' } };
  const KITS = ['BIGRUSTY', 'DRSKIT', 'MULDJORD', 'NAKED', 'SALAMNDR', 'SMDRUMS', 'TR808', 'UNRULY', 'USER_001', 'VIRTUOSO', 'ROCKKIT'];
  const lessons = NAMES.map((name, i) => {
    const n = i + 1, rows = ROWS[n] || { HH: 'xxxxxxxx', SN: '--x---x-', KK: 'x---x---' };
    const grid = Object.values(rows)[0].length;
    return { number: n, file: name, name, rows, grid, steps: grid, beats: 4, bars: 1, bpm_start: 40,
      bpm_goal: n < 5 || n === 21 ? 80 : n < 10 ? 70 : 90, error: null };
  });
  const day = (k) => { const d = new Date(); d.setDate(d.getDate() - k); return d.getFullYear() + '-' +
    String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const records = [];
  [[13, 1, '1/4', 9, 20, 40, 44], [12, 1, '1/4', 12, 30, 40, 46], [10, 2, '1/4', 14, 36, 40, 48], [7, 1, '1/8', 11, 28, 40, 50],
    [6, 2, '1/4', 13, 34, 40, 50], [4, 5, '1/4', 8, 22, 40, 44], [3, 12, 'AS WRITTEN', 14, 40, 40, 48], [2, 5, '1/4', 11, 31, 40, 44],
    [1, 12, 'AS WRITTEN', 14, 36, 40, 52]].forEach(([k, n, notes, min, good, lo, hi], i) => records.push({
    id: 'demo-' + i, day: day(k), start: Date.now() / 1000 - k * 86400, file: n, lesson: n, name: NAMES[n - 1], kind: 'guided',
    notes, seconds: min * 60, bars: Math.round(good / 0.8), good_bars: good, bpm_start: lo, bpm_top: hi, replay: k <= 3 }));
  const INSIGHTS = { day: day(1), strokes: 320, part: false,
    now: { on: 78, bias: -22, spread: 48, bounces: 9 }, usual: { on: 71, spread: 55 },
    course: [[46, 70], [46, 78], [48, 80], [48, 86], [50, 82], [50, 79], [52, 76], [54, 52]].map(([bpm, on]) => ({ bpm, on })),
    patterns: [{ good: true, text: '78 of 100 strokes right on the click. Lovely.' },
      { good: false, text: '52 BPM was steady. 54 was a bit quick for now.' },
      { good: false, text: 'The stick often touches twice: 9 times in 100 strokes. Try a looser grip and a lower, slower stroke.' }],
    next: { lesson: 12, kind: 'guided', notes: 'as_written', bpm: 50, title: 'Back to where it was steady',
      why: '50 BPM went well. Let it settle there before going up.' } };
  const FEED = window.DemoFeed || { items: [], run: null };
  const feedItems = () => FEED.items.map((it) => Object.assign({}, it, { ts: Date.now() - it.ago * 1000 }));

  const st = { type: 'state', kit: 2, kit_name: 'DRSKIT', metro: 1, tempo: 46, beats: 4, boost: 2, window: 'GENTLE',
    notes: 'AS WRITTEN', card: 1, loading: 0, lock: 0, pulse: 1, accent: 1, dropout: 0, rx_channel: 16 };
  let train = null, run = null, src = null, clockStart = 0, settings = { type: 'settings', voice: true, often: 'calm',
    speech: true, coach: true, ai: true, ai_available: true, resume: true };
  const rnd = (() => { let s = 7; return () => { s = (s * 16807) % 2147483647; return s / 2147483647; }; })();
  const emit = (ev) => { ev.ts = Date.now(); if (src && src.onmessage) src.onmessage({ data: JSON.stringify(ev) }); };
  const barMs = () => 4 * 60000 / st.tempo;

  function startRun(n, kind, notes) {
    const L = lessons[n - 1];
    st.notes = notes === 'as_written' ? 'AS WRITTEN' : notes;
    const spb = notes in { '1/4': 1, '1/8': 1, '1/16': 1 } ? 4 * { '1/4': 1, '1/8': 2, '1/16': 4 }[notes] : L.grid;
    clockStart = Date.now() + 300;
    train = { type: 'train', mode: 'run', lesson: n, lessons: 24, kind, error: 'none', tempo: st.tempo, bpm_start: L.bpm_start,
      bpm_goal: L.bpm_goal, beats: 4, steps_per_bar: spb, bars: Math.max(1, L.steps / spb), step: 0, name: L.name, file: n,
      window_ms: 200 };
    run = { type: 'run', active: true, name: L.name, lesson: n, bars: 15, good_bars: 12, streak: 4, best_streak: 6, bpm_top: st.tempo };
    emit(st); emit(train); emit(run);
    emit({ type: 'clock', bar_start: clockStart, bar_ms: barMs(), beats: 4, steps_per_bar: spb, bars: train.bars, lesson_bar: 0, exact: true });
    emit({ type: 'bar', on_time: 7, expected: 8, early: 1, late: 0, wrong: 0, good: true, good_bars: 12, streak: 4 });
    // the bars already played: hits just before the playhead
    const L2 = lessons[n - 1], stepMs = barMs() / spb, past = [];
    for (let s = -7; s <= 0; s++) for (const [r, cells] of Object.entries(L2.rows)) {
      const c = cells[((s % cells.length) + cells.length) % cells.length];
      if (c !== '-' && c !== '.') past.push([r, s]);
    }
    past.forEach(([r, s], i) => {
      const off = [10, -40, 30, 0, -60, 20, -170, 15, 40, 330, 0, 25][i % 12];
      const t = clockStart + s * stepMs + off;
      emit({ type: 'hit', loc: { HH: 15, SN: 7, KK: 6 }[r] || 7, role: r, vel: 80 + Math.round(rnd() * 40), t,
        verdict: Math.abs(off) <= 125 ? 'on' : Math.abs(off) <= 250 ? 'near' : 'loose', offset_ms: off, counted: true });
    });
  }

  function source() {
    src = { onopen: null, onmessage: null, onerror: null };
    setTimeout(() => {
      src.onopen && src.onopen();
      emit({ type: 'status', online: true, why: '', version: '0.17' });
      emit(st);
      emit({ type: 'kits', kits: KITS.map((k, i) => ({ number: i + 1, card: i >= 10 ? 1 : 0, name: k })) });
      emit({ type: 'unit_lessons', lessons: NAMES.map((name, i) => ({ number: i + 1, bad: 0, name })) });
      emit(settings);
      emit({ type: 'tip', text: 'four good bars, well done. Keep the shoulders loose', by: 'coach' });
      emit({ type: 'jam', bpm: 72, tempo: 72, steady: 'steady', steady_ms: 14, source: 'inferred', bars: 8, phrase: 2, repeats: 6,
        loosens_at_bar: 2, drift: null,
        stats: { HH: { words: 'a touch ahead on the &s' }, SN: { words: 'even' }, KK: { words: 'steady' } },
        groove: { steps: 32, name: 'Rock beat', like_lesson: 12, rows: { HH: 'x-x-x-x-x-x-x-x-x-x-x-x-x-x-x-x-',
          SN: '----x-------x-------x-------x---', KK: 'x-------x-------x-------x-------' } },
        variation: { text: 'Kick on the & of 3', change: { step: 10, role: 'KK', added: true }, rows: {
          HH: 'x-x-x-x-x-x-x-x-x-x-x-x-x-x-x-x-', SN: '----x-------x-------x-------x---', KK: 'x-------x-x-----x-------x-x-----' } },
        suggestion: { text: 'lovely steady groove. Let the hi-hat sit back a little on the &s', kind: 'tip' } });
      startRun(12, 'guided', 'as_written');
      emit({ type: 'feed', items: feedItems(), cleared_at: 0 });
      if (FEED.run && window.spadweb) window.spadweb.lastTake = FEED.run;
      setInterval(() => {                                   // play along: the next step's notes, a little off
        if (!train || !src) return;
        const L = lessons[train.lesson - 1], spb = train.steps_per_bar, stepMs = barMs() / spb;
        const s = Math.floor((Date.now() - clockStart) / stepMs);
        if (s === startRun.last) return;
        startRun.last = s;
        for (const [r, cells] of Object.entries(L.rows)) {
          const c = cells[((s % cells.length) + cells.length) % cells.length];
          if (c === '-' || c === '.') continue;
          const off = Math.round((rnd() - 0.5) * 160);
          setTimeout(() => emit({ type: 'hit', loc: { HH: 15, SN: 7, KK: 6 }[r] || 7, role: r, vel: 70 + Math.round(rnd() * 50),
            t: clockStart + s * stepMs + off, verdict: Math.abs(off) <= 60 ? 'on' : 'near', counted: true }), Math.max(0, off));
        }
      }, 30);
    }, 50);
    return src;
  }

  function plan() {
    const today = day(0);
    return { day: today, minutes: 15, week: { days: 4, minutes: 46 }, yesterday: { minutes: 14, good_bars: 36, bpm: 52 },
      steps: [
        { type: 'lesson', lesson: 2, name: NAMES[1], kind: 'guided', notes: '1/4', minutes: 3, done: true, what: 'Warm up', hint: null },
        { type: 'lesson', lesson: 5, name: NAMES[4], kind: 'guided', notes: '1/4', minutes: 4, done: false,
          hint: { text: '1/4 went well twice. Try 1/8?', notes: '1/8', label: 'Try 1/8', keep: 'Keep 1/4' } },
        { type: 'lesson', lesson: 12, name: NAMES[11], kind: 'guided', notes: 'as_written', minutes: 5, done: false,
          hint: { text: 'Guided went well twice. Try Graduation?', kind: 'grad', label: 'Try Graduation', keep: 'Keep Guided' } },
        { type: 'jam', name: 'Jam: play anything you like', minutes: 3, done: false, what: 'The coach listens and suggests', hint: null }] };
  }

  function memory() {
    const M = (n, status, kind, notes, bpm, last, best, minutes, runs) => ({ lesson: n, name: NAMES[n - 1], status, kind, notes, bpm,
      start: 40, goal: lessons[n - 1].bpm_goal, last_bpm: last, best_bpm: best, minutes, runs, by_notes: { [notes]: bpm },
      window: 'gentle', day: day(1) });
    const list = [M(1, 'done', 'guided', '1/8', 80, 80, 80, 32, 3), M(2, 'going well', 'guided', '1/4', 46, 50, 50, 27, 2),
      M(5, 'learning', 'guided', '1/4', 40, 44, 44, 19, 2), M(12, 'going well', 'grad', 'as_written', 48, 54, 52, 28, 2)];
    return { lessons: list, last: list[3], moved: [
      { lesson: 1, name: NAMES[0], text: 'goal tempo reached: 80 BPM' },
      { lesson: 12, name: NAMES[11], text: 'new this week, already at 52 BPM' },
      { lesson: 5, name: NAMES[4], text: '19 more minutes' }] };
  }

  async function get(path) {
    if (path === 'api/memory') return memory();
    if (path === 'api/lessons') return { lessons };
    if (path === 'api/plan') return plan();
    if (path === 'api/insights') return { insights: INSIGHTS };
    if (path === 'api/progress') return { records };
    if (path.startsWith('api/take')) return { ok: true, take: FEED.run };
    return {};
  }

  async function post(path, b) {
    if (path === 'tempo') { st.tempo = b.bpm || st.tempo + (b.step > 0 ? 1 : -1); if (train) train.tempo = st.tempo; emit(st); train && emit(train); }
    else if (path === 'metro') { st.metro = b.on ? 1 : 0; emit(st); }
    else if (path === 'boost') { st.boost = { off: 0, on: 1, full: 2 }[b.value]; emit(st); }
    else if (path === 'window') { st.window = b.value.toUpperCase(); emit(st); }
    else if (path === 'notes') { st.notes = b.value === 'as_written' ? 'AS WRITTEN' : b.value; emit(st); }
    else if (path === 'help') { st[b.name] = b.on ? 1 : 0; emit(st); }
    else if (path === 'kit') { st.kit = Math.min(11, Math.max(1, b.number || st.kit + b.step)); st.kit_name = KITS[st.kit - 1]; emit(st); }
    else if (path === 'coach') { Object.assign(settings, b); emit(settings); }
    else if (path === 'train/start') { if (b.bpm) st.tempo = b.bpm; startRun(b.lesson, b.kind || 'guided', b.notes || 'as_written'); }
    else if (path === 'train/stop') { train = null; emit({ type: 'train', mode: 'off' }); emit({ type: 'run', active: false }); }
    return { ok: true };
  }

  window.Demo = { source, get, post };
})();
