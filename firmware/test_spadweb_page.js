// The page in a browser against spadweb.py with a fake unit (test_spadweb.py --serve): no MIDI port is opened.
//
//     node firmware/test_spadweb_page.js [--shots docs/img]
//
// Needs Playwright (require('playwright') and its Chromium). Checks, at an iPad's landscape size (1180 x 820): every
// view renders, a hit lands on the practice grid and lights its pad, the buttons send their commands, the jam view
// names a groove and offers an idea, the jam feed keeps what was found across a reload and clears only on a long press,
// Replay animates a phrase or a lesson run with its highlights and asks the unit to play it, "unit offline" and "box
// offline" are shown. With --shots it also writes web-*.png of each view at device scale 2.
'use strict';
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const ROOT = path.dirname(__dirname);
const PORT = 8700 + Math.floor(Math.random() * 200);
const shotsAt = process.argv.indexOf('--shots');
const SHOTS = shotsAt > 0 ? path.resolve(process.argv[shotsAt + 1]) : null;
let fails = 0;
function check(name, ok, got) { if (!ok) fails += 1; console.log((ok ? 'PASS ' : 'FAIL ') + name + (ok ? '' : '  (got ' + JSON.stringify(got) + ')')); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// a practice log over the last two weeks, for Today and Progress
function seedLog(file) {
  const day = (k) => { const d = new Date(); d.setDate(d.getDate() - k); return d.toISOString().slice(0, 10); };
  const names = { 1: 'SINGLES L . R .', 2: 'SINGLES L R L R', 5: 'PARAD LRLL RLRR', 12: 'BASIC ROCK' };
  const rows = [[13, 1, '1/4', 9, 20, 44], [12, 1, '1/4', 12, 30, 46], [10, 1, '1/4', 14, 36, 48], [9, 1, '1/4', 10, 26, 48],
    [7, 1, '1/8', 11, 28, 50], [6, 1, '1/8', 13, 34, 50], [4, 2, '1/4', 8, 22, 44], [3, 2, '1/4', 14, 40, 48],
    [2, 12, 'AS WRITTEN', 11, 31, 44], [1, 2, '1/4', 9, 24, 46], [1, 12, 'AS WRITTEN', 6, 20, 52]];
  fs.writeFileSync(file, rows.map(([k, n, notes, min, good, top], i) => JSON.stringify({ id: 'seed-' + i, day: day(k),
    start: Date.now() / 1000 - k * 86400, file: n, lesson: n, name: names[n], kind: 'guided', notes, window: 'GENTLE',
    seconds: min * 60, bars: Math.round(good / 0.8), good_bars: good, best_streak: 6, on_time: good * 7, expected: good * 8,
    bpm_start: 40, bpm_top: top, ...(i === 9 ? { take: { bars: Array.from({ length: 10 }, (_, b) => ({ ms: 6000, lb: 0, w: 226.7,
      hits: [0, 1, 2, 3].map((s) => [s * 1500 - 50 + (b > 7 ? 150 : s * 5), 'SN', 60]) })), beats: 4, steps_per_bar: 4, bpm: 40,
      kind: 'run', lesson: 2, notes: '1/4', rows: { SN: 'xxxx' }, title: names[2], window: 'GENTLE' } } : {}) })).join('\n') + '\n');
}

(async () => {
  const log = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'spadweb-page-')), 'log.jsonl');
  seedLog(log);
  const srv = spawn('python3', [path.join(__dirname, 'test_spadweb.py'), '--serve', String(PORT), '--log', log],
    { stdio: ['pipe', 'pipe', 'inherit'] });
  const say = (line) => srv.stdin.write(line + '\n');
  await new Promise((ok) => srv.stdout.on('data', (d) => { if (String(d).includes('serving')) ok(); }));
  const URL = 'http://127.0.0.1:' + PORT + '/';
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1180, height: 820 }, deviceScaleFactor: 1 });
  await ctx.addInitScript(() => {               // speech, stubbed: what the page says is kept in window.__spoken
    window.__spoken = [];
    const synth = { speak(u) { if (u.text.trim()) window.__spoken.push(u.text); setTimeout(() => u.onend && u.onend(), 20); },
      cancel() {}, getVoices() { return [{ lang: 'en-GB', name: 'Test voice' }]; } };
    Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true });
  });
  const page = await ctx.newPage();
  const shot = SHOTS && await (await browser.newContext({ viewport: { width: 1180, height: 820 }, deviceScaleFactor: 2 })).newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.stack.slice(0, 300)));
  const posts = [];
  page.on('request', (r) => { if (r.method() === 'POST') posts.push([r.url().replace(URL, ''), r.postData()]); });
  const lastPost = (p) => { const x = posts.filter((q) => q[0] === p).pop(); return x && JSON.parse(x[1]); };
  const S = (expr) => page.evaluate(expr);
  async function snap(view, name, prep) {
    if (!shot) return;
    await shot.evaluate((v) => { location.hash = v; }, view);
    if (prep) await prep();
    await shot.waitForTimeout(400);
    await shot.screenshot({ path: path.join(SHOTS, 'web-' + name + '.png') });
  }
  async function view(v) { await page.click('nav button[data-v="' + v + '"]'); await page.waitForTimeout(250); }

  await page.goto(URL + '#today');
  if (shot) await shot.goto(URL + '#today');
  await page.waitForFunction(() => document.querySelector('#statustext').textContent.startsWith('Unit online'), null, { timeout: 8000 });
  check('status: unit online with the kit name', (await page.textContent('#statustext')) === 'Unit online · MULDJORD', await page.textContent('#statustext'));

  // Today: the plan from the log, with a suggestion that only suggests
  await page.waitForSelector('.pstep');
  const steps = await page.$$eval('.pstep .t', (e) => e.map((x) => x.textContent));
  check('Today: warm-up, rudiment, groove, jam', steps.length === 4 && steps[3].startsWith('Jam'), steps);
  const hint = await page.$$eval('.hint', (e) => e.map((x) => x.textContent));
  check('Today: a suggestion to move on, not a move', hint.some((x) => /went well twice/.test(x)), hint);
  check('Today: yesterday from the log', /minutes/.test(await page.textContent('#yday')), await page.textContent('#yday'));
  // the seeded runs of lesson 12 had their tempo moved by hand and have no recording: only the start, 40, is sure
  check('Today: Continue names the last lesson, its mode, notes and tempo',
    (await page.textContent('#contwhat')) === 'Basic rock · Guided · As written · 40 BPM', await page.textContent('#contwhat'));
  check('Today: nothing runs off the side', await S(() => { const v = document.querySelector('#v-today'), r = v.getBoundingClientRect().right + 1;
    return v.scrollWidth <= v.clientWidth + 1 && [...v.querySelectorAll('button, .card, .hint')].every((e) => !e.offsetParent || e.getBoundingClientRect().right <= r); }), null);
  // the last session, measured: the seeded log has one recording, 10 bars of lesson 2, a little early, loose at the end
  await page.waitForFunction(() => !document.querySelector('#insight').hidden, null, { timeout: 5000 }).catch(() => {});
  const nums = await page.$$eval('#insnums .num', (e) => e.map((x) => x.textContent));
  check('Today: four numbers from the last session', nums.length === 4 && /on the click/.test(nums[0]) && /early/.test(nums[1]), nums);
  check('Today: what keeps coming back, something good first', (await page.$$eval('#insfound div', (e) => e.map((x) => x.className)))[0] === 'good',
    await page.$$eval('#insfound div', (e) => e.map((x) => x.textContent)));
  check('Today: one suggestion, at a fixed tempo', /^▶ Singles L R L R · 1\/4 · \d+$/.test(await page.textContent('#nextgo')), await page.textContent('#nextgo'));
  await snap('today', 'today');

  // Lessons: 24, pick lesson 12, start it
  await view('lessons');
  check('Lessons: 24 lessons in the list', (await page.$$('.lesson')).length === 24, (await page.$$('.lesson')).length);
  await page.$$eval('.lesson', (els) => els.find((e) => e.querySelector('b').textContent === '12' || /Basic rock/.test(e.textContent)).click());
  await page.click('[data-pick="notes"] [data-val="as_written"]');
  check('Lessons: the preview shows lesson 12', (await page.textContent('#pkname')) === 'BASIC ROCK', await page.textContent('#pkname'));
  await snap('lessons', 'lessons', async () => {
    await shot.$$eval('.lesson', (els) => els.find((e) => /Basic rock/.test(e.textContent)).click());
    await shot.click('[data-pick="notes"] [data-val="as_written"]');
  });
  await page.click('#pkstart');
  await page.waitForTimeout(400);
  check('Start posts train/start for lesson 12', JSON.stringify(lastPost('api/train/start')) === JSON.stringify({ lesson: 12, kind: 'guided', notes: 'as_written' }), lastPost('api/train/start'));
  await page.waitForFunction(() => document.querySelector('#prname').textContent === 'Basic rock', null, { timeout: 5000 });
  check('Practice: the lesson is on screen', true);

  // hits: play along through the count-in and two bars
  say('tip four good bars, well done. Keep the shoulders loose');
  await page.waitForFunction(() => window.spadweb.clock, null, { timeout: 10000 }).catch(() => {});
  say('play 4 60');
  await page.waitForFunction(() => window.spadweb.hits.length > 6, null, { timeout: 25000 }).catch(() => {});
  const nhits = await S(() => window.spadweb.hits.length);
  check('Practice: hits land on the grid with a calm verdict', nhits > 6, nhits);
  const verdicts = await S(() => [...new Set(window.spadweb.hits.map((h) => h.cls))]);
  check('Practice: verdicts are on, near or loose only', verdicts.every((v) => ['on', 'near', 'loose'].includes(v)), verdicts);
  await page.waitForFunction(() => Number(document.querySelector('#prgood').textContent) >= 1, null, { timeout: 15000 }).catch(() => {});
  check('Practice: good bars counted', Number(await page.textContent('#prgood')) >= 1, await page.textContent('#prgood'));
  check('Practice: the coach tip in large text', /Four good bars/.test(await page.textContent('#prtip')), await page.textContent('#prtip'));
  await snap('practice', 'practice');
  await page.click('#slower');
  await page.waitForTimeout(300);
  check('Slower posts the tempo 4 down', lastPost('api/tempo') && lastPost('api/tempo').bpm === 36, lastPost('api/tempo'));
  await page.click('#prstop');
  await page.waitForTimeout(300);
  check('Stop posts train/stop', posts.some((p) => p[0] === 'api/train/stop'), posts.map((p) => p[0]));
  await page.waitForFunction(() => window.spadweb.lastTake, null, { timeout: 5000 }).catch(() => {});
  check('Practice: the run just played can be replayed', await S(() => !!window.spadweb.lastTake) &&
    !(await page.getAttribute('#prreplay', 'class')).includes('dim'), await S(() => window.spadweb.lastTake));
  await page.click('#prreplay');
  await page.waitForTimeout(300);
  check('Replay of the run: the lesson, its bars, a calm summary', (await page.textContent('#rptitle')) === 'Basic rock' &&
    /on time|A good start/.test(await page.textContent('#rpsummary')), [await page.textContent('#rptitle'), await page.textContent('#rpsummary')]);
  await page.click('#rpback');
  await page.waitForTimeout(200);
  check('Back from the replay to Practice', await S(() => window.spadweb.view) === 'practice', await S(() => window.spadweb.view));

  // Free play: a hit lights its pad
  await view('free');
  say('hit 7 110');
  await page.waitForSelector('.pad[data-loc="7"].lit', { timeout: 3000 }).catch(() => {});
  check('Free play: a snare hit lights pad 7', await page.$('.pad[data-loc="7"].lit') !== null, null);
  check('Free play: the kit shows its number only', (await page.textContent('#kitnum')) === '3', await page.textContent('#kitnum'));
  await page.click('#kitnext');
  await page.waitForTimeout(300);
  check('Kit ▶ posts kit step +1', lastPost('api/kit') && lastPost('api/kit').step === 1, lastPost('api/kit'));
  await page.click('[data-pick="boost"] [data-val="full"]');
  await page.waitForTimeout(200);
  check('Full level posts boost full', lastPost('api/boost') && lastPost('api/boost').value === 'full', lastPost('api/boost'));
  await snap('free', 'free', async () => { say('hit 7 110'); say('hit 15 70'); say('hit 12 120'); say('hit 2 60'); await shot.waitForTimeout(120); });

  // Metronome
  await view('metronome');
  await page.click('#mtoggle');
  await page.waitForTimeout(300);
  check('Metronome: the click toggles', posts.some((p) => p[0] === 'api/metro'), posts.map((p) => p[0]));
  await page.click('[data-help="dropout"]');
  await page.waitForTimeout(200);
  check('Metronome: drop-out posts help', lastPost('api/help') && lastPost('api/help').name === 'dropout', lastPost('api/help'));
  await page.click('#mtoggle');
  await page.waitForTimeout(300);
  await snap('metronome', 'metronome');

  // Jam: a rock groove with the metronome off; the page shows the tempo, the groove, an idea, Hear it
  const metro = await S(() => window.spadweb.state.metro);
  if (metro) { await page.click('#mtoggle'); await page.waitForTimeout(300); }
  await view('jam');
  say('jam 14 96 0.03');
  await page.waitForFunction(() => window.spadweb.jam && window.spadweb.jam.variation, null, { timeout: 45000 }).catch(() => {});
  const jam = await S(() => window.spadweb.jam && { bpm: window.spadweb.jam.bpm, name: window.spadweb.jam.groove && window.spadweb.jam.groove.name, v: !!window.spadweb.jam.variation });
  check('Jam: about 96 BPM, Rock beat, an idea offered', jam && Math.abs(jam.bpm - 96) <= 2 && jam.name === 'Rock beat' && jam.v, jam);
  check('Jam: the groove named on screen', /Rock beat/.test(await page.textContent('#jname')), await page.textContent('#jname'));
  await page.click('#hear');
  await page.waitForTimeout(300);
  check('Hear it posts the variation', lastPost('api/jam/hear') && !!lastPost('api/jam/hear').rows.KK, lastPost('api/jam/hear'));
  await snap('jam', 'jam');

  // the feed: every groove, idea and tip kept, newest on top, still there after a reload
  await page.click('#jamseg [data-jam="feed"]');
  await page.waitForSelector('#feedlist .fitem.k-phrase', { timeout: 5000 }).catch(() => {});
  const feedIds = await page.$$eval('#feedlist .fitem', (e) => e.map((x) => x.dataset.id));
  const kinds = await page.$$eval('#feedlist .fitem', (e) => e.map((x) => x.className.replace('fitem k-', '')));
  check('Feed: grooves, an idea and tips kept', kinds.includes('phrase') && kinds.includes('idea') && kinds.includes('tip'), kinds);
  check('Feed: newest on top', feedIds[0] === (await S(() => window.spadweb.feed[window.spadweb.feed.length - 1].id)), feedIds.slice(0, 2));
  await snap('jam', 'jam-feed', async () => { await shot.click('#jamseg [data-jam="feed"]'); });
  await page.reload();
  await page.waitForFunction(() => document.querySelector('#statustext').textContent.startsWith('Unit online'), null, { timeout: 8000 }).catch(() => {});
  await page.click('#jamseg [data-jam="feed"]');
  await page.waitForTimeout(400);
  const after = await page.$$eval('#feedlist .fitem', (e) => e.map((x) => x.dataset.id));
  check('Feed: the same items after a reload', feedIds.every((id) => after.includes(id)) && after.length >= feedIds.length, [feedIds.length, after.length]);
  check('Feed: the page keeps a copy too', (await S(() => JSON.parse(localStorage.getItem('spadweb.feed')).length)) >= feedIds.length, null);

  // Replay a phrase: the playhead moves at the recorded tempo, hits appear where they landed, the highlights and words
  await page.click('#feedlist .fitem.k-phrase .btn');
  await page.waitForTimeout(150);
  check('Replay: opens from the feed', await S(() => window.spadweb.view) === 'replay', await S(() => window.spadweb.view));
  const anim = async () => page.evaluate(() => {
    const r = window.spadweb.replay, w = r.take.marks.windows[r.win];
    const tv = takeView(r.take, w.first, w.count, false);
    const at = performance.now() - r.t0;
    return { at, dur: tv.dur, shown: tv.marks.filter((m) => m.at <= at).length, all: tv.marks.length,
      rings: tv.marks.filter((m) => m.ring).length, missed: w.missed, extras: tv.marks.filter((m) => m.cls === 'extra').length,
      ex: w.extras, off: tv.marks.filter((m) => m.cls === 'early' || m.cls === 'late').length, woff: w.off };
  });
  await page.waitForTimeout(1500);
  const mid = await anim();
  check('Replay: part way through, only the hits so far are shown', mid.at > 0 && mid.at < mid.dur && mid.shown > 0 && mid.shown < mid.all, mid);
  check('Replay: about the recorded length (2 bars at 96 BPM, 5 s)', Math.abs(mid.dur - 5000) < 150, mid.dur);
  check('Replay: missed notes as rings, extras small, early and late coloured, as classified',
    mid.rings === mid.missed && mid.extras === mid.ex && mid.off === mid.woff, mid);
  check('Replay: the words under it', /on time|A good start/.test(await page.textContent('#rpsummary')), await page.textContent('#rpsummary'));
  await page.click('#rpunit');
  await page.waitForTimeout(300);
  check('Replay: "On the unit" posts the take as played', lastPost('api/replay') && lastPost('api/replay').which === 'played' &&
    lastPost('api/replay').count === 2, lastPost('api/replay'));
  await page.click('#rpright');
  await page.waitForTimeout(300);
  check('Replay: "Hear it right" posts it as written', lastPost('api/replay') && lastPost('api/replay').which === 'right', lastPost('api/replay'));
  if (shot) {
    await shot.evaluate(() => { const it = window.spadweb.feed.filter((x) => x.kind === 'phrase').pop(); openReplay(it.take, 'jam', it); });
    await shot.waitForTimeout(5800);
    await shot.screenshot({ path: path.join(SHOTS, 'web-replay.png') });
    await shot.evaluate(() => { location.hash = 'today'; });
  }
  const rsmall = await page.$$eval('#v-replay button', (bs) => bs.filter((b) => b.offsetParent).map((b) => {
    const r = b.getBoundingClientRect(); return [b.textContent.trim(), Math.round(Math.min(r.width, r.height))]; }).filter((x) => x[1] < 64));
  check('Replay: big buttons, nothing off the screen', rsmall.length === 0 && await page.evaluate(() =>
    document.querySelector('#v-replay').scrollHeight <= document.querySelector('#v-replay').clientHeight + 2), rsmall);
  await page.click('#rpback');
  await page.waitForTimeout(200);

  // Progress and Settings
  await view('progress');
  const rows = await page.$$eval('#pgtable tr', (e) => e.length);
  check('Progress: a row a lesson played', rows >= 3, rows);
  check('Progress: what moved since last week', (await page.$$('#pgmoved .moved')).length >= 1, await page.textContent('#pgmoved'));
  check('Progress: the recorded runs listed with Replay', (await page.$$('#pgruns .runitem')).length === 2, (await page.$$('#pgruns .runitem')).length);
  await page.click('#pgruns .runitem .btn');
  await page.waitForTimeout(400);
  check('Progress: Replay opens the run from the box', await S(() => window.spadweb.view === 'replay' && window.spadweb.replay.take.kind === 'run'), null);
  await page.click('#rpback');
  await page.waitForTimeout(200);
  await snap('progress', 'progress');
  await view('settings');
  await page.click('[data-pick="often"] [data-val="more"]');
  await page.waitForTimeout(200);
  check('Settings: How often posts coach often', lastPost('api/coach') && lastPost('api/coach').often === 'more', lastPost('api/coach'));
  await page.click('[data-pick="often"] [data-val="calm"]');

  // the voice: from the iPad by default (the box muted so nothing is heard twice), the box, both or off
  check('Voice: iPad by default, the box told to stay quiet', (await page.getAttribute('[data-pick="voice"] [data-val="ipad"]', 'class')).includes('sel') &&
    posts.filter((p) => p[0] === 'api/voice').every((p) => JSON.parse(p[1]).box === false) && posts.some((p) => p[0] === 'api/voice'),
    posts.filter((p) => p[0] === 'api/voice'));
  check('Voice: unlocked by a tap, no "Tap to enable voice" chip', await page.isHidden('#voicechip'), null);
  await S(() => { window.__spoken = []; });
  say('tip lovely and relaxed, keep going');
  await page.waitForFunction(() => window.__spoken.length > 0, null, { timeout: 4000 }).catch(() => {});
  await page.waitForTimeout(500);
  check('Voice iPad: a tip is spoken once by the page', (await S(() => window.__spoken.filter((x) => x === 'Lovely and relaxed, keep going.').length)) === 1,
    await S(() => window.__spoken));
  await page.click('[data-pick="voice"] [data-val="box"]');
  await page.waitForTimeout(300);
  check('Voice Box: the box unmuted', lastPost('api/voice') && lastPost('api/voice').box === true, lastPost('api/voice'));
  await S(() => { window.__spoken = []; });
  say('tip nice steady hands');
  await page.waitForTimeout(800);
  check('Voice Box: the page stays quiet', (await S(() => window.__spoken.length)) === 0, await S(() => window.__spoken));
  const nv = posts.length;
  await page.reload();
  await page.waitForFunction(() => document.querySelector('#statustext').textContent.startsWith('Unit online'), null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(300);
  check('Voice: the choice survives a reload and is sent again', (await S(() => JSON.parse(localStorage.getItem('spadweb.prefs')).voice)) === 'box' &&
    posts.slice(nv).some((p) => p[0] === 'api/voice' && JSON.parse(p[1]).box === true), posts.slice(nv));
  await view('settings');
  await S(() => { window.__spoken = []; });
  await page.click('[data-pick="voice"] [data-val="ipad"]');
  await page.click('#testvoice');
  await page.waitForTimeout(400);
  check('Test voice: spoken by the iPad', (await S(() => window.__spoken)).includes('This is the coach. Nice and easy, you are doing well.') && lastPost('api/voice').box === false, await S(() => window.__spoken));
  await snap('settings', 'settings');

  // big touch targets everywhere
  let small = [];
  for (const v of ['today', 'lessons', 'practice', 'jam', 'free', 'metronome', 'progress', 'settings']) {
    await view(v);
    small = small.concat(await page.$$eval('button', (bs) => bs.filter((b) => b.offsetParent).map((b) => {
      const r = b.getBoundingClientRect(); return [b.textContent.trim().slice(0, 20), Math.round(Math.min(r.width, r.height))];
    }).filter((x) => x[1] < 64)));
  }
  check('every visible button is 64 px or more', small.length === 0, small);
  const overflow = [];
  for (const v of ['today', 'practice', 'jam', 'free', 'metronome', 'settings']) {
    await view(v);
    if (await page.evaluate(() => document.body.scrollWidth > 1180 || document.querySelector('.view.on').scrollHeight > document.querySelector('.view.on').clientHeight + 2)) overflow.push(v);
  }
  check('nothing spills off the screen', overflow.length === 0, overflow);

  // the feed clears only on a long press
  await view('jam');
  await page.click('#jamseg [data-jam="feed"]');
  const nposts = posts.length;
  await page.click('#feedclear');
  await page.waitForTimeout(300);
  check('Feed: a single tap does not clear it', posts.length === nposts && (await page.$$('#feedlist .fitem')).length > 0, posts.slice(nposts));
  const oldIds = await S(() => JSON.parse(localStorage.getItem('spadweb.feed') || '[]').map((x) => x.id));
  const bb = await page.$('#feedclear').then((e) => e.boundingBox());
  await page.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2);
  await page.mouse.down();
  await page.waitForTimeout(1800);
  await page.mouse.up();
  await page.waitForTimeout(400);
  check('Feed: holding the button clears it (confirmed)', lastPost('api/feed/clear') && lastPost('api/feed/clear').confirm === true &&
    (await page.$$('#feedlist .fitem')).length === 0, lastPost('api/feed/clear'));
  await page.reload();
  await page.waitForTimeout(1500);
  await page.click('#jamseg [data-jam="feed"]');
  await page.waitForTimeout(300);
  const kept = await page.$$eval('#feedlist .fitem', (e) => e.map((x) => x.dataset.id));
  check('Feed: still clear after a reload (only what came after the clear)', kept.every((id) => !feedIds.includes(id) && !oldIds.includes(id)), kept);

  // the unit leaves USB, comes back; then the box goes away
  await view('practice');
  say('unplug');
  await page.waitForFunction(() => /Unit offline/.test(document.querySelector('#statustext').textContent), null, { timeout: 8000 }).catch(() => {});
  check('unplugged: "Unit offline" and a calm banner', /Unit offline/.test(await page.textContent('#statustext')) && await page.isVisible('#banner'), await page.textContent('#statustext'));
  await snap('practice', 'offline');
  say('plug');
  await page.waitForFunction(() => /Unit online/.test(document.querySelector('#statustext').textContent), null, { timeout: 8000 }).catch(() => {});
  check('plugged in again: online', /Unit online/.test(await page.textContent('#statustext')), await page.textContent('#statustext'));
  say('quit');
  await new Promise((ok) => srv.on('exit', ok));
  await page.waitForFunction(() => /Box offline/.test(document.querySelector('#statustext').textContent), null, { timeout: 8000 }).catch(() => {});
  check('server gone: "Box offline", reconnecting', /Box offline/.test(await page.textContent('#statustext')), await page.textContent('#statustext'));

  // the demo mode works without a box
  const demo = await (await browser.newContext({ viewport: { width: 1180, height: 820 } })).newPage();
  await demo.goto('file://' + path.join(ROOT, 'web', 'index.html') + '?demo#practice');
  await demo.waitForTimeout(1500);
  check('?demo: runs on made-up data with no box', /Unit online/.test(await demo.textContent('#statustext')) &&
    (await demo.textContent('#prname')) === 'Basic rock', await demo.textContent('#statustext'));
  await demo.evaluate(() => { location.hash = 'jam'; });
  await demo.click('#jamseg [data-jam="feed"]');
  await demo.waitForTimeout(300);
  check('?demo: a feed with a replay', (await demo.$$('#feedlist .fitem.k-phrase')).length >= 1, (await demo.$$('#feedlist .fitem')).length);
  check('no script errors', errors.length === 0, errors);
  await browser.close();
  console.log(fails ? fails + ' FAILED' : 'ALL PASS');
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
