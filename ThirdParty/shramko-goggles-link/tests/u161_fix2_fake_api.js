// Review 28, u161-ux S2 round 2 adversary: a fake window.pywebview.api for the real shell.html in headless Edge
// (test_u161-ux_adversary_r2.py). Loaded before the shell's own script. ?scen=pic_press|flap|clock &delay=<ms>.
// The result goes into <pre id="adv-out"> as JSON {calls, seen}. The fake session never ends by itself here: every
// scenario is "a session runs and the person presses the bar's Stop".
(function(){
  const q = new URLSearchParams(location.search);
  const scen = q.get('scen'), delay = +(q.get('delay') || 0);
  // the wall clock the shell reads (Date.now); the clock scenario steps it back as a time sync can
  const realNow = Date.now.bind(Date);
  let off = 0;
  Date.now = () => realNow() + off;
  const calls = [], seen = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const WAIT = {state: 'waiting', kind: 'bridge', text: 'Waiting for the goggles'};
  const PIC = {state: 'picture', kind: 'bridge', text: 'Showing your screen'};
  const boot = scen === 'flap' ? PIC : WAIT;
  const api = {
    home: {status: () => ok(boot), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), get_settings: () => ok({}), about: () => ok({version: '1.6.1'}),
           start: () => { calls.push('start'); return ok({kind: 'picture'}); },
           stop: () => { calls.push('stop'); return ok({clean: true, text: 'Stopped.'}); }},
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
  const bar = () => $('bar-run');
  const look = tag => seen.push(tag + ':' + bar().dataset.run + ':' + $('bar-run-text').textContent + ':' + bar().disabled);
  const press = tag => { look(tag); bar().click(); };
  const T0 = 2500;            // the boot's own guard is long over
  let end = T0 + 3000;
  setTimeout(() => look('before'), T0 - 100);
  if (scen === 'pic_press') {
    // the picture is confirmed (waiting -> picture: the button stays Stop); the person presses Stop `delay` ms later
    setTimeout(() => window.ggl.emit('status', PIC), T0);
    setTimeout(() => press('press'), T0 + delay);
    end = T0 + delay + 500;
  } else if (scen === 'flap') {
    // a flaky cable on the bridge: "The USB link ended" / "The goggles are back on USB" ... "Picture confirmed",
    // one change a second; the person keeps pressing Stop every 250 ms
    for (let i = 0; i < 6; i++) setTimeout(() => window.ggl.emit('status', i % 2 ? PIC : WAIT), T0 + 1000 * i);
    for (let t = T0 + 100; t <= T0 + 5500; t += 250) setTimeout(() => press('p'), t);
    end = T0 + 6000;
  } else if (scen === 'clock') {
    // the picture is confirmed, then the wall clock steps back 60 s (time sync); the press comes 2.5 s later
    setTimeout(() => window.ggl.emit('status', PIC), T0);
    setTimeout(() => { off = -60000; }, T0 + 100);
    setTimeout(() => press('press'), T0 + 2500);
    end = T0 + 3000;
  }
  setTimeout(() => {
    const pre = document.createElement('pre'); pre.id = 'adv-out';
    pre.textContent = JSON.stringify({calls: calls, seen: seen}); document.body.appendChild(pre);
  }, end);
})();
