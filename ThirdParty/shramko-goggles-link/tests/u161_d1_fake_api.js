// u161-d1: a fake window.pywebview.api for the real shell.html + report screen in headless Edge (test_gui_u161_d1.py).
// ?scen=sent|own|rewrite. Each scenario opens the report from screen A, acts, opens it from screen B (the bar's
// Report a problem = ggl.go(screen) then ggl.report()); the note shown and the note given to set_note are recorded.
(function(){
  const scen = new URLSearchParams(location.search).get('scen');
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const notes = [], seen = [];
  const REP = {ticked: [], groups: {}, preview: 'preview', sha256: 'x', summary: []};
  const api = {
    home: {status: () => ok({state: 'waiting', kind: 'bridge', text: 'Waiting'}), stats: () => ok({stats: {}}),
           environment: () => ok({text: ''}), monitors: () => ok({monitors: []}), get_settings: () => ok({}),
           about: () => ok({version: '1.6.1'})},
    goggles: {devices: () => ok({devices: [], selected: null}), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok(REP), toggle: () => ok(REP),
             set_note: n => { notes.push(n); return ok(REP); },
             send: () => ok({sent: true, text: 'Sent.'})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({links: {}, prompt: ''})},
  };
  const deep = o => new Proxy(o, {get: (t, k) => (k in t) ? t[k] : (typeof k === 'string' && k !== 'then' ? () => ok() : undefined)});
  Object.keys(api).forEach(k => { api[k] = deep(api[k]); });
  window.pywebview = {api: deep(api)};
  const $ = id => document.getElementById(id);
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const openFrom = async screen => { window.ggl.go(screen); window.ggl.report(); await wait(600); seen.push($('rp-text').value); };
  const type = v => { $('rp-text').value = v; $('rp-text').dispatchEvent(new Event('input')); };
  (async () => {
    await wait(2500);
    await openFrom('home');
    if (scen === 'sent') {
      $('rp-send').click(); await wait(800);
      seen.push('stage:' + ($('rp-donetext').closest('[data-stage]') || {hidden: true}).hidden);
    } else if (scen === 'own') {
      type($('rp-text').value + ' My own words.'); await wait(500);
    } else if (scen === 'rewrite') {
      type('Totally my text'); await wait(500);
    }
    await openFrom('settings');
    await wait(600);
    const pre = document.createElement('pre'); pre.id = 'adv-out';
    pre.textContent = JSON.stringify({seen: seen, notes: notes}); document.body.appendChild(pre);
  })();
})();
