/* Shared site script: theme, mobile menu, scroll reveal, project filters,
   and the EVE eye display (a JavaScript port of eve_display.ino). */
(function () {
  const root = document.documentElement;
  try {
    const saved = localStorage.getItem('theme');
    if (saved) root.dataset.theme = saved;
  } catch (e) {}
  document.addEventListener('DOMContentLoaded', () => {
    const tb = document.getElementById('themeBtn');
    const setIcon = () => { if (tb) tb.textContent = root.dataset.theme === 'light' ? '☾' : '☀'; };
    setIcon();
    if (tb) tb.addEventListener('click', () => {
      root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
      try { localStorage.setItem('theme', root.dataset.theme); } catch (e) {}
      setIcon();
    });
    const mb = document.getElementById('menuBtn');
    const links = document.querySelector('.nav-links');
    if (mb && links) {
      mb.addEventListener('click', () => links.classList.toggle('open'));
      links.querySelectorAll('a').forEach(a => a.addEventListener('click', () => links.classList.remove('open')));
    }

    const io = 'IntersectionObserver' in window ? new IntersectionObserver(es => {
      es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { threshold: .08 }) : null;
    document.querySelectorAll('.reveal').forEach(el => io ? io.observe(el) : el.classList.add('in'));

    // project filters
    const fb = document.querySelectorAll('[data-filter]');
    fb.forEach(b => b.addEventListener('click', () => {
      fb.forEach(x => x.classList.toggle('on', x === b));
      const f = b.dataset.filter;
      document.querySelectorAll('.card[data-tags]').forEach(c => {
        c.classList.toggle('hide', f !== 'all' && !c.dataset.tags.split(' ').includes(f));
      });
    }));

    document.querySelectorAll('canvas[data-eve]').forEach(c => new EveEyes(c));
    // lightbox for galleries
    const glinks = document.querySelectorAll('.gallery a');
    if (glinks.length) {
      const box = document.createElement('div'); box.className = 'lightbox';
      box.innerHTML = '<figure><img alt=""><figcaption></figcaption></figure>';
      document.body.appendChild(box);
      const close = () => box.classList.remove('open');
      box.addEventListener('click', close);
      document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
      glinks.forEach(a => a.addEventListener('click', e => {
        e.preventDefault();
        box.querySelector('img').src = a.href;
        box.querySelector('img').alt = a.querySelector('img').alt;
        box.querySelector('figcaption').textContent = a.dataset.cap || '';
        box.classList.add('open');
      }));
    }
    const y = document.getElementById('year');
    if (y) y.textContent = new Date().getFullYear();
  });

  /* ---------------- EVE eyes ----------------
     Same drawing as the ESP32-C6 firmware: 320x172 screen, tilted glowing
     ovals drawn row by row with a halo, a bright core and dark scan lines. */
  class EveEyes {
    constructor(canvas) {
      this.c = canvas; this.W = 320; this.H = 172;
      canvas.width = this.W; canvas.height = this.H;
      this.g = canvas.getContext('2d');
      this.mode = 'EYES'; this.style = 'CALM'; this.talking = false;
      this.blinking = false; this.doubleBlink = false; this.nextBlink = 0; this.blinkStart = 0;
      this.lookX = 0; this.lookY = 0; this.tx = 0; this.ty = 0; this.nextLook = 0;
      this.log = document.getElementById(canvas.dataset.log || '');
      const ctl = document.getElementById(canvas.dataset.controls || '');
      if (ctl) ctl.querySelectorAll('[data-cmd]').forEach(b => b.addEventListener('click', () => {
        this.command(b.dataset.cmd);
        ctl.querySelectorAll('[data-cmd^="' + b.dataset.cmd.split(':')[0] + '"]').forEach(x => x.classList.toggle('on', x === b));
      }));
      this.setEyes(false);
      this.last = 0;
      const loop = t => { if (t - this.last > 33) { this.last = t; this.frame(t); } requestAnimationFrame(loop); };
      requestAnimationFrame(loop);
    }
    rand(a, b) { return a + Math.floor(Math.random() * (b - a)); }
    scheduleBlink(now) {
      let gap = this.talking ? this.rand(1500, 3000) : this.rand(2500, 5500);
      if (this.doubleBlink) { gap = 120; this.doubleBlink = false; }
      else if (Math.random() < .25) this.doubleBlink = true;
      this.nextBlink = (now || performance.now()) + gap;
    }
    setEyes(talk) { this.mode = 'EYES'; this.talking = talk; this.blinking = false; this.scheduleBlink(); }
    command(s) {
      s = s.trim().toUpperCase();
      let ok = true;
      if (s === 'STATE:IDLE') this.setEyes(false);
      else if (s === 'STATE:TALK') this.setEyes(true);
      else if (s === 'STATE:DOTS') this.mode = 'LOADING';
      else if (s === 'STATE:QUESTION') this.mode = 'QUESTION';
      else if (s === 'STYLE:CALM' || s === 'STYLE:HAPPY') { this.style = s.slice(6); if (this.mode !== 'EYES') this.setEyes(this.talking); }
      else ok = false;
      if (this.log) this.log.textContent = 'pi → esp32: ' + s + '   esp32 → pi: ' + (ok ? 'OK ' : 'ERR ') + s;
    }
    mix(a, b, k) { k = Math.max(0, Math.min(1, k)); return `rgb(${a[0] + (b[0] - a[0]) * k | 0},${a[1] + (b[1] - a[1]) * k | 0},${a[2] + (b[2] - a[2]) * k | 0})`; }
    ovalRow(y, a, b, c, sn) {
      const ia = 1 / (a * a), ib = 1 / (b * b);
      const A = c * c * ia + sn * sn * ib, B = 2 * y * c * sn * (ia - ib), C = y * y * (sn * sn * ia + c * c * ib) - 1;
      const D = B * B - 4 * A * C;
      if (D < 0) return null;
      const r = Math.sqrt(D);
      return [(-B - r) / (2 * A), (-B + r) / (2 * A)];
    }
    hline(x1, x2, y, col) { this.g.fillStyle = col; this.g.fillRect(x1 | 0, y, (x2 - x1 | 0) + 1, 1); }
    rowMinus(y, x1, x2, cut, c1, c2, col) {
      if (!cut || c2 <= x1 || c1 >= x2) return this.hline(x1, x2, y, col);
      if (c1 > x1) this.hline(x1, c1, y, col);
      if (c2 < x2) this.hline(c2, x2, y, col);
    }
    eye(cx, cy, a, b, ang, happy) {
      const c = Math.cos(ang), sn = Math.sin(ang), CUT = b * .75;
      const top = cy - (Math.max(a, b) + 12 | 0), bot = cy + (Math.max(a, b) + 12 | 0);
      for (let y = Math.max(0, top); y <= Math.min(this.H - 1, bot); y++) {
        const ry = y - cy;
        let cut = false, c1 = 0, c2 = 0, r;
        if (happy) { r = this.ovalRow(ry - CUT, a * 1.15, b, c, sn); if (r) { cut = true; c1 = r[0] + cx; c2 = r[1] + cx; } }
        if ((r = this.ovalRow(ry, a + 9, b + 9, c, sn))) { const h1 = c1 + 9, h2 = c2 - 9; this.rowMinus(y, cx + r[0], cx + r[1], cut && h1 < h2, h1, h2, 'rgb(4,22,45)'); }
        if ((r = this.ovalRow(ry, a + 4, b + 4, c, sn))) { const h1 = c1 + 4, h2 = c2 - 4; this.rowMinus(y, cx + r[0], cx + r[1], cut && h1 < h2, h1, h2, 'rgb(10,55,110)'); }
        if ((r = this.ovalRow(ry, a, b, c, sn))) {
          if (y % 4 === 3 && b > 10) { this.rowMinus(y, cx + r[0], cx + r[1], cut, c1, c2, 'rgb(6,40,85)'); continue; }
          const k = 1 - Math.abs(ry) / (b + 1);
          this.rowMinus(y, cx + r[0], cx + r[1], cut, c1, c2, this.mix([15, 95, 220], [35, 150, 255], k));
          const i = this.ovalRow(ry, a * .7, b * .6, c, sn);
          if (i) this.rowMinus(y, cx + i[0], cx + i[1], cut, c1, c2, this.mix([40, 160, 255], [90, 200, 255], k));
        }
      }
    }
    updateLook(now) {
      if (now >= this.nextLook) {
        if (Math.random() < .4) { this.tx = 0; this.ty = 0; }
        else { const R = this.talking ? 8 : 18; this.tx = this.rand(-R, R + 1); this.ty = this.rand(-R / 2, R / 2 + 1); }
        this.nextLook = now + (this.talking ? this.rand(1200, 2500) : this.rand(1800, 4500));
      }
      this.lookX += (this.tx - this.lookX) * .12; this.lookY += (this.ty - this.lookY) * .12;
    }
    frame(now) {
      const g = this.g; g.fillStyle = '#000'; g.fillRect(0, 0, this.W, this.H);
      if (this.mode === 'EYES') {
        let open = 1;
        if (!this.blinking && now >= this.nextBlink) { this.blinking = true; this.blinkStart = now; }
        if (this.blinking) {
          const p = (now - this.blinkStart) / 180;
          if (p >= 1) { this.blinking = false; this.scheduleBlink(now); }
          else open = p < .5 ? 1 - 2 * p : 2 * p - 1;
        }
        open = open * open * (3 - 2 * open);
        this.updateLook(now);
        const cx = this.W / 2 + (this.lookX | 0);
        let cy = 84 + (this.lookY | 0);
        if (this.talking) cy += 3 * Math.sin(now / 110) | 0;
        const b = Math.max((32 + 1.5 * Math.sin(now * 2 * Math.PI / 3600)) * open, 3);
        const turn = this.lookX / 18, happy = this.style === 'HAPPY' && open > .5;
        this.eye(cx - 84, cy, 46 - 4 * turn, b * (1 - .06 * turn), .14, happy);
        this.eye(cx + 84, cy, 46 + 4 * turn, b * (1 + .06 * turn), -.14, happy);
      } else if (this.mode === 'LOADING') {
        const N = 10, head = Math.floor(now / 80) % N;
        for (let i = 0; i < N; i++) {
          const a = i * 2 * Math.PI / N - Math.PI / 2, age = (head - i + N) % N, k = 1 - age / N;
          g.fillStyle = this.mix([10, 50, 90], [40, 170, 255], k);
          g.beginPath(); g.arc(this.W / 2 + 48 * Math.cos(a), this.H / 2 + 48 * Math.sin(a), 4 + 6 * k, 0, 7); g.fill();
        }
      } else {
        const bob = 6 * Math.sin(now / 400);
        g.fillStyle = 'rgb(40,170,255)'; g.font = 'bold 112px monospace'; g.textAlign = 'center'; g.textBaseline = 'middle';
        g.fillText('?', this.W / 2, this.H / 2 + bob + 4);
      }
    }
  }
  window.EveEyes = EveEyes;
})();
