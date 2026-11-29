/* Railcam demos: (1) the patrol cycle of patrol.py, animated: drive with an
   acceleration ramp, release the motor, tilt sweep, pan sweep, centre, repeat.
   (2) the carriage kinematics from the report, equations (1)-(4). */
(function () {
  function patrol(canvas) {
    const g = canvas.getContext('2d'), W = 900, H = 300; canvas.width = W; canvas.height = H;
    const status = document.getElementById(canvas.dataset.status);
    const plants = Array.from({ length: 14 }, (_, i) => 60 + i * 60);
    let x = 80, phase = 'drive', t0 = performance.now(), v = 200, pan = 0, tilt = 0, dir = 1, steps = 0;
    const seq = []; // camera keyframes like look_around()
    function buildSeq() {
      seq.length = 0;
      for (let tl = 0; tl >= -80; tl -= 10) seq.push([0, tl, 300]);
      seq.push([-90, -80, 1500]);
      for (let p = -90; p <= 90; p += 10) seq.push([p, -80, 400]);
      seq.push([0, 0, 2000]);
    }
    let si = 0, sStart = 0;
    const SPEED = 0.25; // show the 10 s drive faster than real time
    function frame(now) {
      const dt = 16;
      if (phase === 'drive') {
        if (v < 1100) v = Math.min(1100, v + 4000 / v);
        steps += v * dt / 1000 * (1 / SPEED);
        x += dir * v / 1100 * 2.2;
        const el = (now - t0) / 1000 / SPEED;
        if (el >= 10 || x > W - 80 || x < 80) {
          if (x > W - 80 || x < 80) dir *= -1;
          phase = 'scan'; buildSeq(); si = 0; sStart = now; v = 200;
        }
        status.textContent = `drive(10 s) · ENA low · ${Math.round(v)} steps/s · ${Math.round(steps).toLocaleString()} steps`;
      } else {
        const [p, tl, ms] = seq[si];
        pan += (p - pan) * 0.25; tilt += (tl - tilt) * 0.25;
        status.textContent = `look_around() · ENA high (motor released) · pan ${Math.round(pan)}° · tilt ${Math.round(tilt)}°`;
        if (now - sStart > ms * SPEED * 1.6) { si++; sStart = now; if (si >= seq.length) { phase = 'drive'; t0 = now; steps = 0; } }
      }
      // draw (top view): plants on both sides of the rail
      g.fillStyle = '#071017'; g.fillRect(0, 0, W, H);
      plants.forEach(px => { [70, 230].forEach(py => { g.fillStyle = '#1f6b3a'; g.beginPath(); g.arc(px, py, 22, 0, 7); g.fill(); g.fillStyle = '#4fc46f'; g.beginPath(); g.arc(px - 6, py - 5, 9, 0, 7); g.arc(px + 7, py + 4, 8, 0, 7); g.fill(); }); });
      g.fillStyle = '#3a4a55'; g.fillRect(20, 140, W - 40, 20); g.fillStyle = '#56697a'; g.fillRect(20, 147, W - 40, 6);
      // camera field of view: pan rotates it, tilt changes its reach
      const reach = 70 + Math.abs(tilt) * 1.1;   // tilting down looks further across the row (top view)
      const a = (pan - 90) * Math.PI / 180;
      g.fillStyle = 'rgba(255,230,120,.3)';
      g.beginPath(); g.moveTo(x, 150); g.arc(x, 150, reach, a - 0.45, a + 0.45); g.closePath(); g.fill();
      g.fillStyle = '#141e26'; g.strokeStyle = '#3fc8ff'; g.lineWidth = 3;
      g.beginPath(); g.roundRect(x - 45, 122, 90, 56, 8); g.fill(); g.stroke();
      g.fillStyle = '#7cf2c0'; g.beginPath(); g.arc(x, 150, 9, 0, 7); g.fill();
      g.strokeStyle = '#7cf2c0'; g.beginPath(); g.moveTo(x, 150); g.lineTo(x + 18 * Math.cos(a), 150 + 18 * Math.sin(a)); g.stroke();
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  function calc(form) {
    const out = document.getElementById(form.dataset.out);
    function run() {
      const f = k => parseFloat(form.elements[k].value);
      const N = 200, mu = f('mu'), m = f('m'), z = 44, fr = f('f'), L = f('L'), th = f('fov');
      const pulses = Math.round(fr * 10 - fr * 0.1);   // 10 s drive, minus about 0.2 s of ramp
      const d = m * z, dx = Math.PI * d / (N * mu), v = fr * dx, s = 2 * L * Math.tan(th * Math.PI / 360);
      out.innerHTML = `pitch diameter d = m·z = <b>${d.toFixed(1)} mm</b><br>
        distance per pulse Δx = πd / (Nμ) = <b>${(dx * 1000).toFixed(1)} µm</b><br>
        carriage speed v = f·Δx = <b>${(v / 10).toFixed(1)} cm/s</b><br>
        one 10 s drive ≈ ${pulses.toLocaleString()} pulses → <b>${(pulses * dx / 10).toFixed(1)} cm</b><br>
        max spacing between stops s ≤ 2L·tan(θ/2) = <b>${(s / 10).toFixed(1)} cm</b>`;
    }
    form.addEventListener('input', run); run();
  }
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('canvas[data-patrol]').forEach(patrol);
    document.querySelectorAll('form[data-calc]').forEach(calc);
  });
})();
