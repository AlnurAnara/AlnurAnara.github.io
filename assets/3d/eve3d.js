// Interactive 3D EVE, built from our Fusion 360 export (EVE-STL.stl) split into
// body, base, head and the two arms. The screen shows the real firmware eyes
// (EveEyes from main.js, ported from eve_display.ino). Drag to rotate, scroll to zoom.
import * as THREE from './three.module.min.js';
import { STLLoader } from './STLLoader.js';
import { toCreasedNormals } from './BufferGeometryUtils.js';
import { OrbitControls } from './OrbitControls.js';

const box = document.getElementById('eve3d');
if (box) {
  const io = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { io.disconnect(); start(); } }, { rootMargin: '300px' });
  io.observe(box);
}

function start() {
  const base = new URL('.', import.meta.url).href;
  const status = document.getElementById('eve3dStatus');
  const view = box.querySelector('.view');
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.domElement.style.cssText = 'background:transparent;width:100%;height:100%;display:block;border-radius:12px';
  view.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const cam = new THREE.PerspectiveCamera(30, 1, 1, 5000);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.1));
  const key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(-300, 450, 420); scene.add(key);
  const rim = new THREE.DirectionalLight(0xd5ebff, 1.0); rim.position.set(350, 250, -350); scene.add(rim);
  const white = new THREE.MeshPhysicalMaterial({ color: 0xf2f4f5, roughness: 0.35, clearcoat: 0.7, clearcoatRoughness: 0.2 });
  const grey = new THREE.MeshPhysicalMaterial({ color: 0xd9dee2, roughness: 0.45, clearcoat: 0.4 });

  // STL coordinates: mm, z up, front = -y
  const robot = new THREE.Group(); robot.rotation.x = -Math.PI / 2; robot.position.y = 60; scene.add(robot);
  const pivots = {};
  const load = (name, mat, pivot) => new Promise((res, rej) => new STLLoader().load(base + `eve_${name}.stl`, g => {
    const m = new THREE.Mesh(toCreasedNormals(g, 0.6), mat);
    if (pivot) {
      const p = new THREE.Group(); p.position.set(...pivot); m.position.set(-pivot[0], -pivot[1], -pivot[2]);
      p.add(m); robot.add(p); pivots[name] = p;
    } else robot.add(m);
    res();
  }, undefined, rej));

  // eye screen, drawn live by the firmware port
  const eyeCanvas = document.createElement('canvas');
  eyeCanvas.dataset.controls = 'eve3dCtl';
  const eyes = new window.EveEyes(eyeCanvas);
  const tex = new THREE.CanvasTexture(eyeCanvas); tex.colorSpace = THREE.SRGBColorSpace;
  const scr = new THREE.Mesh(new THREE.PlaneGeometry(34, 18.3), new THREE.MeshBasicMaterial({ map: tex, toneMapped: false }));
  scr.rotation.x = Math.PI / 2; scr.position.set(-1.5, -27, 26); robot.add(scr);
  const back = new THREE.Mesh(new THREE.PlaneGeometry(44, 19), new THREE.MeshPhysicalMaterial({ color: 0x030507, roughness: 0.15, clearcoat: 1 }));
  back.rotation.x = Math.PI / 2; back.position.set(-1.5, -26.7, 26); robot.add(back);

  const controls = new OrbitControls(cam, renderer.domElement);
  controls.target.set(0, 0, 0); controls.enableDamping = true; controls.enablePan = false;
  controls.minDistance = 250; controls.maxDistance = 1400;
  controls.autoRotate = true; controls.autoRotateSpeed = 1.2;
  controls.addEventListener('start', () => { controls.autoRotate = false; });
  home();

  // arm wave
  let waveUntil = 0;
  box.querySelector('[data-wave]').addEventListener('click', () => { waveUntil = performance.now() + 2600; eyes.command('STYLE:HAPPY'); });
  box.querySelector('[data-reset]').addEventListener('click', () => { home(); controls.autoRotate = true; });

  function home() {
    const d = 600 * Math.max(1, 0.85 / (cam.aspect || 1));
    cam.position.set(-0.33 * d, 0.16 * d, 0.93 * d); controls.target.set(0, 0, 0);
  }
  function resize() {
    const w = view.clientWidth, h = view.clientHeight;
    renderer.setSize(w, h, false); const first = cam.aspect === 1; cam.aspect = w / h; cam.updateProjectionMatrix(); if (first) home();
  }
  new ResizeObserver(resize).observe(view); resize();

  Promise.all([
    load('static', white), load('base', grey), load('head', white),
    load('armL', white, [-56, 0, -27]), load('armR', white, [56, 0, -27]),
  ]).then(() => {
    status.textContent = 'Drag to rotate · scroll or pinch to zoom';
    renderer.setAnimationLoop(t => {
      const w = t < waveUntil ? Math.max(0, Math.sin((waveUntil - t) / 2600 * Math.PI)) : 0;
      pivots.armL.rotation.x = -w * (1.2 + 0.35 * Math.sin(t / 120));
      pivots.armR.rotation.x = -w * (1.2 + 0.35 * Math.sin(t / 120 + 1.5));
      tex.needsUpdate = true; controls.update(); renderer.render(scene, cam);
    });
  }).catch(() => { status.textContent = 'Could not load the 3D model.'; });
}
