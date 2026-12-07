// u161-i18n: a fake window.pywebview.api for the real shell.html in headless Edge (tests/test_gui_i18n.py).
// The window starts in the test language 'xx' (a partial table); after 2.5 s the harness picks English in the picker.
// The result goes into <pre id="i18n-out"> as JSON {a: snapshot in xx, b: snapshot after the switch, saved: [...]}.
(function(){
  const saved = [];
  const ok = o => Promise.resolve(Object.assign({ok: true}, o || {}));
  const api = {
    home: {status: () => ok({state: 'idle', devices: [{}]}), stats: () => ok({stats: {}}), environment: () => ok({text: ''}),
           monitors: () => ok({monitors: []}), about: () => ok({version: '1.6.1'}),
           get_settings: () => ok({settings: {language: 'xx'}, language: 'xx',
                                   languages: [{code: 'en', name: 'English'}, {code: 'xx', name: 'Xxlang'}].slice(0, window.ONE_LANG ? 1 : 2)}),
           set_settings: v => { saved.push(v); return ok({}); },
           start: () => ok({}), stop: () => ok({})},
    goggles: {devices: () => ok({devices: [], selected: null}), select: () => ok(), pose: () => Promise.resolve({ok: false})},
    update: {state: () => ok({newer: false})},
    report: {build: () => ok({ticked: [], groups: {}, preview: '', sha256: 'x', summary: []})},
    sim: {links: () => ok({links: {}}), state: () => ok({})},
    community: {feed: () => ok({source: 'snapshot', generated: '', author: {name: 'x', login: 'x', url: '', about: ''},
                                board: [], everyone: [], links: {}, join: []}),
                build_with_us: () => ok({prompt: '', links: {}}), open: () => ok()},
  };
  // window.LATE_MS (set by a test): the API arrives that late, as on a slow PC (R1-5)
  if (window.LATE_MS) setTimeout(() => { window.pywebview = {api: api}; window.dispatchEvent(new Event('pywebviewready')); }, window.LATE_MS);
  else window.pywebview = {api: api};
  const text = sel => { const e = document.querySelector(sel); return e ? e.textContent.trim() : null; };
  async function snap(){
    const en = await (await fetch('i18n/en.json')).json();
    const body = document.body.innerText;
    return {home: text('#side [data-nav="home"] span'), goggles: text('#side [data-nav="goggles"] span'),
            faq: text('#scr-faq [data-i18n="faq.which_goggles_work"]'), pill: text('#pill-text'),
            close: document.getElementById('build-close').getAttribute('title'), lang: document.documentElement.lang,
            options: Array.from(document.querySelectorAll('#lang-pick option')).map(o => o.value + ':' + o.textContent),
            pick: document.getElementById('lang-pick').value, pickHidden: document.getElementById('lang-pick').hidden,
            tLost: ggl.t('shell.could_not_start_error', {error: 'E1'}), tFits: ggl.t('shell.could_not_stop_error', {error: 'E2'}),
            keysShown: Object.keys(en).filter(k => body.indexOf(k) >= 0)};
  }
  window.addEventListener('load', () => setTimeout(async () => {
    const out = {a: await snap()};
    const pick = document.getElementById('lang-pick');
    pick.value = 'en'; pick.dispatchEvent(new Event('change'));
    setTimeout(async () => {
      out.b = await snap(); out.saved = saved;
      const pre = document.createElement('pre'); pre.id = 'i18n-out'; pre.textContent = JSON.stringify(out);
      document.body.appendChild(pre);
    }, 800);
  }, 2500));
})();
