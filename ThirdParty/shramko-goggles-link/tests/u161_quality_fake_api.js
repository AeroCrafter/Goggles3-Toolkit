// u161-quality B1/B2: a fake window.pywebview.api for the real shell.html in headless Edge (test_gui_u161_quality_page.py).
// Loaded before the shell's own script, after plan.js (window.__PLAN = home.quality_plan's answer, made by the test
// from the real gui/home.py). ?scen=restore|click|early|stream|bridge|bridgeclick|savefail|replug|hidden|noname|
// manual|manualfail|manualon|manualreset. The result goes into <pre id="adv-out"> as JSON.
(function(){
  const q = new URLSearchParams(location.search);
  const scen = q.get('scen');
  const calls = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const later = (ms, v) => new Promise(res => setTimeout(() => res(v), ms));
  const saved = {restore: 'quality', early: 'fps', bridge: 'quality', bridgeclick: 'latency', savefail: 'fps'}[scen] || '';
  let plan = Object.assign({}, window.__PLAN, scen.startsWith('bridge') || scen === 'noname' ? {path: 'bridge'} : {},
                           scen === 'noname' ? {named: false} : {});
  // B2: what the settings file holds by hand ('manualon', 'manualreset': a Goggles 3 bitrate and a keyframe period
  // written into the file by hand, outside the window's lists)
  const AUTO = {receiver: {fps: null, mbit: null, vbv_frames: null, keyframe_s: null, encoder: null, capture: null},
                bridge: {fps: null, mbit: null, encoder: null, capture: null}};
  const held = JSON.parse(JSON.stringify(AUTO));
  if (scen === 'manualon' || scen === 'manualreset') { held.receiver.mbit = 30; held.receiver.keyframe_s = 10; }
  const isOn = v => Object.keys(v).some(g => Object.keys(v[g]).some(k => v[g][k] !== null));
  const manualNow = () => ({values: JSON.parse(JSON.stringify(held)), on: isOn(held)});
  const api = {
    home: {status: () => ok({state: 'ready', kind: null, text: 'Ready.'}), stats: () => ok({stats: {}}),
           environment: () => ok({text: ''}), monitors: () => ok({monitors: []}), about: () => ok({version: '1.6.1'}),
           // the saved chip: at once, or 1.5 s late ('early': the person clicks before the answer)
           get_settings: () => { const r = ok({settings: {language: 'en', preset: saved, match_display: scen === 'matchon'}, language: 'en', languages: []});
                                 return scen === 'early' ? later(1500, null).then(() => r) : r; },
           // savefail: the settings file cannot be written (review 29 m2); manualfail: home.py refuses a value
           set_settings: v => { calls.push(['set_settings', v]);
                                if (scen === 'savefail') return Promise.resolve({ok: false, error: {code: 'not_saved',
                                  text: 'The quality choice could not be saved: the file is locked'}});
                                if (scen === 'matchfail' && v && 'match_display' in v) return Promise.resolve({ok: false,
                                  error: {code: 'not_saved', text: 'The choice could not be saved: the file is locked'}});
                                if (v && 'manual' in v) {
                                  if (scen === 'manualfail') return Promise.resolve({ok: false, error: {code: 'invalid',
                                    text: 'This value is not one the window offers: 70.'}});
                                  const m = v.manual || AUTO;
                                  Object.keys(AUTO).forEach(g => { if (m[g]) Object.assign(held[g], AUTO[g], m[g]); });
                                  return ok({manual: manualNow()});
                                }
                                return ok({settings: Object.assign({language: 'en'}, v)}); },
           quality_plan: p => { calls.push(['quality_plan', p]);
                                return ok(Object.assign({}, plan, {chosen: p},
                                  plan.manual ? {manual: Object.assign({}, plan.manual, manualNow())} : {})); },
           start: o => { calls.push(['start', o]); return ok({kind: 'picture'}); },
           stop: () => ok({clean: true, text: 'Stopped.'})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({links: {}, prompt: ''})},
  };
  const deep = o => new Proxy(o, {get: (t, k) => (k in t) ? t[k] : (typeof k === 'string' && k !== 'then' ? () => ok() : undefined)});
  Object.keys(api).forEach(k => { api[k] = deep(api[k]); });
  window.pywebview = {api: deep(api)};
  const $ = id => document.getElementById(id);
  const out = {};
  const chip = p => document.querySelector('#pic-presets [data-preset="' + p + '"]');
  const look = () => {
    const on = document.querySelector('#pic-presets .chip.on');
    out.chip = on ? on.dataset.preset : null;
    out.prefs = window.ggl.prefs.preset;
    out.rows = Array.from(document.querySelectorAll('#pic-plan-rows li')).map(li => li.textContent);
    out.on_row = (document.querySelector('#pic-plan-rows li.on') || {}).textContent || null;
    out.heading = (document.querySelector('#pic-plan h2') || {}).textContent || null;
    // an element a page version does not have reads as null (the harness itself never breaks: a negative control
    // on older pages fails on its assertions, not on a missing element)
    const shown = id => ($(id) && !$(id).hidden) ? $(id).textContent : null;
    out.diff = shown('pic-plan-diff');
    out.led = Array.from(document.querySelectorAll('#pic-plan-led li')).map(li => li.textContent);
    out.rule = shown('pic-plan-rule');
    out.screen = shown('pic-screen');
    out.now = shown('pic-now');
    out.sets = shown('home-sets') === null ? null : Array.from($('home-sets-list').children).map(e => e.textContent);
    out.sets_change = shown('home-sets-change');
    out.save_err = shown('pic-save-err');
    // u162-res: the 1920x1080 line and toggle
    out.match_line = shown('pic-match-line') === null || $('pic-match').hidden ? null : $('pic-match-line').textContent;
    out.match_on = $('pic-match-on') ? $('pic-match-on').checked : null;
    out.match_err = shown('pic-match-err');
    // B2 and r2-m2
    out.noname = shown('pic-plan-noname');
    out.plan_manual = shown('pic-plan-manual');
    out.home_manual = shown('home-manual');
    out.man_msg = shown('pic-man-msg');
    out.man_text = shown('pic-manual');
    out.man = {};
    document.querySelectorAll('#pic-manual select').forEach(s => {
      out.man[s.id] = {value: s.value, options: Array.from(s.options).map(o => o.textContent),
                       label: (document.querySelector('label[for="' + s.id + '"]') || {}).textContent || null};
    });
  };
  const pick = (id, v) => { const el = $(id); if (el) el.value = v; };
  const T0 = 2500;
  let end = T0 + 500;
  if (scen === 'click' || scen === 'bridgeclick' || scen === 'savefail') {
    setTimeout(() => chip('quality').click(), T0);
  } else if (scen === 'replug') {
    // an Integra is plugged in while the Quality screen is open: the watch's listing says 'bridge' (review 29 m3)
    setTimeout(() => window.ggl.go('picture'), T0 - 1000);
    setTimeout(() => {
      plan = Object.assign({}, plan, {path: 'bridge'});
      window.ggl.emit('status', {state: 'ready', kind: null, text: 'DJI Goggles Integra connected.',
                                 device: 'DJI Goggles Integra', path: 'bridge', risk: false});
    }, T0);
  } else if (scen === 'hidden') {
    // r2-m1: the Integra is plugged in while Home is shown (the Quality screen loaded at the start, hidden): no plan
    // read then; the next visit of the Quality screen reads it
    setTimeout(() => {
      plan = Object.assign({}, plan, {path: 'bridge'});
      calls.push(['mark', 'plugged']);
      window.ggl.emit('status', {state: 'ready', kind: null, text: 'DJI Goggles Integra connected.',
                                 device: 'DJI Goggles Integra', path: 'bridge', risk: false});
    }, T0);
    setTimeout(() => { calls.push(['mark', 'visit']); window.ggl.go('picture'); }, T0 + 1000);
    end = T0 + 2000;
  } else if (scen === 'manual' || scen === 'manualfail') {
    setTimeout(() => {
      window.ggl.go('picture');
      $('pic-manual').open = true;
      pick('pic-man-receiver-mbit', '22.5');
      pick('pic-man-receiver-keyframe_s', '2');
      pick('pic-man-bridge-fps', '100');
      pick('pic-man-bridge-mbit', '40');
      $('pic-man-save').click();
    }, T0);
    end = T0 + 1000;
  } else if (scen === 'manualreset') {
    setTimeout(() => { window.ggl.go('picture'); $('pic-manual').open = true; $('pic-man-reset').click(); }, T0);
    end = T0 + 1000;
  } else if (scen === 'early') {
    setTimeout(() => chip('latency').click(), 600);          // before get_settings answers (1.5 s)
    end = T0 + 1000;
  } else if (scen === 'matchclick' || scen === 'matchfail') {
    setTimeout(() => { window.ggl.go('picture'); $('pic-match-on').click(); }, T0);
    end = T0 + 1000;
  } else if (scen === 'matchon') {
    setTimeout(() => window.ggl.go('picture'), T0);
    end = T0 + 1000;
  } else if (scen === 'restore') {
    setTimeout(() => $('home-start').click(), T0);           // the restored chip reaches Start
  } else if (scen === 'stream') {
    setTimeout(() => {
      window.ggl.emit('status', {state: 'picture', kind: 'picture', text: 'The goggles are showing your screen.'});
      window.ggl.emit('settings', {path: 'receiver', preset: 'latency', fps: 50, mbit: 30, vbv_frames: 1,
                                   encoder: 'h264_nvenc', encoder_preset: 'p1 ull', capture: 'ddagrab', chain: 'gpu',
                                   change: {why: 'step_down', from: {fps: 100, mbit: 30}, to: {fps: 50, mbit: 30}}});
    }, T0);
  }
  setTimeout(() => {
    look();
    out.calls = calls;
    const pre = document.createElement('pre'); pre.id = 'adv-out';
    pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }, end);
})();
