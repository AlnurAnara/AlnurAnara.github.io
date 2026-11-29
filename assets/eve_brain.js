/* "Ask EVE" demo: the same routing as eve_assistant.py, in the browser.
   robot command (robot.py) -> ecology news (news.py) -> own knowledge (knowledge.py)
   -> otherwise the question would go to the cloud LLM. Uses EVE's real
   knowledge.txt + learned.txt and the same matching rules and 0.70 threshold. */
(function () {
  const MIN_SCORE = 0.70;
  const STOP = new Set(`a an the is are am was were be been did could would should will shall may might
i me my yours we our us it its this that these those there here of in on at to for
from by with about as and or but so if then than please tell know hey ok okay eve`.split(/\s+/));
  const ALIAS = { your: 'you', yourself: 'you', u: 'you', ur: 'you', favourite: 'favorite', colour: 'color', built: 'made', build: 'made', make: 'made', created: 'made', create: 'made', whats: 'what', whos: 'who', wheres: 'where', hows: 'how', explain: 'what', describe: 'what', define: 'what', meaning: 'what' };
  const COMMANDS = [
    ['home', [/\bgo home\b/, /\breset\b/]], ['wave', [/\bwave\b/, /\bsay hi\b/]],
    ['raise_arms', [/\braise (your )?arms\b/, /\barms up\b/]],
    ['look_left', [/\b(look|turn) left\b/]], ['look_right', [/\b(look|turn) right\b/]]];
  const STOPS = [/\bstop\b/, /\bfreeze\b/];
  const TOPIC = /(ecolog\w*|environment\w*|climate|nature|wildlife|planet|earth|green|conservation)/;
  const ASK = /(news|headlines?|what'?s new|latest|happening|updates?)/;

  const normalize = t => (t.toLowerCase().replace(/'/g, '').match(/[a-z0-9]+/g) || []).join(' ');
  function keywords(t) {
    const all = normalize(t).split(' ').filter(Boolean), out = new Set();
    for (let w of all) {
      if (STOP.has(w)) continue;
      w = ALIAS[w] || w;
      if (w.length > 3 && w.endsWith('s') && !w.endsWith('ss')) w = w.slice(0, -1);
      out.add(w);
    }
    return out.size ? out : new Set(all);
  }
  // Ratcliff/Obershelp ratio, like Python's difflib.SequenceMatcher
  function matches(a, b) {
    let best = 0, ai = 0, bi = 0;
    for (let i = 0; i < a.length; i++) for (let j = 0; j < b.length; j++) {
      let k = 0; while (i + k < a.length && j + k < b.length && a[i + k] === b[j + k]) k++;
      if (k > best) { best = k; ai = i; bi = j; }
    }
    if (!best) return 0;
    return best + matches(a.slice(0, ai), b.slice(0, bi)) + matches(a.slice(ai + best), b.slice(bi + best));
  }
  const same = (a, b) => a === b || (Math.min(a.length, b.length) >= 5 && 2 * matches(a, b) / (a.length + b.length) >= 0.85);
  function similarity(q, k) {
    const Q = [...keywords(q)], K = [...keywords(k)];
    const shared = Q.filter(x => K.some(y => same(x, y))).length, total = Q.length + K.length - shared;
    return total ? shared / total : 0;
  }
  function load(text) {
    const entries = []; let qs = [];
    text.split(/\r?\n/).forEach(l => {
      l = l.trim(); if (!l || l.startsWith('#')) return;
      const i = l.indexOf(':'); if (i < 0) return;
      const tag = l.slice(0, i).trim().toUpperCase(), v = l.slice(i + 1).trim();
      if (tag === 'Q' && v) qs.push(v); else if (tag === 'A' && v && qs.length) { entries.push([qs, v]); qs = []; }
    });
    return entries;
  }
  function route(text, kb) {
    const t = text.toLowerCase().trim(), short = t.split(/\s+/).length <= 6;
    if (STOPS.some(p => p.test(t)) && short) return { path: 'robot', title: 'Robot command → servos', reply: 'Stopping.', detail: 'robot.py: "stop" freezes all servos at once.' };
    if (short) { const c = COMMANDS.find(([, ps]) => ps.some(p => p.test(t))); if (c) return { path: 'robot', title: 'Robot command → servos', reply: 'Okay!', detail: `robot.py runs motion "${c[0]}" from config.MOTIONS after the safety checks (1 s cooldown, max 8 motions per minute). The LLM never reaches the servos.` }; }
    if (TOPIC.test(t) && ASK.test(t)) return { path: 'news', title: 'Ecology news → RSS', reply: 'Here is the latest from The Guardian and BBC…', detail: 'news.py reads 2 headlines word for word from trusted RSS feeds, with the source name. They never go through the LLM, so EVE can\'t make up news.' };
    let best = [0, null, null];
    kb.forEach(([qs, a]) => qs.forEach(q => { const s = similarity(text, q); if (s > best[0]) best = [s, q, a]; }));
    if (best[0] >= MIN_SCORE) return { path: 'kb', title: `Own memory · score ${best[0].toFixed(2)}`, reply: best[2], detail: `knowledge.py matched “${best[1]}” (score ≥ ${MIN_SCORE.toFixed(2)}). No internet needed.` };
    return { path: 'llm', title: `Not in memory · best score ${best[0].toFixed(2)}`, reply: '(EVE would now ask the cloud LLM and save the answer to learned.txt)', detail: best[1] ? `Closest known question: “${best[1]}”. Below ${MIN_SCORE.toFixed(2)}, so llm.py sends it to the cloud model with a short-answer system prompt, and the answer is saved so next time EVE knows it herself.` : 'Nothing similar in memory, so llm.py sends it to the cloud model.' };
  }
  document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('askForm'); if (!form) return;
    const input = form.querySelector('input'), out = document.getElementById('askOut');
    let kb = [];
    Promise.all(['knowledge.txt', 'learned.txt'].map(f => fetch(form.dataset.base + f).then(r => r.text()).catch(() => '')))
      .then(([a, b]) => { kb = load(a).concat(load(b)); const n = document.getElementById('kbCount'); if (n) n.textContent = kb.length; });
    const steps = { robot: 0, news: 1, kb: 2, llm: 3 };
    function ask(q) {
      if (!q.trim()) return;
      const r = route(q, kb);
      out.querySelectorAll('[data-step]').forEach(s => s.classList.toggle('on', +s.dataset.step === steps[r.path]));
      out.querySelector('.r-title').textContent = r.title;
      out.querySelector('.r-reply').textContent = '“' + r.reply + '”';
      out.querySelector('.r-detail').textContent = r.detail;
      out.hidden = false;
    }
    form.addEventListener('submit', e => { e.preventDefault(); ask(input.value); });
    document.querySelectorAll('[data-ask]').forEach(b => b.addEventListener('click', () => { input.value = b.dataset.ask; ask(b.dataset.ask); }));
  });
})();
