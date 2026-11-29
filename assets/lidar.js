/* Interactive 3D viewer for one frame of the LiDAR detector.
   The data file was produced by running the project's own detection_core.py
   on its simulated 720 x 32 beam LiDAR scene (same scene as the Gazebo world). */
(function () {
  const COLORS = ['#ff5d5d', '#3fa9ff', '#57d977', '#ffd23f', '#c77dff', '#ff9f43'];
  function init(canvas) {
    const g = canvas.getContext('2d');
    const state = { yaw: -2.3, pitch: 0.55, dist: 11, stage: 3, auto: true, data: null };
    const bar = document.getElementById(canvas.dataset.controls);
    const info = document.getElementById(canvas.dataset.info);
    function resize() {
      const r = canvas.getBoundingClientRect(), dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = r.width * dpr; canvas.height = r.width * 0.56 * dpr;
      canvas.style.height = r.width * 0.56 + 'px';
    }
    resize(); window.addEventListener('resize', resize);

    function project(p, cy, sy, cp, sp, W, H) {
      // world: x forward, y left, z up. Camera orbits the scene centre.
      const x = p[0] - 1, y = p[1], z = p[2] + 0.6;
      const xr = x * cy - y * sy, yr = x * sy + y * cy;            // yaw
      const zc = z * cp - xr * sp, dc = xr * cp + z * sp;            // pitch
      const depth = state.dist - dc;
      if (depth < .3) return null;
      const f = W * 0.9 / depth;
      return [W / 2 + yr * f * -1, H / 2 - zc * f, depth];
    }
    function draw() {
      const W = canvas.width, H = canvas.height, d = state.data;
      g.fillStyle = '#050a0e'; g.fillRect(0, 0, W, H);
      if (!d) { g.fillStyle = '#7f97a6'; g.font = `${14 * W / 800}px monospace`; g.fillText('loading point cloud…', 20, 30); return; }
      const cy = Math.cos(state.yaw), sy = Math.sin(state.yaw), cp = Math.cos(state.pitch), sp = Math.sin(state.pitch);
      const s = Math.max(1.2, W / 600);
      const pts = (arr, col) => {
        g.fillStyle = col;
        for (const p of arr) { const q = project(p, cy, sy, cp, sp, W, H); if (q) g.fillRect(q[0], q[1], s, s); }
      };
      // grid
      g.strokeStyle = 'rgba(63,200,255,.08)'; g.lineWidth = 1;
      for (let i = -6; i <= 6; i++) {
        line([i, -6, -1], [i, 6, -1]); line([-6, i, -1], [6, i, -1]);
      }
      function line(a, b) {
        const p = project(a, cy, sy, cp, sp, W, H), q = project(b, cy, sy, cp, sp, W, H);
        if (p && q) { g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke(); }
      }
      const st = state.stage;
      if (st === 0) { pts(d.ground, '#9fb3bf'); d.clusters.forEach(c => pts(c, '#9fb3bf')); }
      else {
        if (st === 1 || st >= 2) pts(d.ground, st === 1 ? 'rgba(140,160,170,.9)' : 'rgba(120,135,145,.45)');
        d.clusters.forEach((c, i) => pts(c, st === 1 ? '#ff5d5d' : COLORS[i % COLORS.length]));
      }
      // sensor
      const o = project([0, 0, 0], cy, sy, cp, sp, W, H);
      if (o) { g.fillStyle = '#3fc8ff'; g.beginPath(); g.arc(o[0], o[1], 4 * s, 0, 7); g.fill(); line([0, 0, 0], [0, 0, -1]); }
      if (st >= 3) d.boxes.forEach((b, i) => {
        const [x, y, z] = b.c, [a, w, h] = b.s.map(v => v / 2);
        const C = [];
        for (const dx of [-a, a]) for (const dy of [-w, w]) for (const dz of [-h, h]) C.push([x + dx, y + dy, z + dz]);
        g.strokeStyle = COLORS[i % COLORS.length]; g.lineWidth = 2 * s / 1.2;
        [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]].forEach(([p, q]) => line(C[p], C[q]));
        const t = project([x, y, z + h + .25], cy, sy, cp, sp, W, H);
        if (t) {
          g.font = `600 ${12 * s}px "JetBrains Mono", monospace`; g.textAlign = 'center';
          g.fillStyle = 'rgba(0,0,0,.6)'; const label = `#${i} ${b.label}`, tw = g.measureText(label).width;
          g.fillRect(t[0] - tw / 2 - 4, t[1] - 13 * s, tw + 8, 17 * s);
          g.fillStyle = '#fff'; g.fillText(label, t[0], t[1]);
        }
      });
    }
    function tick() { if (state.auto && !drag) state.yaw += 0.003; draw(); requestAnimationFrame(tick); }
    let drag = null;
    canvas.addEventListener('pointerdown', e => { drag = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); });
    canvas.addEventListener('pointermove', e => {
      if (!drag) return;
      state.yaw -= (e.clientX - drag[0]) * 0.008; state.pitch = Math.max(0.05, Math.min(1.45, state.pitch + (e.clientY - drag[1]) * 0.006));
      drag = [e.clientX, e.clientY];
    });
    canvas.addEventListener('pointerup', () => { drag = null; });
    canvas.addEventListener('wheel', e => { e.preventDefault(); state.dist = Math.max(5, Math.min(20, state.dist + e.deltaY * 0.01)); }, { passive: false });
    const TEXT = [
      'Raw cloud: every LiDAR return, one colour. The floor connects everything.',
      'RANSAC ground removal: floor plane found (grey), everything else is a candidate object (red).',
      'Euclidean clustering: points closer than 15 cm join the same object. One colour per object.',
      'Bounding boxes + labels: min/max of each cluster, named by a simple size rule.'
    ];
    if (bar) bar.querySelectorAll('[data-stage]').forEach(b => b.addEventListener('click', () => {
      state.stage = +b.dataset.stage;
      bar.querySelectorAll('[data-stage]').forEach(x => x.classList.toggle('on', x === b));
      if (info) info.textContent = TEXT[state.stage];
    }));
    const ab = bar && bar.querySelector('[data-auto]');
    if (ab) ab.addEventListener('click', () => { state.auto = !state.auto; ab.classList.toggle('on', state.auto); });
    fetch(canvas.dataset.src).then(r => r.json()).then(d => {
      state.data = d;
      const s = document.getElementById(canvas.dataset.stats);
      if (s) s.textContent = `${d.stats.raw.toLocaleString()} beams → ${d.stats.filtered.toLocaleString()} after crop + voxel → ${d.stats.ground.toLocaleString()} ground → ${d.stats.objects} objects`;
    }).catch(() => {});
    tick();
  }
  document.addEventListener('DOMContentLoaded', () => document.querySelectorAll('canvas[data-lidar]').forEach(init));
})();
