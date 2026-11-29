/* Browser version of the Air Draw idea: draw lines with the mouse (instead of
   a finger in front of the webcam), then one turtle per line redraws it.
   Same steps as air_draw_node: EMA smoothing -> Ramer-Douglas-Peucker
   simplification -> P-controller that turns on the spot at sharp corners,
   then each turtle patrols its line. */
(function () {
  const PEN = ['#ffffff', '#ffd23f', '#ff7ab6', '#7cf2c0', '#ff9f43', '#9ad0ff', '#c77dff', '#b6ff6b'];
  function rdp(pts, eps) {
    if (pts.length < 3) return pts.slice();
    const [a, b] = [pts[0], pts[pts.length - 1]];
    let dmax = 0, idx = 0;
    const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1e-9;
    for (let i = 1; i < pts.length - 1; i++) {
      const d = Math.abs(dy * pts[i][0] - dx * pts[i][1] + b[0] * a[1] - b[1] * a[0]) / L;
      if (d > dmax) { dmax = d; idx = i; }
    }
    if (dmax <= eps) return [a, b];
    return rdp(pts.slice(0, idx + 1), eps).slice(0, -1).concat(rdp(pts.slice(idx), eps));
  }
  function smooth(pts, k) {
    const out = []; let s = null;
    for (const p of pts) { s = s ? [s[0] + k * (p[0] - s[0]), s[1] + k * (p[1] - s[1])] : p.slice(); out.push(s); }
    return out;
  }
  function init(canvas) {
    const g = canvas.getContext('2d');
    const W = 800, H = 560; canvas.width = W; canvas.height = H;
    const ink = document.createElement('canvas'); ink.width = W; ink.height = H;
    const ig = ink.getContext('2d');
    let strokes = [], cur = null, turtles = [], running = false;
    const status = document.getElementById(canvas.dataset.status);
    const say = t => { if (status) status.textContent = t; };
    const pos = e => { const r = canvas.getBoundingClientRect(); return [(e.clientX - r.left) * W / r.width, (e.clientY - r.top) * H / r.height]; };
    canvas.addEventListener('pointerdown', e => {
      if (running) return; canvas.setPointerCapture(e.pointerId); cur = [pos(e)];
      say(`drawing line ${strokes.length + 1}`);
    });
    canvas.addEventListener('pointermove', e => { if (cur) cur.push(pos(e)); });
    const end = () => {
      if (!cur) return;
      if (cur.length > 4 && strokes.length < 8) strokes.push(cur);
      cur = null; say(`${strokes.length} line${strokes.length === 1 ? '' : 's'} · press “Turtles draw”`);
    };
    canvas.addEventListener('pointerup', end); canvas.addEventListener('pointercancel', end);

    function start() {
      if (!strokes.length) { say('draw at least one line first'); return; }
      ig.clearRect(0, 0, W, H);
      turtles = strokes.map((s, i) => {
        const wp = rdp(smooth(s, 0.35), 6);
        // turtle1 starts in the centre; extra turtles are spawned in the centre too
        return { x: W / 2, y: H / 2, th: -Math.PI / 2, wp, i: 0, pen: false, color: PEN[i % PEN.length], phase: 'transit', dir: 1, closed: Math.hypot(wp[0][0] - wp[wp.length - 1][0], wp[0][1] - wp[wp.length - 1][1]) < 30 };
      });
      running = true;
      say(`${turtles.length} turtle${turtles.length > 1 ? 's' : ''} drawing in parallel · ${turtles.map(t => t.wp.length).join(' / ')} waypoints after RDP`);
    }
    function clear() { strokes = []; turtles = []; running = false; ig.clearRect(0, 0, W, H); say('cleared · draw a line'); }
    function step(t) {
      const target = t.phase === 'transit' ? t.wp[0] : t.wp[t.i];
      const dx = target[0] - t.x, dy = target[1] - t.y, d = Math.hypot(dx, dy);
      let err = Math.atan2(dy, dx) - t.th; err = Math.atan2(Math.sin(err), Math.cos(err));
      const corner = Math.abs(err) > 0.6;            // turn on the spot at sharp corners
      const v = corner ? 0 : Math.min(3.2, 0.08 * d + 0.6), w = Math.max(-0.25, Math.min(0.25, 0.35 * err));
      const ox = t.x, oy = t.y;
      t.th += w; t.x += v * Math.cos(t.th); t.y += v * Math.sin(t.th);
      if (t.pen) { ig.strokeStyle = t.color; ig.lineWidth = 3; ig.lineCap = 'round'; ig.beginPath(); ig.moveTo(ox, oy); ig.lineTo(t.x, t.y); ig.stroke(); }
      if (d < 4) {
        if (t.phase === 'transit') { t.phase = 'draw'; t.pen = true; t.i = 1; }
        else if (t.phase === 'draw') { if (++t.i >= t.wp.length) { t.phase = 'patrol'; t.pen = false; t.i = t.closed ? 0 : t.wp.length - 2; t.dir = -1; } }
        else {
          if (t.closed) t.i = (t.i + 1) % t.wp.length;
          else { t.i += t.dir; if (t.i <= 0 || t.i >= t.wp.length - 1) t.dir *= -1; t.i = Math.max(0, Math.min(t.wp.length - 1, t.i)); }
        }
      }
    }
    function turtle(t) {
      g.save(); g.translate(t.x, t.y); g.rotate(t.th);
      g.fillStyle = '#3d8b3d'; g.strokeStyle = '#1d4d1d'; g.lineWidth = 2;
      g.beginPath(); g.ellipse(0, 0, 13, 10, 0, 0, 7); g.fill(); g.stroke();
      g.fillStyle = '#6bbf59'; g.beginPath(); g.arc(15, 0, 5, 0, 7); g.fill();
      for (const [x, y] of [[7, 9], [7, -9], [-7, 9], [-7, -9]]) { g.beginPath(); g.arc(x, y, 3.2, 0, 7); g.fill(); }
      g.restore();
    }
    function frame() {
      g.fillStyle = '#4556ff'; g.fillRect(0, 0, W, H);
      g.drawImage(ink, 0, 0);
      if (!running) {
        g.lineWidth = 4; g.lineCap = 'round'; g.lineJoin = 'round';
        [...strokes, cur].filter(Boolean).forEach((s, i) => {
          g.strokeStyle = 'rgba(255,255,255,.85)'; g.beginPath(); s.forEach((p, j) => j ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.stroke();
          g.fillStyle = '#fff'; g.font = '600 16px monospace'; g.fillText(String(i + 1), s[0][0] - 18, s[0][1]);
        });
        if (!strokes.length && !cur) {
          g.fillStyle = 'rgba(255,255,255,.75)'; g.font = '500 20px "Inter", sans-serif'; g.textAlign = 'center';
          g.fillText('Draw one or more lines here (mouse or finger)', W / 2, H / 2); g.textAlign = 'left';
        }
      } else {
        turtles.forEach(t => { for (let k = 0; k < 2; k++) step(t); turtle(t); });
      }
      requestAnimationFrame(frame);
    }
    const bar = document.getElementById(canvas.dataset.controls);
    if (bar) {
      bar.querySelector('[data-act=go]').addEventListener('click', start);
      bar.querySelector('[data-act=clear]').addEventListener('click', clear);
      bar.querySelector('[data-act=undo]').addEventListener('click', () => { if (!running) { strokes.pop(); say(`${strokes.length} lines`); } });
    }
    frame();
  }
  document.addEventListener('DOMContentLoaded', () => document.querySelectorAll('canvas[data-airdraw]').forEach(init));
})();
