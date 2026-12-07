// u161-ux S2 fix round 1 (review 28 A1, m2, m3): a fake window.pywebview.api for the real shell.html in headless
// Edge (tests/test_gui_u161_s2_fix1.py). From the adversary's harness (review-28/test_u161-ux_adversary_r1.py).
// ?scen=self_end|double|icon|build &delay=<ms>. The result goes into <pre id="adv-out"> as JSON {calls, seen}.
(function(){
  const q = new URLSearchParams(location.search);
  const scen = q.get('scen'), delay = +(q.get('delay') || 0);
  const calls = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const PIC = {state: 'picture', kind: 'picture', text: 'Showing your screen'};
  const api = {
    home: {status: () => ok(PIC), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), get_settings: () => ok({}), about: () => ok({version: '1.6.1'}),
           start: () => { calls.push('start'); return ok({kind: 'picture'}); },
           stop: () => {
             calls.push('stop');
             // a quick stop (a session still waiting for the goggles, or a bridge session): the real Session emits
             // stopping, then session_end + ended, then clean_stop returns
             window.ggl.emit('status', {state: 'stopping', kind: 'picture', text: 'Stopping'});
             return new Promise(res => setTimeout(() => {
               window.ggl.emit('session_end', {kind: 'picture', reason: 'button', clean: true, text: 'Stopped.'});
               window.ggl.emit('status', {state: 'ended', kind: null, text: 'Stopped.'});
               res({ok: true, clean: true, text: 'Stopped.'});
             }, 60));
           }},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: problem => { calls.push('build:' + problem); return ok({links: {}, prompt: ''}); }},
  };
  const deep = o => new Proxy(o, {get: (t, k) => (k in t) ? t[k] : (typeof k === 'string' && k !== 'then' ? () => ok() : undefined)});
  Object.keys(api).forEach(k => { api[k] = deep(api[k]); });
  window.pywebview = {api: deep(api)};
  const $ = id => document.getElementById(id);
  const bar = () => $('bar-run');
  const icon = () => 'icon:' + bar().dataset.run + ':' + ($('bar-run-icon').hasAttribute('hidden') ? 'hidden' : 'shown');
  const seen = [];
  setTimeout(() => {
    window.ggl.emit('status', PIC);
    setTimeout(() => {
      seen.push(bar().dataset.run + ':' + $('bar-run-text').textContent + ':' + bar().disabled);
      if (scen === 'self_end') {
        // the session ends by itself (lost link, Back on the goggles, deadman) while the person is pressing Stop
        window.ggl.emit('session_end', {kind: 'picture', reason: 'ended', clean: false, text: 'The USB link ended.'});
        window.ggl.emit('status', {state: 'error', kind: null, text: 'The USB link ended.'});
        setTimeout(() => { seen.push('click:' + bar().dataset.run); bar().click(); }, delay);
      } else if (scen === 'double') {
        bar().click();                                     // Stop
        setTimeout(() => { seen.push('click:' + bar().dataset.run); bar().click(); }, delay);   // its double-click
      } else if (scen === 'icon') {
        seen.push(icon());
        window.ggl.emit('status', {state: 'ended', kind: null, text: 'Stopped.'});
        setTimeout(() => seen.push(icon()), delay);
      } else if (scen === 'build') {
        window.ggl.emit('session_end', {kind: 'picture', reason: 'ended', clean: false, text: 'x'});
        window.ggl.emit('status', {state: 'error', kind: null, text: 'Could not start: see me@example.com'});
        setTimeout(() => $('bar-build').click(), delay);
      }
    }, 400);
    setTimeout(() => {
      const pre = document.createElement('pre'); pre.id = 'adv-out';
      pre.textContent = JSON.stringify({calls: calls, seen: seen}); document.body.appendChild(pre);
    }, 400 + delay + 2000);
  }, 1500);
})();
