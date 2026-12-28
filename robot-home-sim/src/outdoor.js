import * as THREE from 'three';
import { FLOOR_Y } from './builders.js';

/* the sorting pad is a flush paving slab (top y = PAD_TOP); bins stand on it */
const PAD_TOP = 0.045;
const BIN_BASE_Y = PAD_TOP - 0.005;

function mulberry(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function cv(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; }
function tex(c) {
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  t.needsUpdate = true;
  return t;
}

/* ------------------------------------------------------------------ *
 *  Four storeys of warm stucco below our apartment — the 4F proof.
 *  The unit itself is assembled in world.js and interior.js.
 * ------------------------------------------------------------------ */

function lowerWindowCanvas(seed, mode = 'warm') {
  const W = 160, H = 208;
  const c = cv(W, H), ctx = c.getContext('2d');
  const rnd = mulberry(seed);
  ctx.clearRect(0, 0, W, H);
  if (mode === 'warm') {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, '#442a1d'); g.addColorStop(0.34, '#9d5f3a');
    g.addColorStop(0.68, '#e4a567'); g.addColorStop(1, '#ffd39c');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    // curtains gathered to the sides
    for (const side of [0, 1]) {
      for (let i = 0; i < 10; i++) {
        ctx.fillStyle = `rgba(52,32,24,${0.16 + rnd() * 0.22})`;
        const w = 4 + rnd() * 6;
        const x = side ? W - 14 - i * 4.1 - w : 14 + i * 4.1;
        ctx.fillRect(x, 0, w, H);
      }
    }
    // interior silhouettes
    ctx.fillStyle = 'rgba(51,29,22,.65)';
    ctx.fillRect(W * 0.16, H * 0.72, W * 0.28, H * 0.28);
    ctx.fillRect(W * 0.55, H * 0.63, W * 0.26, H * 0.37);
    ctx.beginPath(); ctx.arc(W * 0.38, H * 0.8, 22, 0, Math.PI * 2); ctx.fill();
    const glow = ctx.createRadialGradient(W * 0.55, H * 0.35, 2, W * 0.55, H * 0.35, 95);
    glow.addColorStop(0, 'rgba(255,225,170,.35)'); glow.addColorStop(1, 'rgba(255,200,130,0)');
    ctx.fillStyle = glow; ctx.fillRect(0, 0, W, H);
  } else if (mode === 'cool') {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, '#1e3442'); g.addColorStop(0.55, '#426374'); g.addColorStop(1, '#8b8f87');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = 'rgba(255,191,123,.2)'; ctx.fillRect(0, 0, W * 0.34, H);
    for (let i = 0; i < 8; i++) {
      ctx.fillStyle = `rgba(15,26,34,${0.14 + rnd() * 0.22})`;
      ctx.fillRect(0, 14 + i * 23, W, 3 + rnd() * 5);
    }
    ctx.fillStyle = 'rgba(10,18,24,.5)'; ctx.fillRect(0, H * 0.73, W, H * 0.27);
  } else {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, '#0d171e'); g.addColorStop(0.5, '#1f323d'); g.addColorStop(1, '#2e3d41');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = 'rgba(255,190,130,.20)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(0, H * 0.64); ctx.lineTo(W, H * 0.48); ctx.stroke();
  }
  // glass reflection streak
  const rg = ctx.createLinearGradient(0, 0, W, H);
  rg.addColorStop(0, 'rgba(255,225,190,.18)'); rg.addColorStop(0.22, 'rgba(255,225,190,0)');
  rg.addColorStop(0.75, 'rgba(175,210,225,.09)'); rg.addColorStop(1, 'rgba(175,210,225,0)');
  ctx.fillStyle = rg; ctx.fillRect(0, 0, W, H);
  return c;
}

function signCanvas() {
  const W = 960, H = 280;
  const c = cv(W, H), ctx = c.getContext('2d');
  ctx.fillStyle = '#171b1d'; ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = '#b58d58'; ctx.lineWidth = 5;
  ctx.strokeRect(12, 12, W - 24, H - 24);
  ctx.fillStyle = '#f2e1c6'; ctx.textAlign = 'center';
  ctx.font = '700 132px Georgia, "Microsoft YaHei", "PingFang SC", "SimSun", serif';
  ctx.letterSpacing = '20px';
  ctx.fillText('虹缤之都', W / 2 + 10, 156);
  ctx.letterSpacing = '0px';
  ctx.fillStyle = '#d5a967'; ctx.font = '500 29px Bahnschrift, Arial, sans-serif';
  ctx.fillText('H O N G B I N   R E S I D E N C E S   ·   1 1 5', W / 2, 240);
  return c;
}

function trashBin(kit, parent, T, M, x, z, kind, labelMat) {
  const bodyMat = { food: M.binFood, recycle: M.binRecycle, harmful: M.binHazard, other: M.binOther }[kind];
  const g = kit.group(parent, x, BIN_BASE_Y, z);
  // body — shares its colour with the rim
  kit.rbox(g, 1.05, 1.02, 1.0, 0.065, bodyMat, 0, 0.56, 0, { segments: 5, cast: true, receive: true });
  // open rim: four bars leave a real drop mouth above the (dark) bin interior
  kit.box(g, 1.10, 0.075, 0.08, bodyMat, 0, 1.08, 0.49, { cast: false });
  kit.box(g, 1.10, 0.075, 0.08, bodyMat, 0, 1.08, -0.49, { cast: false });
  kit.box(g, 0.08, 0.075, 0.90, bodyMat, 0.51, 1.08, 0, { cast: false });
  kit.box(g, 0.08, 0.075, 0.90, bodyMat, -0.51, 1.08, 0, { cast: false });
  const mouthMat = new THREE.MeshStandardMaterial({ color: 0x050607, roughness: 1, metalness: 0 });
  kit.box(g, 0.96, 0.012, 0.90, mouthMat, 0, 1.076, 0, { cast: false, receive: false });
  // hinged lid — pivots about its rear edge so the robot can drop waste into the mouth
  const lid = new THREE.Group();
  lid.position.set(0, 1.15, -0.54);
  g.add(lid);
  kit.rbox(lid, 1.10, 0.09, 1.08, 0.038, M.binLid, 0, 0, 0.54, { segments: 4 });
  kit.box(lid, 0.72, 0.04, 0.06, M.binDark, 0, 0.052, 1.045, { cast: false });
  kit.cyl(lid, 0.026, 0.026, 0.76, M.binDark, 0, 0.056, 1.075, { rz: Math.PI / 2, seg: 10, cast: false });
  // ribbed front edge & bumpers
  for (const sx of [-0.46, 0.46]) {
    kit.rbox(g, 0.09, 0.96, 0.11, 0.03, M.binDark, sx, 0.54, 0.49, { segments: 3 });
    kit.cyl(g, 0.105, 0.105, 0.085, M.tyre, sx, 0.105, 0.39, { rx: Math.PI / 2, seg: 22 });
  }
  // rear wheels
  kit.cyl(g, 0.105, 0.105, 0.085, M.tyre, -0.39, 0.105, -0.4, { rx: Math.PI / 2, seg: 22 });
  kit.cyl(g, 0.105, 0.105, 0.085, M.tyre, 0.39, 0.105, -0.4, { rx: Math.PI / 2, seg: 22 });
  kit.cyl(g, 0.043, 0.043, 0.09, M.steel, -0.39, 0.105, -0.4, { rx: Math.PI / 2, seg: 14 });
  kit.cyl(g, 0.043, 0.043, 0.09, M.steel, 0.39, 0.105, -0.4, { rx: Math.PI / 2, seg: 14 });
  // printed sorting plate
  const plate = new THREE.Mesh(new THREE.PlaneGeometry(0.80, 0.525), labelMat);
  plate.position.set(0, 0.60, 0.512);
  plate.castShadow = false; plate.receiveShadow = false;
  g.add(plate);
  // small label backing shadow
  kit.box(g, 0.84, 0.56, 0.01, M.binDark, 0, 0.60, 0.503, { cast: false, receive: false });
  return { g, lid, x, z, kind };
}

function frondGeometry(len, width, rise, droop, seed = 1) {
  const seg = 12;
  const pos = [], uv = [], idx = [];
  for (let i = 0; i <= seg; i++) {
    const t = i / seg;
    const w = width * (0.08 + 0.92 * Math.sin(Math.min(1, t * 1.12) * Math.PI * 0.92)) * (1 - 0.55 * t);
    const z = t * len;
    const y = Math.sin(t * Math.PI) * rise - t * t * droop;
    pos.push(-w, y, z, w, y, z);
    uv.push(0, t, 1, t);
    if (i < seg) {
      const a = i * 2;
      idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

function palm(kit, parent, x, z, height = 5.8, scale = 1, seed = 1, M = null) {
  const rnd = mulberry(seed * 77 + 5);
  const g = kit.group(parent, x, 0.04, z);
  // trunk — slight theatrical lean
  const leanX = (rnd() - 0.5) * 0.5, leanZ = (rnd() - 0.5) * 0.35;
  const pts = [];
  for (let i = 0; i <= 5; i++) {
    const t = i / 5;
    pts.push([leanX * t * t + Math.sin(t * 3.1) * 0.07, t * height, leanZ * t * t + Math.cos(t * 2.4) * 0.04]);
  }
  kit.tube(g, pts, 0.13 * scale * (0.82 + height * 0.035), M.bark, { segments: 18, radialSegments: 8 });
  // rings on trunk
  for (let i = 0; i < 8; i++) {
    const t = i / 8;
    kit.cyl(g, 0.155 * scale, 0.17 * scale, 0.055, M.bark, leanX * t * t + Math.sin(t * 3.1) * 0.07, 0.12 + t * height * 0.92, leanZ * t * t, { seg: 10, rx: 0.055, cast: false });
  }
  const topX = leanX + Math.sin(3.1) * 0.07, topZ = leanZ * 1 + Math.cos(2.4) * 0.04;
  const crown = kit.group(g, topX, height, topZ);
  const n = 11;
  for (let i = 0; i < n; i++) {
    const angle = (i / n) * Math.PI * 2 + rnd() * 0.35;
    const len = 2.2 + rnd() * 1.1;
    const geo = frondGeometry(len * scale, 0.21 * scale, 0.95 + rnd() * 0.45, 1.15 + rnd() * 1.25, seed);
    const leaf = new THREE.Mesh(geo, i % 3 === 0 ? M.palmLeafLight : M.palmLeaf);
    leaf.rotation.y = angle;
    leaf.rotation.z = (rnd() - 0.5) * 0.28;
    leaf.castShadow = true;
    leaf.receiveShadow = true;
    crown.add(leaf);
  }
  // a few hanging old fronds
  for (let i = 0; i < 3; i++) {
    const geo = frondGeometry(1.4 * scale, 0.15 * scale, -0.15, 1.5, seed + i);
    const leaf = new THREE.Mesh(geo, M.palmLeaf);
    leaf.rotation.y = rnd() * 6.28;
    leaf.position.y = -0.1 - rnd() * 0.15;
    leaf.castShadow = true;
    crown.add(leaf);
  }
  // necklace of seed pods
  for (let i = 0; i < 4; i++) {
    const a = i * 1.57 + 0.4;
    kit.sphere(crown, 0.105 * scale, M.bark, Math.cos(a) * 0.22, -0.16, Math.sin(a) * 0.22, { seg: 10, hseg: 8 });
  }
  kit.blob(parent, x + leanX * 0.5, z + leanZ * 0.5, 3.4 * scale, 3.4 * scale, 0.55, rnd() * 3, 0.052);
  // grass pit
  kit.cyl(parent, 0.72 * scale, 0.78 * scale, 0.055, M.planter, x, 0.075, z, { seg: 20, cast: false });
  kit.cyl(parent, 0.59 * scale, 0.59 * scale, 0.065, M.grass, x, 0.085, z, { seg: 20, cast: false });
  return g;
}

function parkedCar(kit, parent, x, z, color, ry = 0, M = null) {
  const g = kit.group(parent, x, 0.04, z, { ry });
  const paint = new THREE.MeshPhysicalMaterial({ color, roughness: 0.25, metalness: 0.55, clearcoat: 1, clearcoatRoughness: 0.12, envMapIntensity: 1.25 });
  const glass = new THREE.MeshPhysicalMaterial({ color: 0x14252b, roughness: 0.06, metalness: 0.5, transparent: true, opacity: 0.9, clearcoat: 1 });
  // long axis = local x
  kit.rbox(g, 4.15, 0.52, 1.76, 0.18, paint, 0, 0.68, 0, { segments: 5 });
  kit.rbox(g, 2.1, 0.5, 1.56, 0.17, paint, -0.15, 1.08, 0, { segments: 5 });
  kit.rbox(g, 1.62, 0.36, 1.44, 0.12, glass, -0.12, 1.1, 0, { segments: 4, cast: false });
  // hood & boot highlight
  kit.box(g, 1.1, 0.012, 1.58, paint, 1.35, 0.953, 0, { cast: false });
  // wheels
  for (const sx of [-1.34, 1.34]) for (const sz of [-0.86, 0.86]) {
    kit.cyl(g, 0.36, 0.36, 0.22, M.tyre, sx, 0.4, sz, { rx: Math.PI / 2, seg: 22 });
    kit.cyl(g, 0.21, 0.21, 0.24, M.chrome, sx, 0.4, sz, { rx: Math.PI / 2, seg: 18 });
  }
  // lights
  const head = new THREE.MeshBasicMaterial({ color: new THREE.Color(4.5, 3.0, 1.6) });
  const tail = new THREE.MeshBasicMaterial({ color: new THREE.Color(3.2, 0.3, 0.14) });
  for (const sz of [-0.56, 0.56]) {
    kit.rbox(g, 0.07, 0.18, 0.34, 0.03, head, 2.05, 0.74, sz, { segments: 3, cast: false });
    kit.rbox(g, 0.07, 0.15, 0.28, 0.03, tail, -2.07, 0.75, sz, { segments: 3, cast: false });
  }
  kit.box(g, 0.08, 0.12, 1.68, M.chrome, 2.07, 0.44, 0, { cast: false });
  kit.box(g, 0.08, 0.12, 1.68, M.chrome, -2.09, 0.44, 0, { cast: false });
  // license plate
  kit.box(g, 0.02, 0.17, 0.46, M.ceramicCream, 2.09, 0.57, 0, { cast: false });
  kit.blob(g, 0, 0, 5.2, 2.7, 0.7, 0, 0.051);
  return g;
}

function streetLamp(kit, parent, x, z, side = -1, lit = true) {
  const g = kit.group(parent, x, 0.05, z);
  const metal = new THREE.MeshStandardMaterial({ color: 0x1e2425, roughness: 0.38, metalness: 0.72 });
  kit.cyl(g, 0.07, 0.11, 5.2, metal, 0, 2.6, 0, { seg: 14 });
  kit.cyl(g, 0.18, 0.24, 0.34, metal, 0, 0.17, 0, { seg: 16 });
  kit.tube(g, [[0, 5.05, 0], [0, 5.42, side * 0.12], [0, 5.48, side * 0.62], [0, 5.34, side * 1.05]], 0.045, metal, { segments: 18, radialSegments: 8 });
  kit.cyl(g, 0.27, 0.24, 0.12, metal, 0, 5.30, side * 1.08, { seg: 20 });
  const glowMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(7.5, 4.2, 1.7) });
  kit.sphere(g, 0.115, glowMat, 0, 5.22, side * 1.08, { seg: 16, hseg: 10, cast: false });
  if (lit) kit.point(g, 0xffb266, 24, 12, 0, 5.15, side * 1.08);
  return g;
}

function tower(kit, parent, T, spec, index) {
  const { x, z, w, d, h, variant } = spec;
  const day = !!spec.day;
  const list = day ? (T.towersDay || T.towers) : T.towers;
  const mat = new THREE.MeshBasicMaterial({ map: list[variant % list.length], color: spec.tint === undefined ? (day ? 0xffffff : 0xbfb1a4) : spec.tint, toneMapped: true, fog: true });
  const m = kit.box(parent, w, h, d, mat, x, h / 2, z, { cast: false, receive: false });
  // crown / mechanical penthouse for shape variety
  const crownCol = day ? 0xb9b6b0 : 0x23252b;
  if (index % 3 === 0 && !day) {
    kit.box(parent, w * 0.68, h * 0.07, d * 0.68, new THREE.MeshBasicMaterial({ color: crownCol }), x, h + h * 0.035, z, { cast: false, receive: false });
    kit.cyl(parent, 0.06, 0.06, h * 0.16, new THREE.MeshBasicMaterial({ color: 0x1e2025 }), x, h + h * 0.09, z, { seg: 8, cast: false });
    kit.sphere(parent, 0.18, new THREE.MeshBasicMaterial({ color: new THREE.Color(3.6, 0.28, 0.2) }), x, h + h * 0.17, z, { seg: 10, hseg: 8, cast: false });
  } else if (index % 3 === 1 || day) {
    kit.box(parent, w * (day ? 0.35 : 0.78), day ? 2.2 : 0.5, d * (day ? 0.35 : 0.78), new THREE.MeshBasicMaterial({ color: day ? 0xc6c2ba : crownCol }), x + (day ? w * 0.2 : 0), h + (day ? 1.1 : 0.25), z - (day ? d * 0.15 : 0), { cast: false, receive: false });
  }
  return m;
}

export function buildOutdoor({ scene, T, M, kit, colliders, streetColliders = [] }) {
  const root = new THREE.Group();
  root.name = 'Outdoor';
  scene.add(root);

  /* ------------------------ lower storeys of block ---------------------- */

  const lower = new THREE.Group();
  lower.name = 'LowerStoreys';
  root.add(lower);

  const wallMat = new THREE.MeshStandardMaterial({ map: T.stucco, color: 0xe6e0d6, roughness: 0.92 });
  // lower storeys: 14.90 × 9.0 × 8.23 m block under the 115 m² 4F plan
  // (x -7.50..7.40, z -3.82..4.41 — follows the balcony A/B deck and the 退台)
  kit.box(lower, 14.90, 9.0, 0.22, wallMat, -0.05, 4.5, 4.30, { cast: true, receive: true });
  kit.box(lower, 14.90, 9.0, 0.22, wallMat, -0.05, 4.5, -3.71, { cast: true, receive: true });
  kit.box(lower, 0.22, 9.0, 8.23, wallMat, -7.39, 4.5, 0.295, { cast: true, receive: true });
  kit.box(lower, 0.22, 9.0, 8.23, wallMat, 7.29, 4.5, 0.295, { cast: true, receive: true });

  // stone base + cornice bands
  const trimMat = new THREE.MeshStandardMaterial({ color: 0xd8d2c8, roughness: 0.82 });
  const trimLight = new THREE.MeshStandardMaterial({ color: 0xefeae1, roughness: 0.82 });
  kit.box(lower, 15.02, 0.5, 0.3, M.concrete, -0.05, 0.25, 4.34, { cast: true });
  for (const y of [2.92, 5.94, 8.94]) {
    kit.box(lower, 15.0, 0.16, 0.30, trimLight, -0.05, y, 4.35, { cast: true });
    kit.box(lower, 0.30, 0.16, 8.44, trimLight, 7.24, y, 0.295, { cast: true });
    kit.box(lower, 0.30, 0.16, 8.44, trimLight, -7.34, y, 0.295, { cast: true });
  }
  // vertical pilasters for facade rhythm
  for (const x of [-7.20, -1.36, 1.4, 4.9, 7.10]) {
    kit.box(lower, x === -7.20 || x === 7.10 ? 0.28 : 0.20, 8.55, 0.12, trimMat, x, 4.7, 4.40, { cast: true });
  }

  // small window canvases
  const winTextures = [];
  for (let i = 0; i < 12; i++) {
    const mode = i % 5 === 0 ? 'dark' : (i % 4 === 0 ? 'cool' : 'warm');
    winTextures.push(tex(lowerWindowCanvas(300 + i * 13, mode)));
  }
  const winMats = winTextures.map(t => new THREE.MeshBasicMaterial({ map: t, toneMapped: true, fog: true }));

  // 4th floor is ours; add three storeys of windows below on south face
  for (let f = 0; f < 3; f++) {
    for (let wi = 0; wi < 5; wi++) {
      // lobby entrance occupies the middle bay on the ground floor; the bay
      // directly above it is kept as blank wall for the building sign.
      if ((f === 0 && wi === 2) || (f === 1 && wi === 3)) continue;
      const x = [-6.20, -3.30, 0.0, 3.14, 6.05][wi] + (wi === 2 ? 0.28 : 0);
      const y = f * 3.0 + 1.62;
      const mat = winMats[(f * 5 + wi * 3) % winMats.length];
      const wm = new THREE.Mesh(new THREE.PlaneGeometry(1.24, 1.66), mat);
      wm.position.set(x, y, 4.415);
      wm.castShadow = false; wm.receiveShadow = false;
      lower.add(wm);
      // frames & sill
      const fr = new THREE.MeshStandardMaterial({ color: 0x2a2c2b, roughness: 0.5, metalness: 0.3 });
      const fm = M.frame;
      kit.box(lower, 1.35, 0.075, 0.11, fm, x, y + 0.86, 4.44, { cast: false });
      kit.box(lower, 1.35, 0.075, 0.11, fm, x, y - 0.86, 4.44, { cast: false });
      kit.box(lower, 0.075, 1.76, 0.11, fm, x - 0.64, y, 4.44, { cast: false });
      kit.box(lower, 0.075, 1.76, 0.11, fm, x + 0.64, y, 4.44, { cast: false });
      kit.box(lower, 0.042, 1.7, 0.12, fm, x, y, 4.45, { cast: false });
      kit.box(lower, 1.5, 0.075, 0.24, trimLight, x, y - 0.94, 4.47, { cast: false });
    }
    // east & west side windows
    for (const ez of [-2.6, -0.1, 2.25]) {
      const mat = winMats[(f * 7 + Math.round((ez + 3) * 3)) % winMats.length];
      for (const s of [-1, 1]) {
        const xf = s > 0 ? 7.18 : -7.28;       // outer face of the new side walls
        const wm = new THREE.Mesh(new THREE.PlaneGeometry(1.14, 1.5), mat);
        wm.position.set(xf + s * 0.006, f * 3.0 + 1.68, ez + 0.5);
        wm.rotation.y = s * Math.PI / 2;
        wm.castShadow = false; wm.receiveShadow = false;
        lower.add(wm);
        kit.box(lower, 0.08, 0.07, 1.25, M.frame, xf + s * 0.022, f * 3.0 + 2.48, ez + 0.5, { cast: false });
        kit.box(lower, 0.08, 0.07, 1.25, M.frame, xf + s * 0.022, f * 3.0 + 0.86, ez + 0.5, { cast: false });
      }
    }
  }

  // lobby entrance on ground floor
  const lobby = new THREE.Group();
  // the lobby entrance has moved left to make room for the glass lift tower
  lobby.position.set(1.68, 0, 4.42);
  lower.add(lobby);
  const lobbyGlass = new THREE.MeshPhysicalMaterial({ color: 0x1c343d, roughness: 0.05, metalness: 0.65, clearcoat: 1, envMapIntensity: 1.4 });
  kit.box(lobby, 2.15, 2.55, 0.08, lobbyGlass, 0, 1.4, 0.01, { cast: false });
  kit.rbox(lobby, 2.45, 0.12, 0.22, 0.035, M.brass, 0, 2.72, 0.04);
  kit.box(lobby, 0.065, 2.55, 0.12, M.brass, -1.07, 1.4, 0.05, { cast: false });
  kit.box(lobby, 0.065, 2.55, 0.12, M.brass, 1.07, 1.4, 0.05, { cast: false });
  kit.box(lobby, 0.055, 2.55, 0.12, M.brass, 0, 1.4, 0.06, { cast: false });
  for (const hx of [-0.22, 0.22]) {
    kit.cyl(lobby, 0.022, 0.022, 0.7, M.brass, hx, 1.2, 0.10, { seg: 10, cast: false });
    kit.box(lobby, 0.05, 0.035, 0.08, M.brass, hx, 1.45, 0.11, { cast: false });
  }
  // glowing transom
  const transom = new THREE.MeshStandardMaterial({ color: 0xffd9a3, emissive: 0xffb36a, emissiveIntensity: 2.0, roughness: 0.5 });
  kit.box(lobby, 1.65, 0.17, 0.06, transom, 0, 2.84, 0.05, { cast: false });
  // canopy
  kit.rbox(lobby, 2.06, 0.16, 1.25, 0.035, trimLight, 0, 3.02, 0.55, { segments: 4, cast: true });
  kit.box(lobby, 2.10, 0.045, 0.06, M.brassDark, 0, 3.1, 1.16, { cast: false });
  kit.point(lobby, 0xffb06b, 22, 8, 0, 2.65, 0.85);
  // building sign
  const signMat = new THREE.MeshBasicMaterial({ map: tex(signCanvas()), toneMapped: true });
  // A 1.60 × 0.46 m nameplate centred in the clear bay above the lobby: x 1.06..2.66 —
  // right of the 1F window frame/sill (x ≤ 1.03) and left of the lift tower (x ≥ 2.69).
  // z=4.50 puts it 4 cm proud of the pilaster at x=1.4 (front face 4.46) so the name stays whole.
  const sign = new THREE.Mesh(new THREE.PlaneGeometry(1.60, 0.46), signMat);
  sign.position.set(1.86, 3.80, 4.50);
  sign.castShadow = false; sign.receiveShadow = false;
  lower.add(sign);
  kit.box(lower, 1.74, 0.04, 0.07, M.brass, 1.86, 4.085, 4.50, { cast: false });
  kit.box(lower, 1.74, 0.04, 0.07, M.brass, 1.86, 3.515, 4.50, { cast: false });

  // wall sconces
  const sconceMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(5.5, 3.2, 1.3) });
  for (const [x, y] of [[-4.36, 2.55], [4.52, 2.55], [-4.36, 5.55], [4.52, 5.55], [-4.36, 8.5], [4.52, 8.5]]) {
    kit.rbox(lower, 0.16, 0.34, 0.12, 0.04, M.brassDark, x, y, 4.43, { segments: 3, cast: false });
    kit.sphere(lower, 0.075, sconceMat, x, y + 0.14, 4.48, { seg: 12, hseg: 8, cast: false });
  }

  // shallow corbels under the 4F 退台 / balcony edges
  for (const x of [-6.7, -2.8, 1.2, 5.4]) {
    kit.rbox(lower, 0.16, 0.42, 0.34, 0.035, trimMat, x, 8.74, 4.50, { segments: 3, cast: true });
  }

  /* ------------------------------ ground plane -------------------------- */

  const ground = new THREE.Group();
  ground.name = 'Ground';
  root.add(ground);

  const asphaltTex = T.asphalt.clone();
  asphaltTex.repeat.set(24, 24); asphaltTex.needsUpdate = true;
  const asphaltMat = new THREE.MeshStandardMaterial({ map: asphaltTex, color: 0x8e8a86, roughness: 0.86, metalness: 0.0 });
  kit.plane(ground, 240, 230, asphaltMat, 0, -0.025, 48, { receive: true });
  // the city keeps going north of the block (under the north avenue skyline)
  kit.plane(ground, 240, 130, asphaltMat, 0, -0.026, -132, { receive: true });

  const sidewalkTex = T.sidewalk.clone();
  sidewalkTex.repeat.set(18, 1.4); sidewalkTex.needsUpdate = true;
  const sidewalkMat = new THREE.MeshStandardMaterial({ map: sidewalkTex, color: 0xf0ede7, roughness: 0.9 });
  kit.plane(ground, 76, 4.9, sidewalkMat, 0, 0.025, 8.13, { receive: true });

  // apron wrapping the block
  kit.box(ground, 20, 0.06, 10.8, M.concrete, 0, 0.0, 0.0, { cast: false, receive: true });
  kit.box(ground, 76, 0.16, 0.2, M.concrete, 0, 0.08, 10.62, { cast: false, receive: true });
  kit.box(ground, 76, 0.12, 0.16, M.concrete, 0, 0.03, 19.02, { cast: false });

  // road paint
  for (let x = -36; x <= 36; x += 5.2) {
    kit.box(ground, 2.4, 0.012, 0.13, M.roadLine, x, 0.005, 14.3, { cast: false, receive: false });
  }
  kit.box(ground, 76, 0.012, 0.085, M.roadLineWhite, 0, 0.005, 10.95, { cast: false, receive: false });
  kit.box(ground, 76, 0.012, 0.085, M.roadLineWhite, 0, 0.005, 17.6, { cast: false, receive: false });

  // far sidewalk
  kit.plane(ground, 76, 3.0, sidewalkMat, 0, 0.026, 20.55, { receive: true });

  /* ------------------------- downstair sorting point -------------------- */

  const bins = new THREE.Group();
  bins.name = 'DownstairsSortingPoint';
  root.add(bins);

  // flush concrete pad with yellow hatching (drivable — the robot can roll right up to the bins)
  kit.rbox(bins, 6.8, PAD_TOP, 2.75, 0.04, M.concrete, -1.45, PAD_TOP / 2, 7.45, { segments: 3, receive: true });
  const yellow = new THREE.MeshStandardMaterial({ color: 0xd7ad4c, roughness: 0.78, emissive: 0x4e380e, emissiveIntensity: 0.3 });
  for (const z of [6.13, 8.77]) kit.box(bins, 6.5, 0.018, 0.07, yellow, -1.45, PAD_TOP + 0.006, z, { cast: false });
  for (const x of [-4.72, 1.82]) kit.box(bins, 0.07, 0.018, 2.55, yellow, x, PAD_TOP + 0.006, 7.45, { cast: false });
  for (let i = 0; i < 8; i++) {
    kit.box(bins, 0.39, 0.018, 0.055, yellow, -4.55 + i * 0.51, PAD_TOP + 0.008, 8.61, { cast: false, rz: -0.55 });
  }

  const labelMats = {};
  for (const k of ['food', 'recycle', 'harmful', 'other']) {
    labelMats[k] = new THREE.MeshStandardMaterial({ map: T.binLabels[k], roughness: 0.52, metalness: 0.02, transparent: false, toneMapped: true });
    labelMats[k].map.wrapS = labelMats[k].map.wrapT = THREE.ClampToEdgeWrapping;
  }
  const kinds = ['food', 'recycle', 'harmful', 'other'];
  const bx = [-3.46, -2.14, -0.82, 0.50];
  const binHandles = {};
  kinds.forEach((k, i) => { binHandles[k] = trashBin(kit, bins, T, M, bx[i], 7.50 + (i % 2) * 0.02, k, labelMats[k]); });

  // subtle inner glow so the coloured labels survive the warm sunset
  kit.point(bins, 0x9fc4de, 3, 4.5, -1.4, 1.6, 8.1);

  // small green "sorting point" sign on a post
  const post = new THREE.Group();
  post.position.set(2.06, 0.13, 8.22);
  bins.add(post);
  kit.cyl(post, 0.045, 0.052, 2.28, M.frame, 0, 1.14, 0, { seg: 12 });
  kit.cyl(post, 0.24, 0.3, 0.11, M.concreteDark, 0, 0.055, 0, { seg: 20 });
  const signMatBins = new THREE.MeshBasicMaterial({ map: T.labelBins, transparent: true, toneMapped: true });
  const signBins = new THREE.Mesh(new THREE.PlaneGeometry(1.95, 0.49), signMatBins);
  signBins.position.set(0, 2.12, 0.03);
  signBins.castShadow = false; signBins.receiveShadow = false;
  post.add(signBins);
  // second face for viewers coming from inside
  const signBinsBack = signBins.clone();
  signBinsBack.position.z = -0.03; signBinsBack.rotation.y = Math.PI;
  post.add(signBinsBack);

  // address plate + lamp on the bin pad
  kit.point(bins, 0xffc27b, 7, 5.5, -1.45, 2.2, 8.8);
  kit.cyl(bins, 0.035, 0.04, 2.4, M.frame, -4.72, 1.2, 8.82, { seg: 10 });
  kit.sphere(bins, 0.09, new THREE.MeshBasicMaterial({ color: new THREE.Color(5.5, 3.0, 1.2) }), -4.72, 2.42, 8.82, { seg: 12, hseg: 8, cast: false });

  // lamp posts on the street
  streetLamp(kit, ground, -8.4, 9.7, -1);
  streetLamp(kit, ground, 8.3, 9.7, -1);

  /* --------------------------- palms & planting ------------------------- */

  const trees = new THREE.Group();
  trees.name = 'Palms';
  root.add(trees);
  palm(kit, trees, -9.35, 9.12, 5.9, 1.0, 3, M);
  palm(kit, trees, 9.05, 9.15, 5.5, 0.93, 7, M);
  palm(kit, trees, -17.5, 18.85, 6.7, 1.04, 11, M);
  palm(kit, trees, -8.2, 18.9, 5.2, 0.88, 13, M);
  palm(kit, trees, 3.4, 18.9, 6.4, 1.02, 17, M);
  palm(kit, trees, 14.0, 18.9, 5.6, 0.95, 19, M);
  palm(kit, trees, 25.0, 18.9, 6.8, 1.0, 23, M);
  palm(kit, trees, -27.5, 18.9, 6.2, 0.98, 29, M);
  palm(kit, trees, 36.0, 18.9, 6.6, 1.0, 31, M);

  // low hedge along the far pavement
  const hedgeA = new THREE.MeshStandardMaterial({ color: 0x3c5138, roughness: 0.95 });
  const hedgeB = new THREE.MeshStandardMaterial({ color: 0x526544, roughness: 0.95 });
  for (let i = 0; i < 32; i++) {
    const x = -38 + i * 2.45;
    if (Math.abs(x - 0.5) < 1.7) continue;
    kit.rbox(ground, 1.75 + (i % 3) * 0.35, 0.58 + (i % 2) * 0.15, 0.72, 0.24, i % 2 ? hedgeA : hedgeB, x, 0.33, 20.55, { segments: 4, cast: true });
  }
  // planter boxes either side of the lobby
  for (const [x, w] of [[-5.9, 2.1], [6.1, 1.75]]) {
    kit.rbox(ground, w, 0.48, 0.72, 0.06, M.planter, x, 0.29, 5.82, { segments: 3 });
    kit.rbox(ground, w - 0.16, 0.42, 0.56, 0.22, hedgeB, x, 0.68, 5.82, { segments: 4, cast: true });
  }

  /* ---------------- north avenue (the view from the 4F glass) ------------ */
  // The living / car / arm cameras look north over what the caption calls
  // "the avenue".  From the 10.8 m eye the glass frames elevations −16…+10°,
  // so what actually reads is: a near palm row right outside the glass
  // (crowns peek over the sofa line), the avenue's tree line 40 m out
  // (crowns ≈ 7–9 m ⇒ elevation −4…−1°, the green band in mid-frame), low
  // tower row at z −104…−146 behind it.  The pavement, lane paint and lamps
  // are there for the overview cutaway and for completeness.
  // Purely visual: the robot never comes up here, nothing is added to
  // streetColliders.
  {
    // near pavement (between the kerb and the apron), far pavement across the road
    kit.plane(ground, 76, 2.9, sidewalkMat, 0, 0.028, -6.85, { receive: true });
    kit.box(ground, 76, 0.14, 0.18, M.concrete, 0, 0.06, -8.36, { cast: false, receive: true });
    kit.plane(ground, 76, 2.6, sidewalkMat, 0, 0.026, -16.6, { receive: true });
    kit.box(ground, 76, 0.14, 0.18, M.concrete, 0, 0.06, -15.24, { cast: false, receive: true });

    // lane paint: centre dashes + two edge lines
    for (let x = -36; x <= 36; x += 5.2) kit.box(ground, 2.4, 0.012, 0.13, M.roadLine, x, 0.005, -11.8, { cast: false, receive: false });
    kit.box(ground, 76, 0.012, 0.085, M.roadLineWhite, 0, 0.005, -8.62, { cast: false, receive: false });
    kit.box(ground, 76, 0.012, 0.085, M.roadLineWhite, 0, 0.005, -14.95, { cast: false, receive: false });

    // ---- v4 · the real-home window view: a podium roof terrace right below the glass
    // (grey pavers, solar-panel array on the left, low parapet + glass rail), then a
    // green strip with broadleaf street trees, then light grey residential blocks. ----
    const roofY = 7.95;
    const paverTex = T.sidewalk.clone();
    paverTex.wrapS = paverTex.wrapT = THREE.RepeatWrapping;
    paverTex.repeat.set(26, 13); paverTex.needsUpdate = true;
    const paverMat = new THREE.MeshStandardMaterial({ map: paverTex, color: 0xc6c5c0, roughness: 0.9 });
    const roofWallMat = new THREE.MeshStandardMaterial({ map: T.stucco, color: 0xcfcbc3, roughness: 0.92 });
    // podium body (lower storeys of the neighbouring wing) + paver roof slab
    kit.box(ground, 43, roofY - 0.30, 19.5, roofWallMat, -6.5, (roofY - 0.30) / 2, -14.0, { cast: true, receive: true });
    kit.box(ground, 43.3, 0.30, 19.8, paverMat, -6.5, roofY - 0.15, -14.0, { cast: false, receive: true });
    // low parapet + glass balustrade along the north edge (z = -23.85)
    const parapetMat = new THREE.MeshStandardMaterial({ color: 0xb9b6b0, roughness: 0.88 });
    kit.box(ground, 43.3, 0.22, 0.22, parapetMat, -6.5, roofY + 0.11, -23.85, { cast: false });
    kit.box(ground, 43.0, 0.95, 0.03, M.glassRail, -6.5, roofY + 0.70, -23.80, { cast: false, receive: false });
    kit.box(ground, 43.0, 0.045, 0.05, M.steel, -6.5, roofY + 1.18, -23.80, { cast: false });
    for (const px of [-27.85, 14.85]) kit.box(ground, 0.24, 1.05, 19.8, parapetMat, px, roofY + 0.52, -14.0, { cast: false });
    // solar-panel array (left half of the terrace, photo): tilted dark modules on steel frames
    const panelMat = new THREE.MeshStandardMaterial({ color: 0x1d2b3a, roughness: 0.25, metalness: 0.45, envMapIntensity: 1.2 });
    const frameMat = new THREE.MeshStandardMaterial({ color: 0x9aa0a4, roughness: 0.45, metalness: 0.6 });
    for (let i = 0; i < 4; i++) {
      const px = -6.8 + i * 2.9, pz = -10.8 - (i % 2) * 1.6;
      const g = kit.group(ground, px, roofY, pz);
      for (const sx of [-1.25, 1.25]) for (const sz of [-0.7, 0.7]) {
        kit.cyl(g, 0.028, 0.034, 0.85, frameMat, sx, 0.42, sz, { seg: 8, cast: false });
        kit.cyl(g, 0.022, 0.022, 0.80, frameMat, sx, 0.92, sz + 0.22, { rx: -0.55, seg: 8, cast: false });
        kit.cyl(g, 0.020, 0.020, 0.62, frameMat, sx, 0.62, sz + 0.45, { rx: 0.72, seg: 8, cast: false });
      }
      const panel = kit.box(g, 2.9, 0.07, 1.85, panelMat, 0, 1.42, 0.02, { rx: -0.58, cast: false });
      // aluminium grid ribs on the module face
      for (const dz of [-0.6, 0, 0.6]) kit.box(g, 2.96, 0.03, 0.05, frameMat, 0, 1.42 + dz * Math.sin(0.58), 0.02 + dz * Math.cos(0.58), { rx: -0.58, cast: false });
      kit.box(g, 0.05, 0.03, 1.9, frameMat, 0, 1.42, 0.02, { rx: -0.58, cast: false });
    }
    // roof planters + shrubs along the rim (photo: green tufts at the terrace edge)
    for (const [sx, sz, sw] of [[-2.5, -23.0, 2.2], [4.5, -22.8, 2.0], [10.5, -22.9, 2.4]]) {
      kit.box(ground, sw, 0.36, 0.55, M.concrete, sx, roofY + 0.18, sz, { cast: false, receive: true });
      for (let k = 0; k < 5; k++) {
        kit.sphere(ground, 0.26 + (k % 2) * 0.09, k % 2 ? M.leaf : M.leafOlive, sx - sw * 0.34 + k * (sw * 0.17), roofY + 0.60 + (k % 2) * 0.11, sz + ((k * 3) % 2 - 0.5) * 0.12, { seg: 9, hseg: 7, sx: 1.15, sy: 0.9, sz: 0.95 });
      }
    }
    // small trees just beyond the parapet on the right (photo: green canopies at the rim)
    for (const [tx, tr] of [[6.8, 1.15], [10.2, 1.35], [13.4, 1.1]]) {
      kit.sphere(ground, tr, M.leafOlive, tx, roofY + 1.65, -28.0, { seg: 11, hseg: 9, sx: 1.1, sy: 0.85, sz: 1.0 });
      kit.sphere(ground, tr * 0.65, M.leafLight, tx + 0.7, roofY + 1.95, -28.4, { seg: 10, hseg: 8, sx: 1.1, sy: 0.85, sz: 1.0 });
    }
    for (const [hx, hz] of [[9.2, -10.5], [10.6, -10.5]]) {
      kit.box(ground, 1.1, 0.9, 0.9, new THREE.MeshStandardMaterial({ color: 0xc5c7c7, roughness: 0.62, metalness: 0.25 }), hx, roofY + 0.45, hz, { cast: false });
    }

    // green strip + sidewalk beyond the podium (z -32..-40), broadleaf street trees
    kit.plane(ground, 150, 9, M.grass, 0, -0.02, -35.5, { receive: true });
    kit.plane(ground, 150, 3.0, sidewalkMat, 0, -0.012, -40.8, { receive: true });
    for (let i = 0; i < 14; i++) {
      const tx = -36 + i * 5.4 + ((i * 7) % 5 - 2) * 0.6, tz = -36.5 - (i % 3) * 0.7;
      kit.cyl(trees, 0.09, 0.13, 2.6, M.bark, tx, 1.3, tz, { seg: 7, cast: false });
      kit.sphere(trees, 1.55 + (i % 3) * 0.22, i % 2 ? M.leaf : M.leafOlive, tx, 3.9 + (i % 2) * 0.35, tz, { seg: 10, hseg: 8, sx: 1.0, sy: 0.85, sz: 1.0 });
    }
    // two lamps on the near kerb, arms over the road (unlit props for the overview)
    streetLamp(kit, ground, -19.6, -7.55, -1, false);
    streetLamp(kit, ground, 10.4, -7.55, -1, false);
  }

  /* ---------------------------- street furniture ------------------------ */

  const parked = new THREE.Group();
  parked.name = 'ParkedCars';
  root.add(parked);
  parkedCar(kit, parked, -11.6, 16.22, 0x1f4d56, 0, M);
  parkedCar(kit, parked, 12.7, 16.22, 0xa85638, Math.PI, M);
  parkedCar(kit, parked, -20.8, 16.22, 0x2b2e31, 0, M);

  // retro street sign / parking meter accents
  for (const [x, z] of [[-9.8, 10.42], [5.5, 10.42]]) {
    kit.cyl(ground, 0.032, 0.036, 1.05, M.frame, x, 0.56, z, { seg: 10 });
    kit.cyl(ground, 0.12, 0.13, 0.34, M.frame, x, 1.24, z, { seg: 14 });
    kit.sphere(ground, 0.085, M.brassDark, x, 1.44, z, { seg: 12 });
  }

  /* -------------------------- ocean & far skyline ----------------------- */

  const vista = new THREE.Group();
  vista.name = 'Vista';
  scene.add(vista);

  // Bay glimpsed to the south-west.  A lit water material is a trap here: the
  // studio IBL and the grazing sun highlight turn it into a beige mirror.  So
  // the bay is painted (unlit) — near bank in deep teal, far water picking up
  // the rose/amber of the sky, a soft warm column under the sun, and hundreds
  // of broken ripple dashes for shimmer.  Canvas top = near bank (z≈1);
  // canvas bottom = horizon (z≈191).  u≈0.47 is the sun's bearing.
  const waterC = cv(1024, 512);
  {
    const g = waterC.getContext('2d');
    const rnd = mulberry(4117);
    const gr = g.createLinearGradient(0, 0, 0, 512);
    gr.addColorStop(0.00, '#0e1f2b');
    gr.addColorStop(0.26, '#142a35');
    gr.addColorStop(0.50, '#243440');
    gr.addColorStop(0.66, '#423a48');
    gr.addColorStop(0.78, '#6e4c50');
    gr.addColorStop(0.88, '#a6665a');
    gr.addColorStop(0.95, '#d38b66');
    gr.addColorStop(1.00, '#efb07c');
    g.fillStyle = gr; g.fillRect(0, 0, 1024, 512);

    // broad warm reflection column under the sun
    g.save(); g.translate(480, 492); g.scale(1, 2.7);
    const colGrad = g.createRadialGradient(0, 0, 6, 0, 0, 150);
    colGrad.addColorStop(0, 'rgba(255,206,150,.50)');
    colGrad.addColorStop(0.35, 'rgba(255,180,122,.26)');
    colGrad.addColorStop(0.72, 'rgba(255,156,108,.08)');
    colGrad.addColorStop(1, 'rgba(255,150,100,0)');
    g.fillStyle = colGrad; g.beginPath(); g.arc(0, 0, 150, 0, Math.PI * 2); g.fill(); g.restore();

    // slow dark swells
    for (let i = 0; i < 16; i++) {
      const y = 60 + rnd() * 430;
      const w = 180 + rnd() * 320;
      const x = rnd() * 1024;
      g.save(); g.translate(x, y); g.scale(1, 0.035);
      const sw = g.createRadialGradient(0, 0, 0, 0, 0, w);
      sw.addColorStop(0, 'rgba(8,20,28,.22)'); sw.addColorStop(1, 'rgba(8,20,28,0)');
      g.fillStyle = sw; g.beginPath(); g.arc(0, 0, w, 0, Math.PI * 2); g.fill(); g.restore();
    }

    // shimmer dashes: cool/teal near, warm/amber far, densest under the sun
    for (let i = 0; i < 760; i++) {
      const y = 24 + Math.pow(rnd(), 0.72) * 486;
      const far = Math.min(1, y / 512);               // 0 near → 1 horizon
      const colFall = Math.exp(-Math.pow((rnd() - 0.5) * 2.6, 2));
      const x = 480 + (rnd() - 0.5) * (240 + 640 * (1 - colFall * 0.55));
      const w = 5 + rnd() * (10 + 62 * (1 - far * 0.55));
      const h = 0.8 + rnd() * (0.8 + 2.0 * far);
      const warm = far > 0.55 || (colFall > 0.62 && far > 0.25);
      const a = (0.05 + rnd() * 0.16) * (0.45 + 0.55 * far);
      const rgb = warm ? '255,204,150' : '132,176,186';
      const lg = g.createLinearGradient(x - w, y, x + w, y);
      lg.addColorStop(0, `rgba(${rgb},0)`);
      lg.addColorStop(0.5, `rgba(${rgb},${a.toFixed(3)})`);
      lg.addColorStop(1, `rgba(${rgb},0)`);
      g.fillStyle = lg;
      g.beginPath(); g.ellipse(x, y, w, h, 0, 0, Math.PI * 2); g.fill();
    }

    // crisp golden glints close to the horizon, tight around the sun column
    for (let i = 0; i < 90; i++) {
      const y = 300 + Math.pow(rnd(), 0.6) * 195;
      const x = 480 + (rnd() - 0.5) * (90 + rnd() * 290);
      const w = 8 + rnd() * 44;
      const h = 0.8 + rnd() * 1.3;
      const a = 0.22 + rnd() * 0.36;
      const lg = g.createLinearGradient(x - w, y, x + w, y);
      lg.addColorStop(0, 'rgba(255,224,170,0)');
      lg.addColorStop(0.5, `rgba(255,226,174,${a.toFixed(3)})`);
      lg.addColorStop(1, 'rgba(255,224,170,0)');
      g.fillStyle = lg;
      g.beginPath(); g.ellipse(x, y, w, h, 0, 0, Math.PI * 2); g.fill();
    }
  }
  const waterMat = new THREE.MeshBasicMaterial({ map: tex(waterC), toneMapped: true, fog: true });
  kit.plane(vista, 170, 190, waterMat, -112, 0.012, 96, { receive: false });

  const skyline = new THREE.Group();
  skyline.name = 'Skyline';
  vista.add(skyline);

  const towers = [
    { x: -27, z: 94, w: 10, d: 10, h: 23, variant: 5 },
    { x: -15.5, z: 82, w: 9, d: 9, h: 33, variant: 1 },
    { x: -4.6, z: 88, w: 10, d: 10, h: 39, variant: 0 },
    { x: 7.0, z: 76, w: 10, d: 10, h: 25, variant: 2 },
    { x: 18.6, z: 86, w: 9, d: 10, h: 45, variant: 4 },
    { x: 30.8, z: 84, w: 13, d: 11, h: 34, variant: 3 },
    { x: 44.0, z: 97, w: 13, d: 12, h: 51, variant: 0 },
    { x: 59.0, z: 90, w: 10, d: 10, h: 37, variant: 1 },
    { x: 72.0, z: 104, w: 12, d: 11, h: 47, variant: 4 },
    { x: -42.0, z: 112, w: 10, d: 10, h: 29, variant: 2 },
    { x: 0.0, z: 130, w: 14, d: 12, h: 58, variant: 3 },
    { x: 24.0, z: 136, w: 14, d: 13, h: 63, variant: 0 },
    { x: 52.0, z: 132, w: 15, d: 13, h: 57, variant: 1 },
    { x: 88.0, z: 126, w: 14, d: 13, h: 52, variant: 5 },
    { x: -24.0, z: 126, w: 12, d: 12, h: 38, variant: 4 },
    { x: -63.0, z: 133, w: 11, d: 10, h: 24, variant: 2 },
  ];
  towers.forEach((s, i) => tower(kit, skyline, T, s, i));

  // ---- north avenue skyline ------------------------------------------------
  // The living / car / arm cameras look NORTH through the full-height glazing,
  // so the old backdrop left a blank dark asphalt band behind the glass.
  // From the living eye (10.8 m, pitched −9°) the glass only frames elevations
  // 0…+10°, so the skyline has to stay LOW to leave any sky: these far towers
  // sit at z −100…−146 (≈100–145 m away) with tops at 3–11° elevation, the
  // same distance band and window texture as the bay skyline in SCENE 06.
  // (Tries at z −36…−55 filled the whole glass with giant pastel window
  // squares — far too close — and a low-rise row at z −57…−63 still read as a
  // dark wall from the low car camera, so only the tree line at z ≈ −42 and
  // this tower row remain.)  They sit behind the sunset camera (which looks
  // south-west) so only the north-facing views change.
  // v4 · daylight residential neighbourhood (real-home photo): light grey / off-white
  // mid-rise slabs ~45 m across the way with gaps of sky, a hazier second rank behind.
  const northHouses = [
    // near rank (z ≈ -46..-54): 5–6 storey slabs, tops 2.5–6° above the 4F eye, sky gaps between
    { x: -34, z: -48, w: 14, d: 11, h: 13.0, variant: 0, tint: 0xe9e7e3 },
    { x: -16, z: -52, w: 13, d: 11, h: 15.0, variant: 3, tint: 0xefede9 },
    { x: 1.5, z: -47, w: 11, d: 10, h: 13.6, variant: 2, tint: 0xe6e5e2 },
    { x: 17.0, z: -50, w: 14, d: 11, h: 15.4, variant: 1, tint: 0xedebe7 },
    { x: 34.5, z: -46, w: 13, d: 11, h: 12.6, variant: 4, tint: 0xe8e6e2 },
    { x: -53, z: -55, w: 14, d: 11, h: 16.2, variant: 5, tint: 0xe4e3e1 },
    // second rank (z ≈ -70..-80): slightly hazier, taller
    { x: -40, z: -74, w: 16, d: 13, h: 19, variant: 2, tint: 0xd2d5d7 },
    { x: -19, z: -78, w: 15, d: 13, h: 22, variant: 0, tint: 0xced2d5 },
    { x: 3, z: -72, w: 16, d: 13, h: 18.5, variant: 4, tint: 0xd4d7d9 },
    { x: 25, z: -76, w: 15, d: 13, h: 21, variant: 1, tint: 0xcdd1d4 },
    { x: 50, z: -72, w: 17, d: 13, h: 18, variant: 3, tint: 0xd4d7d9 },
    // far hazy towers (z ≈ -104..-128)
    { x: -58, z: -118, w: 15, d: 13, h: 27, variant: 5, tint: 0xc1c9d0 },
    { x: -32, z: -112, w: 16, d: 13, h: 25, variant: 0, tint: 0xc4ccd3 },
    { x: -6, z: -122, w: 17, d: 13, h: 30, variant: 2, tint: 0xbfc8d0 },
    { x: 22, z: -116, w: 16, d: 13, h: 26, variant: 3, tint: 0xc2cad1 },
    { x: 48, z: -124, w: 18, d: 13, h: 32, variant: 4, tint: 0xbec7cf },
    { x: 74, z: -114, w: 15, d: 13, h: 24, variant: 1, tint: 0xc4ccd3 },
  ];
  northHouses.forEach((s, i) => tower(kit, skyline, T, { ...s, day: true }, i));

  // low-rise waterfront blocks for layered depth
  const lowMats = [2, 4, 1, 5, 3, 0].map((v) => new THREE.MeshBasicMaterial({ map: T.towers[v % T.towers.length], color: 0x6d6268, toneMapped: true, fog: true }));
  const roofMat = new THREE.MeshBasicMaterial({ color: 0x211c24, fog: true });
  let lowIx = 0;
  for (const [x, z, w, d, h] of [[-34, 62, 13, 9, 8.5], [26, 58, 17, 10, 9], [46, 63, 14, 9, 12], [-50, 76, 12, 9, 10], [-58, 55, 10, 8, 6.2], [67, 58, 18, 11, 10]]) {
    const b = kit.box(skyline, w, h, d, lowMats[lowIx % lowMats.length], x, h / 2, z, { cast: false, receive: false });
    kit.box(skyline, w + 0.3, 0.28, d + 0.3, roofMat, x, h + 0.14, z, { cast: false, receive: false });
    lowIx++;
    for (let r = 0; r < 2; r++) for (let c = 0; c < Math.floor(w / 2.2); c++) {
      if ((r * 3 + c) % 4 === 0) kit.box(skyline, 0.6, 0.6, 0.06, new THREE.MeshBasicMaterial({ color: new THREE.Color(2.8, 1.7, 0.75) }), x - w / 2 + 1.2 + c * 2.2, h * 0.42 + r * 1.35, z + d / 2 + 0.035, { cast: false, receive: false });
    }
  }

  // warm distant hills / headland silhouette
  const hillMat = new THREE.MeshBasicMaterial({ color: 0x6f605d, fog: true });
  const hills = new THREE.Group();
  skyline.add(hills);
  for (const [x, z, w, h] of [[-85, 154, 70, 17], [-125, 170, 90, 22], [35, 170, 120, 15]]) {
    const shape = new THREE.Shape();
    shape.moveTo(-w / 2, 0);
    const rnd = mulberry(Math.abs(x) + 40);
    for (let i = 0; i <= 16; i++) {
      const t = i / 16;
      shape.lineTo(-w / 2 + w * t, h * (0.25 + 0.75 * Math.pow(Math.sin(t * Math.PI), 0.65)) * (0.78 + rnd() * 0.22));
    }
    shape.lineTo(w / 2, 0); shape.closePath();
    const hill = new THREE.Mesh(new THREE.ShapeGeometry(shape), hillMat);
    hill.position.set(x, 0, z);
    hills.add(hill);
  }

  /* -------------------- hand-painted dusk backdrop (SCENE 06) ----------- */
  // The stock physically based Sky flares to pure white when the camera looks
  // straight into a low sun, so the balcony camera swaps it for this
  // art-directed backdrop: a deep indigo zenith, a rose/amber horizon, layered
  // cloud bars and one small veiled sun at the same bearing as the
  // shadow-casting directional light.  Predictable, soft, never blown out.
  //
  // Geometry: the sunset camera stands on balcony A and looks SOUTH-WEST
  // (bearing ≈ −46°), so the right edge of its frame points almost due west
  // (−84°) — a direction nearly PARALLEL to the old flat plane on z = 215.
  // Widening that plane in place only pushes the hard cut from x≈1210 to
  // x≈1390 on a 1600 px screen, and the top edge still cuts the sky.  So the
  // same hand-painted canvas now stands as a 560 × 260 m billboard that FACES
  // the sunset camera from 300 m, rotated to the sun's bearing (≈ −50°, i.e.
  // ~3.4° right of the frame centre, as before).  Every corner ray of the 52°
  // view lands inside the billboard (lateral −261…+217 m of ±280 m, top
  // y ≤ 155 m of 252 m), so there is no visible edge.  Texture scale is
  // unchanged (0.5 m/px): sun, cloud banks and horizon keep their size; the
  // canvas is simply 140 m taller (rows 0..280 = extended zenith) above the
  // original 240 px design, which sits unchanged in rows 280..520.
  const dusk = new THREE.Group();
  dusk.name = 'DuskBackdrop';
  dusk.visible = false;
  scene.add(dusk);
  {
    const W = 1120, H = 520, Y0 = 280, c = cv(W, H), g = c.getContext('2d');
    // extended zenith above the original design (rows 0..280)
    const topGrad = g.createLinearGradient(0, 0, 0, Y0);
    topGrad.addColorStop(0.00, '#050a18');
    topGrad.addColorStop(0.55, '#081124');
    topGrad.addColorStop(1.00, '#0b1630');
    g.fillStyle = topGrad; g.fillRect(0, 0, W, Y0);
    // original vertical gradient, shifted down into rows 280..520
    const grad = g.createLinearGradient(0, Y0, 0, H);
    grad.addColorStop(0.00, '#0b1630');
    grad.addColorStop(0.20, '#18203f');
    grad.addColorStop(0.36, '#2a2949');
    grad.addColorStop(0.48, '#442f53');
    grad.addColorStop(0.59, '#6d3b53');
    grad.addColorStop(0.68, '#9a4c50');
    grad.addColorStop(0.77, '#c96c4b');
    grad.addColorStop(0.845, '#e99352');
    grad.addColorStop(0.90, '#f9b96d');
    grad.addColorStop(0.935, '#ffd899');
    grad.addColorStop(0.958, '#e29a6f');
    grad.addColorStop(1.00, '#3b3038');
    g.fillStyle = grad; g.fillRect(0, Y0, W, 240);

    const puff = (cx, cy, rx, ry, rgb, a) => {
      g.save(); g.translate(cx, cy); g.scale(1, ry / rx);
      const rg = g.createRadialGradient(0, 0, 0, 0, 0, rx);
      rg.addColorStop(0, `rgba(${rgb},${a})`);
      rg.addColorStop(0.55, `rgba(${rgb},${a * 0.62})`);
      rg.addColorStop(1, `rgba(${rgb},0)`);
      g.fillStyle = rg; g.beginPath(); g.arc(0, 0, rx, 0, Math.PI * 2); g.fill(); g.restore();
    };

    // the whole hand-painted composition below keeps its original coordinates,
    // simply translated 280 px down the taller canvas
    g.save(); g.translate(0, Y0);

    // high, cool cirrus
    puff(240, 62, 230, 12, '134,116,164', 0.22);
    puff(660, 48, 250, 10, '112,102,152', 0.20);
    puff(900, 84, 190, 10, '154,116,148', 0.18);
    puff(430, 94, 170, 7, '196,138,138', 0.16);
    puff(80, 104, 150, 8, '172,116,130', 0.14);

    // sun halo (veiled by the cloud bars drawn afterwards)
    const sx = 560, sy = 116;
    const halo = g.createRadialGradient(sx, sy, 0, sx, sy, 230);
    halo.addColorStop(0, 'rgba(255,238,198,.92)');
    halo.addColorStop(0.07, 'rgba(255,215,156,.72)');
    halo.addColorStop(0.20, 'rgba(255,172,108,.34)');
    halo.addColorStop(0.42, 'rgba(250,132,94,.15)');
    halo.addColorStop(1, 'rgba(230,110,90,0)');
    g.save(); g.translate(sx, sy); g.scale(1, 0.68); g.translate(-sx, -sy);
    g.fillStyle = halo; g.fillRect(sx - 250, sy - 260, 500, 520); g.restore();

    const core = g.createRadialGradient(sx, sy, 0, sx, sy, 24);
    core.addColorStop(0, 'rgba(255,251,236,1)');
    core.addColorStop(0.42, 'rgba(255,240,202,.98)');
    core.addColorStop(0.72, 'rgba(255,206,138,.55)');
    core.addColorStop(1, 'rgba(255,190,120,0)');
    g.fillStyle = core; g.beginPath(); g.arc(sx, sy, 24, 0, Math.PI * 2); g.fill();

    // warm mid-level banks with lit rims
    puff(410, 148, 250, 13, '86,52,80', 0.46);
    puff(790, 152, 235, 11, '76,46,72', 0.42);
    puff(990, 170, 190, 10, '66,42,64', 0.44);
    puff(160, 164, 190, 11, '72,44,64', 0.38);
    puff(450, 139, 225, 5, '255,190,134', 0.40);
    puff(800, 143, 205, 4, '255,172,116', 0.34);
    puff(200, 155, 160, 4, '255,160,110', 0.26);

    // long bars drifting across the sun itself
    puff(560, 126, 300, 10, '82,46,70', 0.58);
    puff(560, 120, 200, 3.2, '255,208,150', 0.46);
    puff(650, 131, 170, 3.6, '255,188,128', 0.36);
    puff(470, 110, 120, 2.6, '255,214,162', 0.35);

    // low dark ridge of cloud just above the horizon
    puff(280, 207, 290, 8, '54,34,54', 0.55);
    puff(850, 203, 290, 8, '52,32,52', 0.55);
    puff(560, 216, 380, 7, '72,42,50', 0.62);
    puff(110, 196, 150, 5, '62,38,56', 0.45);

    // thin amber breath sitting on the horizon
    const haze = g.createLinearGradient(0, 190, 0, 226);
    haze.addColorStop(0, 'rgba(255,190,122,0)');
    haze.addColorStop(0.55, 'rgba(255,196,132,.22)');
    haze.addColorStop(1, 'rgba(255,206,148,0)');
    g.fillStyle = haze; g.fillRect(0, 188, W, 40);

    g.restore();

    // v3 colour calibration (reference/wall_colors): a real blue-hour dusk photo sits well
    // below the saturation of this painted plate.  Measured before: satMean 0.62 (warm refs
    // 09/11: 0.42/0.52).  Ease every pixel 10% toward its Rec.709 luma so the indigo / rose /
    // amber bars read as a photograph instead of candy; hue and luminance are preserved.
    {
      const im = g.getImageData(0, 0, W, H), d = im.data;
      for (let i = 0; i < d.length; i += 4) {
        const l = 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
        d[i] = l + (d[i] - l) * 0.90;
        d[i + 1] = l + (d[i + 1] - l) * 0.90;
        d[i + 2] = l + (d[i + 2] - l) * 0.90;
      }
      g.putImageData(im, 0, 0);
    }

    // Billboards face the sunset camera: rotation.y = π − 49.6° makes local +z
    // point back at the camera and local +x run to the camera's right.  Centre
    // (−235.41, 122, 196.84) is 300 m from the eye along bearing −49.6°; bottom
    // edge y = −8 sits under the sea horizon, top edge y = 252 is above the
    // highest corner ray (y ≈ 155).  NB: the planes are double-sided anyway.
    const mat = new THREE.MeshBasicMaterial({ map: tex(c), fog: false, toneMapped: true, depthWrite: false, side: THREE.DoubleSide });
    const RY = 2.2759;
    const back = new THREE.Mesh(new THREE.PlaneGeometry(560, 260), mat);
    back.position.set(-235.41, 122, 196.84);
    back.rotation.y = RY;
    back.renderOrder = -10;
    dusk.add(back);

    // a touch of real HDR halo so the sun softly blooms, without the wash
    const hc = cv(256, 256), hg = hc.getContext('2d');
    const hr = hg.createRadialGradient(128, 128, 0, 128, 128, 128);
    hr.addColorStop(0, 'rgba(255,224,170,.55)');
    hr.addColorStop(0.25, 'rgba(255,188,120,.24)');
    hr.addColorStop(0.6, 'rgba(255,150,96,.07)');
    hr.addColorStop(1, 'rgba(255,140,90,0)');
    hg.fillStyle = hr; hg.fillRect(0, 0, 256, 256);
    const hm = new THREE.MeshBasicMaterial({ map: tex(hc), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, fog: false, opacity: 0.9, side: THREE.DoubleSide });
    const glow = new THREE.Mesh(new THREE.PlaneGeometry(74, 74), hm);
    glow.position.set(-234.80, 54, 196.32);
    glow.rotation.y = RY;
    glow.renderOrder = -9;
    dusk.add(glow);
  }

  // a slim sailboat out on the bay for a GTA-ish silhouette
  const boat = new THREE.Group();
  boat.position.set(-62, 0.04, 78);
  vista.add(boat);
  kit.rbox(boat, 4.6, 0.5, 1.2, 0.22, new THREE.MeshStandardMaterial({ color: 0xf1e9dc, roughness: 0.5 }), 0, 0.36, 0, { segments: 4, cast: false });
  kit.cyl(boat, 0.035, 0.05, 5.1, M.frame, 0.2, 2.8, 0, { seg: 8, cast: false });
  const sailShape = new THREE.Shape();
  sailShape.moveTo(0, 0); sailShape.lineTo(0, 4.35); sailShape.lineTo(1.95, 0); sailShape.closePath();
  const sail = new THREE.Mesh(new THREE.ShapeGeometry(sailShape), new THREE.MeshStandardMaterial({ color: 0xf2e3c9, roughness: 0.85, side: THREE.DoubleSide, transparent: true, opacity: 0.88 }));
  sail.position.set(0.24, 0.72, 0);
  sail.rotation.y = 0.1;
  boat.add(sail);
  kit.blob(boat, 0, 0, 6.5, 2.6, 0.35, 0, 0.02);

  /* ------------------- ground-floor collision set (drivable) ------------ */
  // pushed straight into the shared street collider list (same {x,z,hw,hd} shape)
  const sc = (x, z, hw, hd) => streetColliders.push({ x, z, hw, hd });
  // the sorting pad itself is flat; the bins are solid
  for (const k of kinds) { const b = binHandles[k]; sc(b.x, b.z, 0.54, 0.515); }
  sc(2.06, 8.22, 0.10, 0.10);                    // sorting-point sign post
  sc(-4.72, 8.82, 0.09, 0.09);                   // pad lamp
  sc(-5.9, 5.82, 1.08, 0.38);                    // planters either side of the lobby
  sc(6.1, 5.82, 0.91, 0.38);
  sc(-8.4, 9.7, 0.22, 0.22);                     // street lamps
  sc(8.3, 9.7, 0.22, 0.22);
  sc(-9.35, 9.12, 0.24, 0.24);                   // palm trunks
  sc(9.05, 9.15, 0.24, 0.24);
  sc(-9.8, 10.42, 0.14, 0.14);                   // parking meters
  sc(5.5, 10.42, 0.14, 0.14);
  sc(-2.405, 4.42, 5.095, 0.11);                 // south facade, left of the lift tower (x -7.50..2.69)
  sc(5.85, 4.42, 1.55, 0.11);                    // south facade, right of the lift tower (x 4.30..7.40)
  sc(-7.39, 0.30, 0.11, 4.12);                   // west side wall of the lower block
  sc(7.29, 0.30, 0.11, 4.12);                    // east side wall
  sc(-0.05, -3.71, 7.45, 0.11);                  // back wall
  sc(0, 10.70, 38, 0.09);                        // kerb edge — the avenue is not for the robot

  // bin lid opening helper: 0 = shut, 1 = wide open
  function setLid(kind, t) {
    const b = binHandles[kind];
    if (b) b.lid.rotation.x = -Math.min(1, Math.max(0, t)) * 1.95;
  }

  return {
    root, lower, ground, bins, trees, vista, skyline, dusk,
    binHandles, binsX: bx, binZ: 7.51, binTopY: BIN_BASE_Y + 1.076, setLid,
    padTopY: PAD_TOP, streetColliders,
    update(dt) {},
  };
}
