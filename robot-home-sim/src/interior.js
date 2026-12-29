import * as THREE from 'three';

/* ===================================================================== *
 *  interior.js — 虹缤之都 · 缤潮户型 115m²  软装 / 家具 / 灯具 / 绿植
 *  All coordinates are apartment-local; y = 0 is the finished floor.
 *  Hard finishes (walls, doors, glazing, ceilings, floor slabs, kitchen &
 *  bath tiles) belong to world.js.  This module only adds furniture, rugs,
 *  plants, curtains, art, table-top props and the warm PointLights.
 *  Layout reference: docs/layout_115.md §2 (+ lead's clearance overrides).
 *
 *  EAST UNIT (v4): the numeric literals below are the ORIGINAL east-unit drawing (same as
 *  docs §2).  After the owner's real-home photo calibration (v4) there is NO mirror any
 *  more: world.js mounts the interior at identity (Root_EastUnit), so these coordinates
 *  are the delivered world coordinates; colliders are added in the same frame.
 * ===================================================================== */

function mulberry(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function canvasTex(w, h, draw) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return t;
}

/* --------------------------- foliage geometry ------------------------- */

function leafShapeGeo(width, length) {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.bezierCurveTo(width * 0.95, length * 0.18, width * 0.82, length * 0.76, 0, length);
  s.bezierCurveTo(-width * 0.82, length * 0.76, -width * 0.95, length * 0.18, 0, 0);
  const g = new THREE.ShapeGeometry(s, 10);
  const p = g.attributes.position;
  for (let i = 0; i < p.count; i++) p.setZ(i, Math.abs(p.getX(i)) * 0.22);
  g.computeVertexNormals();
  return g;
}
const LEAVES = {};
function leafGeo(kind, width, length) {
  const key = `${kind}:${width.toFixed(2)}:${length.toFixed(2)}`;
  if (!LEAVES[key]) LEAVES[key] = leafShapeGeo(width, length);
  return LEAVES[key];
}

function pot(kit, parent, x, z, r = 0.22, h = 0.38, mat = null, M) {
  const m = mat || M.ceramic;
  kit.cyl(parent, r * 0.88, r * 0.72, h, m, x, h / 2, z, { seg: 26, cast: true });
  kit.cyl(parent, r * 0.93, r * 0.93, 0.035, m, x, h - 0.015, z, { seg: 26, cast: false });
  kit.cyl(parent, r * 0.8, r * 0.8, 0.026, M.soil, x, h - 0.004, z, { seg: 24, cast: false });
  return h;
}

function fiddle(kit, parent, x, z, scale = 1, seed = 4, M) {
  const rnd = mulberry(seed * 23 + 1);
  const g = kit.group(parent, x, 0, z);
  const ph = pot(kit, g, 0, 0, 0.245 * scale, 0.4 * scale, M.terracotta, M);
  kit.blob(parent, x, z, 0.95 * scale, 0.95 * scale, 0.5, 0, 0.016);
  for (let i = 0; i < 4; i++) kit.sphere(g, 0.045 * scale, M.grass, (rnd() - 0.5) * 0.25 * scale, ph + 0.02, (rnd() - 0.5) * 0.25 * scale, { seg: 8, hseg: 6, sy: 0.55 });
  const stems = [[0, 0.04, 0], [0.05, 0.75, 0.02], [-0.04, 1.35, 0.06], [0.02, 1.8, 0.0]];
  for (const [sx, sy, sz] of stems) kit.cyl(g, 0.017 * scale, 0.028 * scale, sy * scale, M.stem, sx * scale, ph + sy * scale * 0.5, sz * scale, { seg: 8 });
  const geo = leafGeo('fiddle', 0.18, 0.42);
  const count = 17;
  for (let i = 0; i < count; i++) {
    const t = 0.3 + (i / count) * 0.9;
    const h = ph + t * 1.78 * scale;
    const a = i * 2.4 + rnd() * 0.6;
    const stemX = (0.07 * Math.sin(t * 3.2)) * scale;
    const leaf = new THREE.Mesh(geo, i % 4 === 0 ? M.leafLight : M.leaf);
    leaf.scale.setScalar((0.72 + rnd() * 0.42) * scale);
    leaf.position.set(stemX + Math.cos(a) * 0.025 * scale, h, Math.sin(a) * 0.025 * scale);
    leaf.rotation.y = a;
    leaf.rotation.x = -0.6 - rnd() * 0.55;
    leaf.rotation.z = (rnd() - 0.5) * 0.35;
    leaf.castShadow = true; leaf.receiveShadow = true;
    g.add(leaf);
  }
  const tip = new THREE.Mesh(leafGeo('fiddle', 0.1, 0.24), M.leafLight);
  tip.position.set(0.02 * scale, ph + 1.82 * scale, 0.02);
  tip.rotation.x = -0.25; tip.scale.setScalar(0.8 * scale); tip.castShadow = true;
  g.add(tip);
  return g;
}

function oliveTree(kit, parent, x, z, scale = 1, seed = 9, M) {
  const rnd = mulberry(seed * 17 + 3);
  const g = kit.group(parent, x, 0, z);
  const ph = pot(kit, g, 0, 0, 0.23 * scale, 0.36 * scale, M.ceramic, M);
  kit.blob(parent, x, z, 0.9 * scale, 0.9 * scale, 0.45, 0, 0.017);
  kit.tube(g, [[0, ph, 0], [0.07 * scale, ph + 0.55 * scale, 0.02], [-0.05 * scale, ph + 1.1 * scale, 0.02], [0.06 * scale, ph + 1.62 * scale, -0.02]], 0.03 * scale, M.stem, { segments: 16, radialSegments: 8 });
  for (let b = 0; b < 6; b++) {
    const a = b * 1.05 + rnd() * 0.5;
    const y = ph + (0.72 + rnd() * 0.8) * scale;
    const rr = (0.22 + rnd() * 0.26) * scale;
    const bx = Math.cos(a) * rr, bz = Math.sin(a) * rr;
    kit.tube(g, [[0.02, y - 0.15, 0], [bx * 0.55, y + 0.05, bz * 0.55], [bx, y + 0.16 + rnd() * 0.15, bz]], 0.012 * scale, M.stem, { segments: 10, radialSegments: 6 });
    const geo = leafGeo('olive', 0.055, 0.19);
    for (let i = 0; i < 13; i++) {
      const leaf = new THREE.Mesh(geo, i % 3 === 0 ? M.leafOlive : M.leafLight);
      leaf.position.set(bx + (rnd() - 0.5) * 0.33 * scale, y + (rnd() - 0.2) * 0.42 * scale, bz + (rnd() - 0.5) * 0.33 * scale);
      leaf.rotation.set(-0.3 - rnd() * 0.8, rnd() * 6.28, (rnd() - 0.5) * 0.7);
      leaf.scale.setScalar((0.7 + rnd() * 0.5) * scale);
      leaf.castShadow = true;
      g.add(leaf);
    }
  }
  return g;
}

function rubberPlant(kit, parent, x, z, scale = 1, seed = 12, M) {
  const rnd = mulberry(seed);
  const g = kit.group(parent, x, 0, z);
  const ph = pot(kit, g, 0, 0, 0.19 * scale, 0.33 * scale, M.ceramicDark, M);
  kit.blob(parent, x, z, 0.75 * scale, 0.75 * scale, 0.45, 0, 0.015);
  kit.tube(g, [[0, ph, 0], [0.03, ph + 0.55 * scale, 0.02], [-0.02, ph + 1.02 * scale, 0]], 0.018 * scale, M.stem, { segments: 12, radialSegments: 7 });
  const geo = leafGeo('rubber', 0.12, 0.28);
  for (let i = 0; i < 15; i++) {
    const y = ph + (0.32 + (i / 15) * 0.78) * scale;
    const a = i * 2.15 + rnd();
    const leaf = new THREE.Mesh(geo, i % 3 ? M.leaf : M.leafLight);
    leaf.position.set(Math.cos(a) * 0.03, y, Math.sin(a) * 0.03);
    leaf.rotation.set(-0.7 - rnd() * 0.35, a, (rnd() - 0.5) * 0.2);
    leaf.scale.setScalar((0.78 + rnd() * 0.35) * scale);
    leaf.castShadow = true;
    g.add(leaf);
  }
  return g;
}

function snakePlant(kit, parent, x, z, scale = 1, M, seed = 3) {
  const rnd = mulberry(seed);
  const g = kit.group(parent, x, 0, z);
  pot(kit, g, 0, 0, 0.16 * scale, 0.28 * scale, M.ceramicCream, M);
  const geo = leafGeo('snake', 0.055, 0.52);
  for (let i = 0; i < 11; i++) {
    const a = i * 2.18 + rnd() * 0.5, r = (0.03 + rnd() * 0.09) * scale;
    const leaf = new THREE.Mesh(geo, i % 3 === 0 ? M.leafOlive : M.leaf);
    leaf.position.set(Math.cos(a) * r, 0.27 * scale, Math.sin(a) * r);
    leaf.rotation.set((rnd() - 0.5) * 0.25, a, (rnd() - 0.5) * 0.32);
    leaf.scale.setScalar((0.65 + rnd() * 0.55) * scale);
    leaf.castShadow = true; g.add(leaf);
  }
  return g;
}

/* ----------------------------- small props ---------------------------- */

function art(kit, parent, T, tex, x, y, z, w, h, ry = 0, frameMat, M, matte = 0.014) {
  const g = kit.group(parent, x, y, z, { ry });
  const m = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.78, metalness: 0.0 });
  kit.box(g, w, h, 0.024, m, 0, 0, 0.069, { cast: false, receive: false }); // canvas sits proud of the frame face (0.0655)
  kit.box(g, w + 0.11, h + 0.11, 0.035, frameMat || M.walnut, 0, 0, 0.048, { cast: false });
  const line = new THREE.MeshBasicMaterial({ color: 0xd8c8ac });
  for (const s of [-1, 1]) {
    kit.box(g, w + 0.03, 0.012, 0.012, line, 0, s * (h / 2 + 0.025), 0.086, { cast: false, receive: false });
    kit.box(g, 0.012, h + 0.03, 0.012, line, s * (w / 2 + 0.014), 0, 0.086, { cast: false, receive: false });
  }
  return g;
}

function bookStack(kit, parent, x, y, z, n = 3, seed = 1, M, ry = 0) {
  const rnd = mulberry(seed);
  const cols = [0x8c3f2c, 0x294e50, 0xd4c4a3, 0x2f3430, 0xbb8d4e, 0xddd5c4];
  let yy = y;
  for (let i = 0; i < n; i++) {
    const w = 0.25 + rnd() * 0.1, d = 0.19 + rnd() * 0.07, t = 0.028 + rnd() * 0.028;
    const mat = new THREE.MeshStandardMaterial({ color: cols[(seed + i * 2) % cols.length], roughness: 0.8 });
    kit.rbox(parent, w, t, d, 0.006, mat, x, yy + t / 2, z, { ry: ry + (rnd() - 0.5) * 0.3, segments: 2, cast: true });
    yy += t + 0.002;
  }
  return yy;
}

function vase(kit, T, M, parent, x, y, z, size = 1, seed = 2, colorMat = null) {
  const rnd = mulberry(seed * 31);
  const m = colorMat || M.ceramic;
  kit.cyl(parent, 0.055 * size, 0.10 * size, 0.27 * size, m, x, y + 0.135 * size, z, { seg: 24 });
  kit.cyl(parent, 0.065 * size, 0.055 * size, 0.06 * size, m, x, y + 0.29 * size, z, { seg: 24 });
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * 6.28 + rnd();
    const len = (0.36 + rnd() * 0.32) * size;
    const bx = x + Math.cos(a) * (0.02 + rnd() * 0.11) * size, bz = z + Math.sin(a) * (0.02 + rnd() * 0.11) * size;
    kit.tube(parent, [[x, y + 0.3 * size, z], [x + Math.cos(a) * 0.05 * size, y + 0.3 * size + len * 0.55, z + Math.sin(a) * 0.05 * size], [bx, y + 0.3 * size + len, bz]], 0.0045 * size, i % 2 ? M.stem : M.leafOlive, { segments: 10, radialSegments: 5, cast: false });
  }
}

function pendantGlobe(kit, parent, M, x, z, topY = 2.82, drop = 0.95, r = 0.135, mat = null) {
  const y = topY - drop;
  kit.cyl(parent, 0.007, 0.007, drop - r, M.brassDark, x, (topY + y + r) / 2, z, { seg: 8, cast: false });
  kit.cyl(parent, 0.055, 0.075, 0.085, M.brass, x, topY - 0.04, z, { seg: 16, cast: false });
  kit.sphere(parent, r, mat || M.lampGlass, x, y, z, { seg: 24, hseg: 16, cast: false });
  kit.sphere(parent, r * 0.36, M.bulb, x, y, z, { seg: 14, hseg: 10, cast: false });
  kit.cyl(parent, r * 0.3, r * 0.36, 0.055, M.brass, x, y + r * 0.95, z, { seg: 16, cast: false });
}

function curtain(parent, M, x, z, w, h, ry = 0, mat = M.sheer, seg = 34, amp = 0.055, y0 = 0.04, gather = 0.34) {
  const geo = new THREE.PlaneGeometry(w, h, seg, 1);
  const p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const u = p.getX(i) / w + 0.5;
    p.setZ(i, Math.sin(u * Math.PI * 10) * amp * (gather + 0.66 * u));
    p.setY(i, p.getY(i) + Math.sin(u * Math.PI * 5) * 0.006);
  }
  geo.computeVertexNormals();
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.set(x, y0 + h / 2, z);
  mesh.rotation.y = ry;
  mesh.castShadow = false; mesh.receiveShadow = true;
  mesh.renderOrder = 3;
  parent.add(mesh);
  return mesh;
}

function curtainRod(kit, parent, x1, x2, y, z, M) {
  kit.cyl(parent, 0.017, 0.017, Math.abs(x2 - x1) + 0.2, M.brassDark, (x1 + x2) / 2, y, z, { rz: Math.PI / 2, seg: 10, cast: false });
  for (const x of [x1 - 0.1, x2 + 0.1]) kit.sphere(parent, 0.038, M.brassDark, x, y, z, { seg: 12, hseg: 8, cast: false });
}

/* --------------------------- furniture helpers ------------------------ */

// Slim floor lamp: brass stem + glowing linen drum.  Return value: { g, ly }
function floorLamp(kit, parent, M, x, z, o = {}) {
  const polH = o.poleH ?? 1.42, sr = o.sr ?? 0.205, sh = o.shadeH ?? 0.30;
  const g = kit.group(parent, x, 0, z, { ry: o.ry || 0 });
  kit.cyl(g, 0.145, 0.17, 0.028, M.brassDark, 0, 0.014, 0, { seg: 28 });
  kit.cyl(g, 0.032, 0.06, 0.055, M.brassDark, 0, 0.05, 0, { seg: 16 });
  kit.cyl(g, 0.011, 0.011, polH, M.brass, 0, 0.06 + polH / 2, 0, { seg: 10 });
  kit.cyl(g, 0.045, 0.062, 0.03, M.brass, 0, 0.06 + polH - 0.015, 0, { seg: 14 });
  const sy = 0.06 + polH + sh / 2 + 0.02;
  kit.cyl(g, sr * 0.84, sr, sh, M.lampShade, 0, sy, 0, { seg: 28, open: true, cast: false });
  kit.cyl(g, sr * 0.84, sr * 0.84, 0.012, M.brassDark, 0, sy + sh / 2, 0, { seg: 24, cast: false });
  kit.sphere(g, 0.048, M.bulb, 0, sy - 0.03, 0, { seg: 14, hseg: 10, cast: false });
  return { g, ly: sy };
}

// v4 · upholstered dining chair (photo): taupe linen barrel shell on slim tapered
// bronze legs.  Local +Z = front.  Back outer edge ≈ local z = -0.245.
function diningChair(kit, M, parent, x, z, ry) {
  const g = kit.group(parent, x, 0, z, { ry });
  g.userData.itemKind = 'diningChair';
  g.userData.itemName = '餐椅';
  g.userData.itemNameEn = 'Dining chair';
  const legMat = M.bronzeDark;
  for (const [sx, sz] of [[-0.19, -0.165], [0.19, -0.165], [-0.185, 0.185], [0.185, 0.185]]) {
    kit.cyl(g, 0.013, 0.024, 0.45, legMat, sx, 0.225, sz, { seg: 10 });
  }
  kit.rbox(g, 0.46, 0.055, 0.46, 0.024, M.taupeFabric, 0, 0.44, 0.005, { segments: 4 });
  kit.rbox(g, 0.455, 0.075, 0.45, 0.034, M.taupeFabric, 0, 0.495, 0.005, { segments: 4 });
  // curved wrap-around back shell (open cylinder segment around local -Z)
  const backGeo = new THREE.CylinderGeometry(0.235, 0.225, 0.36, 22, 1, true, Math.PI * (1 - 0.37), Math.PI * 0.74);
  const back = new THREE.Mesh(backGeo, new THREE.MeshStandardMaterial({
    map: M.taupeFabric.map, color: 0xc6bcac, roughness: 0.93, side: THREE.DoubleSide,
  }));
  back.position.set(0, 0.69, 0.0);
  back.scale.set(1.0, 1, 0.98);
  back.castShadow = true; back.receiveShadow = true;
  g.add(back);
  // soft pad on the inside of the back
  kit.rbox(g, 0.36, 0.24, 0.05, 0.024, M.taupeFabric, 0, 0.70, -0.20, { rx: -0.10, segments: 4 });
  return g;
}

// Queen bed built in a group: local -Z = headboard, +Z = foot.  w = mattress-frame width, l = total length.
function buildBed(kit, M, parent, x, z, ry, w, l, o = {}) {
  const g = kit.group(parent, x, 0, z, { ry });
  const frameMat = o.frame || M.walnut;
  const duvetMat = o.duvet || M.duvet;
  const accent = o.accent || M.fabricRust;
  const hbMat = o.headboard || M.linen;
  const hw = w / 2;
  // legs
  for (const sx of [-hw + 0.12, hw - 0.12]) for (const sz of [-l / 2 + 0.16, l / 2 - 0.16]) {
    kit.cyl(g, 0.028, 0.02, 0.13, frameMat, sx, 0.065, sz, { seg: 10 });
  }
  // base frame
  kit.rbox(g, w - 0.04, 0.20, l - 0.08, 0.035, frameMat, 0, 0.23, 0, { segments: 3 });
  // headboard (back at local z ≈ -l/2 + 0.005)
  kit.rbox(g, w + 0.06, 1.02, 0.085, 0.04, hbMat, 0, 0.60, -l / 2 + 0.05, { segments: 4 });
  // soft panel on headboard front
  kit.rbox(g, w - 0.12, 0.52, 0.045, 0.022, o.panel || hbMat, 0, 0.71, -l / 2 + 0.108, { segments: 4 });
  // mattress
  kit.rbox(g, w - 0.09, 0.22, l - 0.13, 0.065, M.bedding, 0, 0.445, 0.035, { segments: 4 });
  // duvet (lower ~62%)
  kit.rbox(g, w - 0.02, 0.115, l * 0.63, 0.05, duvetMat, 0, 0.60, l * 0.165, { segments: 4 });
  // turned-down top band
  kit.rbox(g, w - 0.035, 0.06, 0.34, 0.03, M.pillow, 0, 0.67, -l * 0.12, { segments: 4 });
  // folded throw at the foot
  kit.rbox(g, w + 0.03, 0.04, 0.40, 0.02, accent, 0, 0.665, l / 2 - 0.36, { segments: 3 });
  kit.rbox(g, w + 0.03, 0.34, 0.035, 0.016, accent, 0, 0.51, l / 2 - 0.175, { segments: 3 });
  kit.rbox(g, w + 0.005, 0.035, 0.36, 0.016, accent, 0, 0.685, l / 2 - 0.36, { segments: 3 });
  // loose pillows: one group per pillow so they can be picked up independently
  const pw = w > 1.5 ? 0.62 : 0.56;
  const pxs = w > 1.5 ? [-w * 0.25, w * 0.25] : [-w * 0.23, w * 0.23];
  for (let pi = 0; pi < pxs.length; pi++) {
    const pg = kit.group(parent, x, 0, z, { ry });
    kit.rbox(pg, pw, 0.155, 0.40, 0.07, M.pillow, pxs[pi], 0.665, -l / 2 + 0.36, { rx: 0.28, segments: 4 });
    pg.userData.itemKind = 'pillow';
    pg.userData.itemName = '白色枕头';
    pg.userData.itemNameEn = 'White bed pillow';
  }
  // decorative cushions
  {
    const cg1 = kit.group(parent, x, 0, z, { ry });
    kit.rbox(cg1, 0.44, 0.42, 0.145, 0.065, accent, -pxs[1] * 0.86, 0.80, -l / 2 + 0.50, { rx: 0.34, ry: 0.14, segments: 3 });
    cg1.userData.itemKind = 'cushion';
    cg1.userData.itemName = '装饰抱枕';
    cg1.userData.itemNameEn = 'Decorative cushion';
    const cg2 = kit.group(parent, x, 0, z, { ry });
    kit.rbox(cg2, 0.40, 0.38, 0.14, 0.06, o.accent2 || M.fabricOlive, pxs[1] * 0.86, 0.78, -l / 2 + 0.52, { rx: 0.36, ry: -0.16, segments: 3 });
    cg2.userData.itemKind = 'cushion';
    cg2.userData.itemName = '装饰抱枕';
    cg2.userData.itemNameEn = 'Decorative cushion';
  }
  return g;
}

// Table lamp for nightstands / dressers. base y = y.
function tableLamp(kit, M, parent, x, y, z, scale = 1) {
  kit.cyl(kit ? parent : parent, 0.058 * scale, 0.07 * scale, 0.02, M.brassDark, x, y + 0.01 * scale, z, { seg: 18 });
  kit.cyl(kit ? parent : parent, 0.032 * scale, 0.05 * scale, 0.14 * scale, M.ceramic, x, y + 0.09 * scale, z, { seg: 20 });
  kit.cyl(kit ? parent : parent, 0.012 * scale, 0.012 * scale, 0.10 * scale, M.brass, x, y + 0.20 * scale, z, { seg: 8, cast: false });
  kit.cyl(kit ? parent : parent, 0.11 * scale, 0.14 * scale, 0.16 * scale, M.lampShade, x, y + 0.335 * scale, z, { seg: 22, open: true, cast: false });
  kit.sphere(kit ? parent : parent, 0.034 * scale, M.bulb, x, y + 0.31 * scale, z, { seg: 12, hseg: 8, cast: false });
  return y + 0.42 * scale;
}

/* ================================ BUILD =============================== */

export function buildInterior({ apt, T, M, kit, colliders, balcony, ceilingGroup, sunDir }) {
  const root = new THREE.Group(); root.name = 'Interior'; apt.add(root);
  const balc = balcony || root;
  const ceil = ceilingGroup || root;
  const lights = [];
  const addCollider = (x, z, hw, hd) => colliders.push({ x, z, hw, hd });
  // ≤ 6 warm PointLights, no shadows (rest of the glow is emissive materials)
  const mkPoint = (color, intensity, distance, x, y, z) => {
    const l = new THREE.PointLight(color, intensity, distance, 2);
    l.position.set(x, y, z);
    l.castShadow = false;
    root.add(l);
    lights.push(l);
    return l;
  };

  /* shared little materials (created once, reused) */
  const matDarkSteel = new THREE.MeshStandardMaterial({ color: 0x4a4d4b, roughness: 0.32, metalness: 0.82 });
  const matSteel = new THREE.MeshStandardMaterial({ color: 0xb9bbba, roughness: 0.3, metalness: 0.88 });
  const matBrushed = new THREE.MeshStandardMaterial({ color: 0x8f9290, roughness: 0.42, metalness: 0.72 });
  const matRattan = new THREE.MeshStandardMaterial({ color: 0xc7a374, roughness: 0.9 });
  const matScreen = new THREE.MeshBasicMaterial({ color: 0x080b0d });
  const matTile = new THREE.MeshStandardMaterial({
    map: canvasTex(512, 256, (x, w, h) => {
      x.fillStyle = '#e9e4d9'; x.fillRect(0, 0, w, h);
      const cols = 6, rows = 4;
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
        const off = (r % 2) * (w / cols / 2);
        x.fillStyle = (r + c) % 3 === 0 ? '#f2ede2' : '#ede7da';
        x.fillRect(c * (w / cols) - off + 3, r * (h / rows) + 3, w / cols - 6, h / rows - 6);
      }
      x.strokeStyle = 'rgba(255,255,255,.35)'; x.lineWidth = 1;
      for (let r = 1; r < rows; r++) { x.beginPath(); x.moveTo(0, r * h / rows); x.lineTo(w, r * h / rows); x.stroke(); }
    }),
    roughness: 0.42,
  });
  const matLemon = new THREE.MeshStandardMaterial({ color: 0xe7bd3f, roughness: 0.62 });

  /* ============================== LIVING ============================== */

  const living = new THREE.Group(); living.name = 'Living'; root.add(living);

  // big wool rug (2.8 × 2.5), sofa front legs on it
  kit.rbox(living, 2.8, 0.016, 2.5, 0.007, M.rugLiving, 0.05, 0.011, -1.05, { segments: 2, cast: false });

  // ---------- sofa (photo): oat-leather straight sofa, back against X=1.35, facing -X ----------
  {
    const g = kit.group(living, 0.875, 0, -0.75);
    const SL = M.sofaLeather;
    for (const sx of [-0.36, 0.36]) for (const sz of [-0.86, 0.86]) kit.cyl(g, 0.020, 0.028, 0.10, M.bronzeDark, sx, 0.05, sz, { seg: 12 });
    kit.rbox(g, 0.90, 0.15, 1.96, 0.04, SL, 0, 0.175, 0, { segments: 3 });
    kit.rbox(g, 0.82, 0.12, 1.66, 0.05, SL, -0.025, 0.300, 0, { segments: 3 });
    // three deep seat cushions with piped seams
    for (const zz of [-0.535, 0, 0.535]) {
      kit.rbox(g, 0.62, 0.12, 0.525, 0.05, SL, -0.095, 0.42, zz, { segments: 4 });
      kit.rbox(g, 0.58, 0.016, 0.50, 0.007, new THREE.MeshStandardMaterial({ color: 0xb3a58e, roughness: 0.6 }), -0.095, 0.362, zz, { segments: 2, cast: false });
      // low padded back cushion
      kit.rbox(g, 0.16, 0.33, 0.505, 0.055, SL, 0.16, 0.575, zz, { rz: -0.15, segments: 4 });
    }
    // arms: low, slim, leather wrapped
    kit.rbox(g, 0.86, 0.27, 0.15, 0.06, SL, -0.005, 0.455, -0.90, { segments: 4 });
    kit.rbox(g, 0.86, 0.27, 0.15, 0.06, SL, -0.005, 0.455, 0.90, { segments: 4 });
    kit.rbox(g, 0.90, 0.016, 1.955, 0.008, M.bronzeDark, 0, 0.102, 0, { segments: 2, cast: false });
    // loose cushions (photo): white fluffy long pillow + bronze/rust velvet + beige linen.
    // Each cushion is its own group so the physics layer can pick it up and move it
    // independently instead of baking it into the (fixed) sofa body.
    const cushionDefs = [
      ['白色长绒抱枕', 'White long fluffy cushion', 0.14, 0.34, 0.56, 0.065, M.sheepskin, 0.03, 0.635, -0.54, { rz: -0.24, ry: 0.10, segments: 4 }],
      ['锈红丝绒抱枕', 'Rust velvet cushion', 0.14, 0.38, 0.38, 0.055, new THREE.MeshStandardMaterial({ map: T.fabricRust, color: 0xd9b08c, roughness: 0.86 }), 0.02, 0.63, -0.10, { rz: -0.36, ry: 0.06, segments: 4 }],
      ['米色亚麻抱枕', 'Beige linen cushion', 0.135, 0.36, 0.36, 0.05, M.linen, 0.02, 0.62, 0.36, { rz: -0.38, ry: -0.10, segments: 4 }],
    ];
    for (const [nm, en, w, h, d, r, mat, px, py, pz, opts] of cushionDefs) {
      const cg = kit.group(living, 0.875, 0, -0.75);
      kit.rbox(cg, w, h, d, r, mat, px, py, pz, opts);
      cg.userData.itemKind = 'cushion';
      cg.userData.itemName = nm;
      cg.userData.itemNameEn = en;
    }
    kit.blob(living, 0.875, -0.75, 1.42, 2.40, 0.42, 0, 0.017);
  }
  addCollider(0.875, -0.75, 0.475, 1.0); // X 0.40..1.35, Z -1.75..0.25

  // (coffee table removed: the owner's home has no coffee table; the wool rug
  // and the sofa remain. The cleared floor opens a walkable route through the
  // living room for the mobile manipulator.)

  // ---------- TV feature wall (photo): smoked luxury-stone slab, antique-bronze reveal ----------
  {
    kit.box(living, 0.028, 2.68, 2.62, M.smokedSlab, -1.822, 1.36, -1.08, { cast: false, receive: true });
    const bm = M.bronzeDark;
    kit.box(living, 0.034, 2.70, 0.022, bm, -1.818, 1.36, -2.40, { cast: false });
    kit.box(living, 0.034, 2.70, 0.022, bm, -1.818, 1.36, 0.24, { cast: false });
    kit.box(living, 0.034, 0.022, 2.64, bm, -1.818, 2.70, -1.08, { cast: false });
    kit.box(living, 0.034, 0.022, 2.64, bm, -1.818, 0.03, -1.08, { cast: false });
  }

  // ---------- low TV console + wall-mounted TV (screen faces +X), photo-styled ----------
  {
    const cx = -1.66, cz = -1.05;
    kit.blob(living, cx, cz, 0.66, 2.3, 0.4, 0, 0.018);
    for (const zz of [-1.84, -0.26]) for (const xx of [-1.81, -1.51]) kit.cyl(living, 0.016, 0.013, 0.10, M.bronzeDark, xx, 0.05, zz, { seg: 10 });
    // dark bronze plinth body with fluted dark-wood fronts
    kit.rbox(living, 0.42, 0.28, 1.98, 0.02, M.bronzeSoft, cx, 0.24, cz, { segments: 3 });
    for (let i = 0; i < 4; i++) {
      const zz = cz + (i - 1.5) * 0.47;
      kit.box(living, 0.022, 0.245, 0.44, M.flutedDark, -1.442, 0.245, zz, { cast: false });
      kit.cyl(living, 0.008, 0.008, 0.16, M.bronze, -1.428, 0.30, zz + 0.15, { seg: 8, cast: false });
    }
    // top slab in dark bronze; warm LED under-glow strip along the front edge
    kit.rbox(living, 0.46, 0.036, 2.06, 0.014, M.bronzeDark, cx, 0.44, cz, { segments: 3 });
    const ty = 0.458;
    kit.box(living, 0.012, 0.012, 1.90, new THREE.MeshBasicMaterial({ color: new THREE.Color(2.4, 1.75, 1.0), toneMapped: true }), -1.448, 0.415, cz, { cast: false, receive: false });
    // TV: slim dark-bronze panel, screen faces +X, sits proud of the stone slab
    kit.rbox(living, 0.045, 0.86, 1.50, 0.014, M.bronzeDark, -1.762, 1.20, -1.05, { segments: 3 });
    kit.plane(living, 1.43, 0.79, matScreen, -1.737, 1.20, -1.05, { ry: Math.PI / 2, rx: 0, receive: false, cast: false });
    // decor: a small dark ceramic bowl + two books at the north end, a bronze object mid
    kit.cyl(living, 0.085, 0.065, 0.075, M.ceramicDark, -1.66, ty + 0.038, -1.86, { seg: 22 });
    bookStack(kit, living, -1.65, ty, -0.52, 2, 4, M, 0.08);
    kit.cyl(living, 0.035, 0.05, 0.20, M.bronze, -1.65, ty + 0.10, -0.32, { seg: 18 });
    kit.sphere(living, 0.045, M.bronze, -1.65, ty + 0.23, -0.32, { seg: 14, hseg: 10 });
  }
  addCollider(-1.66, -1.05, 0.24, 1.04); // X -1.90..-1.42, Z -2.09..-0.01

  // ---------- north window (photo): full-width bench, sill panel, curtains, side cabinet, clock table ----------
  {
    const benchWood = new THREE.MeshStandardMaterial({ map: T.woodOak, color: 0xc9c0b1, roughness: 0.62 });
    const benchCushion = new THREE.MeshStandardMaterial({ map: T.fabricCream, color: 0xd3cabb, roughness: 0.95 });
    // greige sill panel hiding the lower glazing (photo: bench front runs wall to wall)
    kit.box(living, 5.62, 0.40, 0.06, benchWood, 1.13, 0.20, -3.40, { cast: false, receive: true });
    // bench carcass + seat cushion (top 0.47), z -3.40..-3.02
    kit.box(living, 5.66, 0.36, 0.34, benchWood, 1.15, 0.19, -3.21, { cast: true, receive: true });
    kit.rbox(living, 5.10, 0.09, 0.42, 0.035, benchCushion, 1.42, 0.425, -3.19, { segments: 4 });
    kit.box(living, 5.66, 0.03, 0.02, M.trim, 1.15, 0.015, -3.03, { cast: false });
    addCollider(1.15, -3.21, 2.83, 0.19); // X -1.68..3.98, Z -3.40..-3.02 (window bench)
    // left corner side cabinet (walnut-greige) with silver tray + silver ornament
    kit.rbox(living, 0.54, 0.50, 0.46, 0.02, benchWood, -1.57, 0.25, -3.19, { segments: 3 });
    kit.rbox(living, 0.58, 0.032, 0.50, 0.012, M.bronzeDark, -1.57, 0.512, -3.19, { segments: 2 });
    kit.cyl(living, 0.145, 0.125, 0.016, matSteel, -1.60, 0.537, -3.18, { seg: 28 });
    kit.sphere(living, 0.062, matSteel, -1.66, 0.60, -3.19, { seg: 20, hseg: 14 });
    kit.sphere(living, 0.032, matSteel, -1.50, 0.57, -3.13, { seg: 14, hseg: 10 });
    kit.cyl(living, 0.038, 0.05, 0.17, M.bronze, -1.44, 0.60, -3.24, { seg: 16 });
    // floor-length pleated curtains at both corners (ceiling cove to floor)
    curtain(living, M, -1.55, -3.30, 0.62, 2.64, 0, M.curtain, 26, 0.055, 0.03, 0.55);
    curtain(living, M, 3.74, -3.30, 0.66, 2.64, 0, M.curtain, 26, 0.06, 0.03, 0.55);
    kit.box(living, 0.70, 0.03, 0.10, M.bronzeDark, -1.55, 2.695, -3.30, { cast: false });
    kit.box(living, 0.74, 0.03, 0.10, M.bronzeDark, 3.74, 2.695, -3.30, { cast: false });
    // small bronze side table in front of the bench with a black clock (photo)
    const sx = 0.32, sz = -2.84;
    kit.blob(living, sx, sz, 0.56, 0.56, 0.36, 0, 0.017);
    for (const [dx, dz] of [[-0.18, -0.18], [0.18, -0.18], [-0.18, 0.18], [0.18, 0.18]]) kit.box(living, 0.03, 0.50, 0.03, M.bronzeSoft, sx + dx, 0.25, sz + dz, { cast: true });
    kit.rbox(living, 0.42, 0.028, 0.42, 0.012, M.bronzeDark, sx, 0.505, sz, { segments: 2 });
    kit.rbox(living, 0.38, 0.022, 0.38, 0.01, M.bronzeSoft, sx, 0.11, sz, { segments: 2 });
    kit.rbox(living, 0.18, 0.012, 0.22, 0.006, M.ceramicCream, sx - 0.06, 0.128, sz + 0.02, { ry: 0.2, segments: 2, cast: false });
    // black clock: body + face
    const clockFace = canvasTex(256, 160, (x, w, h) => {
      x.fillStyle = '#0c0c0d'; x.fillRect(0, 0, w, h);
      x.fillStyle = '#d9d4c8'; x.textAlign = 'center';
      x.font = '600 92px Bahnschrift, Arial, sans-serif'; x.fillText('10:08', w / 2, 108);
      x.fillStyle = '#8c877c'; x.font = '500 20px Arial'; x.fillText('TUE · 23°', w / 2, 142);
    });
    kit.rbox(living, 0.21, 0.125, 0.05, 0.012, M.blackMatte, sx + 0.02, 0.585, sz + 0.02, { ry: -0.18, segments: 2 });
    const face = new THREE.Mesh(new THREE.PlaneGeometry(0.185, 0.105), new THREE.MeshBasicMaterial({ map: clockFace, toneMapped: true }));
    face.position.set(sx + 0.025, 0.585, sz + 0.047);
    face.rotation.y = -0.18;
    living.add(face);
  }

  // ---------- art on the solid wall east of the sofa (faces south, dining side) ----------
  art(kit, living, T, T.art3, 2.05, 1.66, 1.325, 0.86, 0.64, Math.PI, M.walnut, M);

  // ---------- sofa-back console (photo): brushed bronze body, lamp, tray bottles, white book ----------
  {
    const cx = 0.94, cz = 0.42;
    kit.blob(living, cx, cz, 1.38, 0.46, 0.44, 0, 0.016);
    // curved-front bronze body + top slab
    kit.rbox(living, 1.24, 0.68, 0.30, 0.055, M.bronzeSoft, cx, 0.37, cz, { segments: 5 });
    kit.rbox(living, 1.28, 0.035, 0.35, 0.026, M.bronzeSoft, cx, 0.727, cz, { segments: 4 });
    kit.rbox(living, 1.16, 0.05, 0.24, 0.02, M.bronzeDark, cx, 0.03, cz, { segments: 2, cast: false });
    // inset shadow reveal on the front face
    kit.box(living, 1.10, 0.012, 0.01, M.bronzeDark, cx, 0.36, cz + 0.152, { cast: false });
    addCollider(cx, cz, 0.62, 0.165); // X 0.32..1.56, Z 0.255..0.585
    const ty = 0.744;
    // white coffee-table book at the west end ("The Hidden Facts of Fashion")
    const bookTex = canvasTex(256, 320, (x, w, h) => {
      x.fillStyle = '#f2efe8'; x.fillRect(0, 0, w, h);
      x.fillStyle = '#22211f'; x.textAlign = 'left';
      x.font = '700 34px Georgia, serif';
      x.fillText('The', 34, 100); x.fillText('Hidden', 34, 140); x.fillText('Facts', 34, 180); x.fillText('of', 34, 220); x.fillText('Fashion', 34, 260);
      x.fillStyle = '#8a8478'; x.font = '500 14px Arial'; x.fillText('A COMPLETE GUIDE', 34, 296);
    });
    kit.rbox(living, 0.30, 0.028, 0.24, 0.006, new THREE.MeshStandardMaterial({ color: 0xdad4c6, roughness: 0.75 }), 0.46, ty + 0.014, 0.42, { ry: 0.10, segments: 2 });
    const cover = new THREE.Mesh(new THREE.PlaneGeometry(0.30, 0.24), new THREE.MeshStandardMaterial({ map: bookTex, roughness: 0.62 }));
    cover.rotation.x = -Math.PI / 2; cover.rotation.z = 0.10;
    cover.position.set(0.46, ty + 0.0295, 0.42);
    living.add(cover);
    // dark walnut tray with two dark glass bottles (one with diffuser reeds)
    kit.rbox(living, 0.34, 0.018, 0.23, 0.012, M.walnut, 0.87, ty + 0.009, 0.42, { segments: 2 });
    kit.rbox(living, 0.29, 0.008, 0.18, 0.006, M.bronzeDark, 0.87, ty + 0.020, 0.42, { segments: 2, cast: false });
    const matBottle = new THREE.MeshStandardMaterial({ color: 0x1d1511, roughness: 0.14, metalness: 0.2 });
    for (const [bx, bz, bh, br] of [[0.81, 0.40, 0.155, 0.030], [0.93, 0.45, 0.125, 0.026]]) {
      kit.cyl(living, br, br + 0.004, bh, matBottle, bx, ty + 0.024 + bh / 2, bz, { seg: 18 });
      kit.cyl(living, br * 0.9, br, 0.03, M.blackMatte, bx, ty + 0.024 + bh + 0.015, bz, { seg: 16 });
      kit.cyl(living, br * 0.5, br * 0.55, 0.012, M.bronze, bx, ty + 0.024 + bh + 0.031, bz, { seg: 12, cast: false });
    }
    for (let i = 0; i < 4; i++) {
      const a = -0.32 + i * 0.21;
      kit.cyl(living, 0.0022, 0.0022, 0.24, new THREE.MeshStandardMaterial({ color: 0x2c2018, roughness: 0.8 }), 0.93 + Math.sin(a) * 0.035, ty + 0.24, 0.45 + Math.cos(a) * 0.015, { rx: Math.cos(a) * 0.20, rz: Math.sin(a) * 0.22, seg: 6, cast: false });
    }
    // white round table lamp on a black base (photo, east end): black base + white drum shade + black cap
    const lx = 1.31, lz = 0.42;
    kit.cyl(living, 0.100, 0.112, 0.028, M.blackMatte, lx, ty + 0.014, lz, { seg: 28 });
    kit.cyl(living, 0.055, 0.065, 0.060, M.blackMatte, lx, ty + 0.058, lz, { seg: 22 });
    const shadeMat = new THREE.MeshStandardMaterial({ color: 0xf6f1e8, emissive: 0xffd9a8, emissiveIntensity: 0.55, roughness: 0.85, side: THREE.DoubleSide });
    kit.cyl(living, 0.112, 0.118, 0.070, shadeMat, lx, ty + 0.120, lz, { seg: 34, open: true, cast: false });
    kit.cyl(living, 0.108, 0.108, 0.008, shadeMat, lx, ty + 0.088, lz, { seg: 34, cast: false });
    kit.cyl(living, 0.074, 0.080, 0.022, M.blackMatte, lx, ty + 0.158, lz, { seg: 26, cast: false });
    mkPoint(0xffe8d2, 1.4, 3.0, lx, ty + 0.32, lz);
  }

  /* ============================== DINING ============================== */

  const dining = new THREE.Group(); dining.name = 'Dining'; root.add(dining);

  // ---------- dining table (photo): oval calacatta top 0.82 × 1.95, top at y = 0.760,
  // centre (2.62, -0.95); big dark-bronze drum pedestal under the near (south) end ----------
  {
    const cx = 2.62, cz = -0.95, TY = 0.760;
    kit.blob(dining, cx, cz, 1.14, 2.30, 0.40, 0, 0.017);
    const calcTop = M.calacatta.clone();
    calcTop.map = T.calacatta.clone();
    calcTop.map.wrapS = calcTop.map.wrapT = THREE.RepeatWrapping;
    calcTop.map.repeat.set(0.72, 0.72);
    calcTop.map.needsUpdate = true;
    const R = 0.405, HL = 0.965, HS = HL - R;
    const sh = new THREE.Shape();
    sh.moveTo(R, HS);
    sh.absarc(0, HS, R, 0, Math.PI, false);
    sh.lineTo(-R, -HS);
    sh.absarc(0, -HS, R, Math.PI, Math.PI * 2, false);
    sh.closePath();
    const topGeo = new THREE.ExtrudeGeometry(sh, { depth: 0.032, bevelEnabled: true, bevelThickness: 0.014, bevelSize: 0.012, bevelSegments: 4, curveSegments: 26 });
    const topMesh = new THREE.Mesh(topGeo, calcTop);
    topMesh.rotation.x = -Math.PI / 2;
    topMesh.position.set(cx, TY - 0.046, cz); // bottom ≈ 0.700, top = 0.760
    topMesh.castShadow = true; topMesh.receiveShadow = true;
    dining.add(topMesh);
    // big bronze drum pedestal under the near end (signature of the real table)
    kit.cyl(dining, 0.325, 0.325, 0.70, M.drumBronze, cx, 0.35, -0.36, { seg: 46 });
    kit.cyl(dining, 0.34, 0.34, 0.02, M.bronzeDark, cx, 0.012, -0.36, { seg: 44, cast: false });
    kit.cyl(dining, 0.305, 0.295, 0.035, M.bronzeDark, cx, 0.682, -0.36, { seg: 40, cast: false });
    // vertical brushed seams on the drum
    for (let i = 0; i < 4; i++) {
      const a = i * Math.PI / 2 + 0.4;
      kit.box(dining, 0.012, 0.66, 0.012, M.bronze, cx + Math.cos(a) * 0.327, 0.35, -0.36 + Math.sin(a) * 0.327, { cast: false });
    }
    // slim bronze column under the far (north) end
    kit.cyl(dining, 0.12, 0.155, 0.70, M.drumBronze, cx, 0.35, -1.60, { seg: 30 });
    kit.cyl(dining, 0.19, 0.19, 0.025, M.bronzeDark, cx, 0.012, -1.60, { seg: 30, cast: false });
    kit.cyl(dining, 0.25, 0.21, 0.03, M.bronzeDark, cx, 0.682, -1.60, { seg: 30, cast: false });

    // --- table setting (photo): dark charger plates, pale dinner plates, folded dark napkins,
    // cutlery, stemmed wine glasses, two taper candles, tall flower vase, mirror-silver egg ---
    const matCharger = new THREE.MeshStandardMaterial({ color: 0x2b2623, roughness: 0.32, metalness: 0.15 });
    const matPlate = new THREE.MeshStandardMaterial({ color: 0xe6e0d4, roughness: 0.35 });
    const matNapkin = new THREE.MeshStandardMaterial({ color: 0x3d352e, roughness: 0.9 });
    const matCut = new THREE.MeshStandardMaterial({ color: 0xbfb9ad, roughness: 0.25, metalness: 0.85 });
    const stemGlass = (gx, gz) => {
      kit.cyl(dining, 0.028, 0.030, 0.006, M.glassWine, gx, TY + 0.003, gz, { seg: 16, cast: false });
      kit.cyl(dining, 0.005, 0.005, 0.075, M.glassWine, gx, TY + 0.044, gz, { seg: 8, cast: false });
      const b = kit.sphere(dining, 0.036, M.glassWine, gx, TY + 0.118, gz, { seg: 16, hseg: 12, cast: false });
      b.scale.y = 1.35;
    };
    for (const side of [-1, 1]) {
      const px = cx + side * 0.265;
      for (const pz of [-1.60, -0.95, -0.30]) {
        kit.cyl(dining, 0.105, 0.112, 0.010, matCharger, px, TY + 0.005, pz, { seg: 28, cast: false });
        kit.cyl(dining, 0.078, 0.086, 0.012, matPlate, px, TY + 0.016, pz, { seg: 26, cast: false });
        kit.rbox(dining, 0.10, 0.012, 0.058, 0.006, matNapkin, px - side * 0.03, TY + 0.028, pz, { ry: 0.12, segments: 2, cast: false });
        for (const dz of [-0.135, 0.135]) kit.box(dining, 0.011, 0.004, 0.16, matCut, px + side * 0.095, TY + 0.004, pz + dz, { cast: false });
        if (pz !== -0.30) stemGlass(px - side * 0.085, pz + 0.115);
      }
    }
    stemGlass(cx - 0.09, -0.52);
    stemGlass(cx + 0.10, -0.62);
    // two taper candles in brass holders
    for (const [cxx, czz] of [[2.62, -1.42], [2.565, -1.27]]) {
      kit.cyl(dining, 0.030, 0.036, 0.016, M.brass, cxx, TY + 0.008, czz, { seg: 18, cast: false });
      kit.cyl(dining, 0.014, 0.020, 0.045, M.brass, cxx, TY + 0.040, czz, { seg: 14, cast: false });
      kit.cyl(dining, 0.0105, 0.0115, 0.235, new THREE.MeshStandardMaterial({ color: 0xefe8da, roughness: 0.72 }), cxx, TY + 0.175, czz, { seg: 14 });
    }
    // tall dark vase with rust / peach / cream flowers at the far end
    {
      const vx = 2.74, vz = -1.66;
      kit.cyl(dining, 0.042, 0.058, 0.30, M.ceramicDark, vx, TY + 0.15, vz, { seg: 22 });
      kit.cyl(dining, 0.052, 0.042, 0.07, M.ceramicDark, vx, TY + 0.33, vz, { seg: 20 });
      const rnd = mulberry(509);
      const cols = [0xb35a36, 0xc9825a, 0xe6dac4, 0xa64c2e, 0xd8bd9c, 0x8f452a, 0xece2d0];
      for (let i = 0; i < 18; i++) {
        const a = i * 2.4 + rnd(), rr = 0.03 + rnd() * 0.14, hh = 0.10 + rnd() * 0.22;
        kit.sphere(dining, 0.032 + rnd() * 0.022, new THREE.MeshStandardMaterial({ color: cols[i % cols.length], roughness: 0.86 }), vx + Math.cos(a) * rr, TY + 0.38 + hh, vz + Math.sin(a) * rr * 0.8, { seg: 12, hseg: 9 });
      }
      for (let i = 0; i < 8; i++) {
        const a = i * 1.05 + 0.3;
        kit.sphere(dining, 0.048, M.leafOlive, vx + Math.cos(a) * 0.16, TY + 0.44 + (i % 3) * 0.04, vz + Math.sin(a) * 0.13, { seg: 10, hseg: 7, sy: 0.35, sz: 0.72, ry: a });
      }
      for (let i = 0; i < 4; i++) {
        const a = i * 1.6 + 0.5;
        kit.tube(dining, [[vx, TY + 0.34, vz], [vx + Math.cos(a) * 0.10, TY + 0.50, vz + Math.sin(a) * 0.08], [vx + Math.cos(a) * 0.19, TY + 0.62 + (i % 2) * 0.05, vz + Math.sin(a) * 0.15]], 0.004, M.stem, { segments: 10, radialSegments: 5, cast: false });
      }
    }
    // mirror-polished silver egg sculpture near the south end (photo)
    kit.sphere(dining, 0.115, new THREE.MeshStandardMaterial({ color: 0xe3e4e4, roughness: 0.06, metalness: 1.0, envMapIntensity: 1.5 }), 2.82, TY + 0.158, -0.42, { seg: 28, hseg: 22, sy: 1.38 });
    // small dark stoneware bowl
    kit.cyl(dining, 0.075, 0.055, 0.055, M.ceramicDark, 2.50, TY + 0.028, -1.06, { seg: 22 });
  }
  addCollider(2.62, -0.95, 0.41, 0.975); // X 2.21..3.03, Z -1.925..0.025

  // ---------- six dining chairs ----------
  // The chairs are physics items (not static colliders), so the robot cannot
  // drive through them. They are tucked 0.115 m under the table top, which
  // leaves the walkway between sofa (X=1.35) and west chair backs (X≈2.18)
  // wide enough for the 0.66 m robot footprint while still looking natural.
  {
    const zs = [-1.62, -0.95, -0.28];
    for (let i = 0; i < 3; i++) {
      // The south-west chair (z=-0.28) sits beside the sofa-back console. A
      // 3 cm shift east widens the diagonal gap between the console corner
      // (1.56, 0.585) and this chair's blocker so the 0.66 m robot footprint
      // can pass between the living room and the corridor at z≈0.3.
      diningChair(kit, M, dining, 2.410 + (i === 1 ? 0.012 : 0) + (i === 2 ? 0.03 : 0), zs[i], Math.PI / 2 + (i - 1) * 0.035);
      diningChair(kit, M, dining, 3.053 + (i === 1 ? 0.014 : 0), zs[i], -Math.PI / 2 + (i - 1) * 0.03);
    }
  }

  // ---------- linear tube pendant over the table (photo): brass ceiling rose, two fine
  // suspension wires, slim horizontal warm-white tube with brass end caps, along Z ----------
  {
    const px = 2.62, pz1 = -1.72, pz2 = -0.20, py = 1.985;
    const tubeMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(3.6, 3.05, 2.30), toneMapped: true, fog: false });
    const pzC = (pz1 + pz2) / 2, len = pz2 - pz1;
    kit.cyl(dining, 0.023, 0.023, len - 0.08, tubeMat, px, py, pzC, { rx: Math.PI / 2, seg: 18, cast: false });
    // slim brass wing / spine along the top of the tube
    kit.box(dining, 0.016, 0.012, len, M.brass, px, py + 0.028, pzC, { cast: false });
    for (const ez of [pz1 + 0.025, pz2 - 0.025]) kit.cyl(dining, 0.029, 0.029, 0.06, M.brass, px, py, ez, { rx: Math.PI / 2, seg: 18, cast: false });
    // ceiling rose + suspension wires
    kit.cyl(dining, 0.070, 0.078, 0.030, M.brass, px, 2.800, pz2, { seg: 24, cast: false });
    kit.cyl(dining, 0.055, 0.065, 0.024, M.brass, px, 2.800, pz1, { seg: 20, cast: false });
    for (const wz of [pz1, pz2 - 0.02]) kit.cyl(dining, 0.0035, 0.0035, 2.80 - py - 0.02, M.brassDark, px, (2.80 + py + 0.02) / 2, wz, { seg: 6, cast: false });
    mkPoint(0xfff0dc, 3.4, 5.6, px, 1.90, -0.95);
  }

  // ---------- sideboard against the east wall (X 3.78..4.13), Z 0.45..1.35 ----------
  {
    const cx = 3.955, cz = 0.90;
    kit.blob(dining, cx, cz, 0.6, 1.06, 0.38, 0, 0.018);
    for (const zz of [0.52, 1.28]) for (const xx of [3.85, 4.07]) kit.cyl(dining, 0.02, 0.015, 0.14, M.brassDark, xx, 0.07, zz, { seg: 10 });
    kit.rbox(dining, 0.34, 0.62, 0.90, 0.02, M.walnut, cx, 0.45, cz, { segments: 3 });
    kit.rbox(dining, 0.39, 0.04, 0.94, 0.015, M.oak, cx - 0.005, 0.78, cz, { segments: 3 });
    // fluted doors on the -X face
    for (let i = 0; i < 3; i++) {
      const zz = cz + (i - 1) * 0.293;
      kit.box(dining, 0.022, 0.54, 0.275, M.fluted, 3.782, 0.46, zz, { cast: false });
      kit.rbox(dining, 0.022, 0.55, 0.284, 0.008, M.walnut, 3.784, 0.46, zz, { segments: 2, cast: false });
      kit.cyl(dining, 0.010, 0.010, 0.14, M.brass, 3.762, 0.52, zz + 0.09, { seg: 8, cast: false });
    }
    const ty = 0.80;
    // coffee machine
    kit.rbox(dining, 0.20, 0.27, 0.24, 0.025, matDarkSteel, 3.99, ty + 0.135, 1.15, { segments: 3 });
    kit.rbox(dining, 0.15, 0.04, 0.16, 0.012, M.brassDark, 3.985, ty + 0.03, 1.08, { segments: 2, cast: false });
    kit.cyl(dining, 0.03, 0.03, 0.05, matSteel, 3.985, ty + 0.26, 1.10, { seg: 12 });
    kit.cyl(dining, 0.038, 0.032, 0.07, M.ceramicCream, 3.90, ty + 0.035, 1.07, { seg: 16 });
    // two stoneware jars
    kit.cyl(dining, 0.055, 0.065, 0.20, M.ceramicCream, 4.02, ty + 0.10, 0.79, { seg: 20 });
    kit.cyl(dining, 0.058, 0.058, 0.025, M.walnut, 4.02, ty + 0.205, 0.79, { seg: 20, cast: false });
    kit.cyl(dining, 0.048, 0.058, 0.15, M.ceramicDark, 4.03, ty + 0.075, 0.67, { seg: 20 });
    kit.sphere(dining, 0.026, M.walnut, 4.03, ty + 0.165, 0.67, { seg: 12, hseg: 8 });
    // small brass tray with two cups
    kit.rbox(dining, 0.24, 0.016, 0.17, 0.02, M.brass, 3.915, ty + 0.008, 0.955, { segments: 2, cast: false });
    for (const dz of [-0.035, 0.045]) kit.cyl(dining, 0.032, 0.027, 0.055, M.ceramicCream, 3.92, ty + 0.045, 0.955 + dz, { seg: 16 });
    // little bud vase
    vase(kit, T, M, dining, 3.98, ty, 0.55, 0.42, 8, M.terracotta);
  }
  addCollider(3.955, 0.90, 0.185, 0.455); // X 3.77..4.14, Z 0.445..1.355
  art(kit, dining, T, T.art2, 4.132, 1.68, 0.90, 0.58, 0.76, -Math.PI / 2, M.brassDark, M);

  // (v4) the NE corner by the glazing is now the pleated curtain + window bench, as in the
  // real photo — the old fiddle-leaf fig here was removed.

  /* =============================== KITCHEN ============================== */

  const kitchen = new THREE.Group(); kitchen.name = 'Kitchen'; root.add(kitchen);
  const CT = 0.90; // counter top surface

  // anti-fatigue runner in front of the sink (flat, no collider)
  kit.rbox(kitchen, 0.62, 0.012, 0.92, 0.005, M.rugRunner, 4.64, 0.009, -2.42, { segments: 2, cast: false });

  // ---------- north run: X 4.30..5.82, Z -3.44..-2.84 (collider per lead) ----------
  {
    const x0 = 4.30, x1 = 5.82, xc = (x0 + x1) / 2;
    // toe kick + carcass + worktop
    kit.box(kitchen, x1 - x0, 0.10, 0.52, M.black, xc, 0.05, -3.16, { cast: false });
    kit.rbox(kitchen, x1 - x0, 0.752, 0.59, 0.012, M.cabinet, xc, 0.477, -3.145, { segments: 2, cast: true });
    kit.rbox(kitchen, x1 - x0 + 0.03, 0.045, 0.62, 0.012, M.counterDark, xc, CT - 0.0225, -3.13, { segments: 3, cast: true });
    // black stone backsplash (thin slab on the wall, under the shelf/hood)
    kit.box(kitchen, x1 - x0, 0.64, 0.018, M.splashDark, xc, 1.23, -3.39, { cast: false });
    // fronts (facing +Z at z = -2.845)
    const fz = -2.842;
    const door = (dx, w, hy = 0.48, hh = 0.68) => {
      kit.rbox(kitchen, w, hh, 0.028, 0.008, M.cabinet, dx, hy, fz, { segments: 2, cast: false });
      kit.rbox(kitchen, w - 0.05, hh - 0.07, 0.012, 0.004, M.cabinetEdge, dx, hy, fz + 0.012, { segments: 2, cast: false });
    };
    // sink pair 4.31..4.95
    door(4.468, 0.31); door(4.782, 0.31);
    kit.cyl(kitchen, 0.009, 0.009, 0.16, M.brass, 4.468, 0.68, fz + 0.035, { seg: 8, cast: false });
    kit.cyl(kitchen, 0.009, 0.009, 0.16, M.brass, 4.782, 0.68, fz + 0.035, { seg: 8, cast: false });
    // pull-out 4.96..5.09
    kit.rbox(kitchen, 0.125, 0.66, 0.028, 0.008, M.cabinet, 5.025, 0.48, fz, { segments: 2, cast: false });
    kit.cyl(kitchen, 0.009, 0.009, 0.20, M.brass, 5.025, 0.56, fz + 0.035, { seg: 8, cast: false });
    // drawer stack 5.10..5.65 (under the hob)
    for (const [hy, hh] of [[0.205, 0.15], [0.39, 0.20], [0.685, 0.37]]) {
      kit.rbox(kitchen, 0.53, hh, 0.028, 0.008, M.cabinet, 5.375, hy, fz, { segments: 2, cast: false });
      kit.cyl(kitchen, 0.009, 0.009, 0.24, M.brass, 5.375, hy + hh * 0.18, fz + 0.035, { rz: Math.PI / 2, seg: 8, cast: false });
    }
    // narrow door 5.66..5.81
    door(5.735, 0.14);
    kit.cyl(kitchen, 0.009, 0.009, 0.14, M.brass, 5.735, 0.70, fz + 0.035, { seg: 8, cast: false });

    // undermount sink (X 4.34..4.90, Z -3.33..-2.95)
    kit.rbox(kitchen, 0.58, 0.014, 0.40, 0.03, matSteel, 4.62, CT - 0.004, -3.14, { segments: 3, cast: false });
    kit.rbox(kitchen, 0.52, 0.012, 0.34, 0.025, matDarkSteel, 4.62, CT + 0.001, -3.14, { segments: 3, cast: false });
    kit.rbox(kitchen, 0.46, 0.006, 0.28, 0.018, new THREE.MeshStandardMaterial({ color: 0x2c2e2c, roughness: 0.25, metalness: 0.7 }), 4.62, CT + 0.006, -3.14, { segments: 3, cast: false });
    kit.cyl(kitchen, 0.032, 0.032, 0.006, matSteel, 4.62, CT + 0.011, -3.14, { seg: 18, cast: false });
    // gooseneck brass tap + lever
    kit.cyl(kitchen, 0.022, 0.028, 0.10, M.brass, 4.62, CT + 0.05, -3.36, { seg: 16 });
    kit.tube(kitchen, [[4.62, CT + 0.09, -3.36], [4.62, CT + 0.28, -3.36], [4.62, CT + 0.40, -3.32], [4.62, CT + 0.44, -3.23], [4.62, CT + 0.41, -3.13], [4.62, CT + 0.33, -3.08]], 0.017, M.brass, { segments: 28, radialSegments: 10 });
    kit.cyl(kitchen, 0.008, 0.008, 0.11, M.brass, 4.73, CT + 0.095, -3.36, { rz: 0.9, seg: 8, cast: false });
    // soap bottle + sponge on a little tray left of the sink
    kit.cyl(kitchen, 0.031, 0.036, 0.17, M.ceramicDark, 4.345, CT + 0.085, -3.35, { seg: 16 });
    kit.cyl(kitchen, 0.011, 0.011, 0.07, M.brass, 4.345, CT + 0.20, -3.35, { seg: 8, cast: false });
    kit.rbox(kitchen, 0.15, 0.014, 0.20, 0.02, M.ceramicCream, 4.975, CT + 0.007, -3.12, { segments: 2, cast: false });
    kit.rbox(kitchen, 0.10, 0.03, 0.065, 0.015, new THREE.MeshStandardMaterial({ color: 0xd9c14a, roughness: 0.9 }), 4.975, CT + 0.028, -3.16, { segments: 2, cast: false });
    kit.rbox(kitchen, 0.085, 0.02, 0.11, 0.012, new THREE.MeshStandardMaterial({ color: 0x7e9a7a, roughness: 0.95 }), 4.975, CT + 0.024, -3.07, { segments: 2, cast: false });

    // induction hob: black glass 0.58 × 0.46 centred X 5.38, Z -3.10
    kit.rbox(kitchen, 0.58, 0.012, 0.46, 0.02, new THREE.MeshStandardMaterial({ color: 0x0d0f10, roughness: 0.16, metalness: 0.4 }), 5.38, CT + 0.006, -3.10, { segments: 2, cast: false });
    for (const [hx, hz, hr] of [[5.245, -3.20, 0.085], [5.49, -3.20, 0.10], [5.245, -3.0, 0.10], [5.49, -3.0, 0.075]]) {
      kit.ring(kitchen, hr, hr + 0.012, new THREE.MeshBasicMaterial({ color: 0x7a6a58 }), hx, CT + 0.0135, hz, { seg: 28 });
    }
    // pot on the front-left ring + handle
    kit.cyl(kitchen, 0.098, 0.09, 0.105, matDarkSteel, 5.245, CT + 0.065, -3.20, { seg: 26 });
    kit.cyl(kitchen, 0.10, 0.10, 0.012, matDarkSteel, 5.245, CT + 0.125, -3.20, { seg: 26, cast: false });
    kit.sphere(kitchen, 0.025, M.black, 5.245, CT + 0.145, -3.20, { seg: 12, hseg: 8 });
    kit.rbox(kitchen, 0.19, 0.022, 0.03, 0.012, M.black, 5.245, CT + 0.112, -3.315, { segments: 2, cast: false });
    // frying pan on the back-right ring
    kit.cyl(kitchen, 0.115, 0.105, 0.035, M.black, 5.49, CT + 0.032, -3.20, { seg: 26 });
    kit.cyl(kitchen, 0.105, 0.105, 0.008, matDarkSteel, 5.49, CT + 0.048, -3.20, { seg: 26, cast: false });
    kit.cyl(kitchen, 0.011, 0.014, 0.23, M.black, 5.49, CT + 0.058, -3.375, { rx: 1.25, seg: 8, cast: false });
    // utensil crock at the right end
    kit.cyl(kitchen, 0.052, 0.047, 0.15, M.ceramicCream, 5.745, CT + 0.075, -3.24, { seg: 20 });
    for (const [ui, [a, l]] of [[-0.28, 0.24], [0.05, 0.27], [0.33, 0.22]].entries()) {
      kit.cyl(kitchen, 0.006, 0.007, l, ui % 2 ? M.oak : M.walnut, 5.745 + Math.sin(a) * 0.03, CT + 0.10 + l * 0.45, -3.24 + Math.cos(a) * 0.02, { rz: a, seg: 8, cast: false });
    }

    // upper cabinet (left of hood): X 4.34..5.04, y 1.55..2.26, Z -3.40..-3.06
    kit.rbox(kitchen, 0.70, 0.72, 0.34, 0.012, M.cabinetCream, 4.69, 1.905, -3.23, { segments: 2, cast: true });
    for (const dx of [-0.175, 0.175]) {
      kit.rbox(kitchen, 0.33, 0.67, 0.024, 0.008, M.cabinetCream, 4.69 + dx, 1.905, -3.055, { segments: 2, cast: false });
      kit.rbox(kitchen, 0.29, 0.60, 0.012, 0.004, M.oak, 4.69 + dx, 1.905, -3.041, { segments: 2, cast: false });
    }
    kit.cyl(kitchen, 0.009, 0.009, 0.12, M.brass, 4.635, 1.72, -3.03, { seg: 8, cast: false });
    kit.cyl(kitchen, 0.009, 0.009, 0.12, M.brass, 4.745, 1.72, -3.03, { seg: 8, cast: false });
    kit.box(kitchen, 0.64, 0.014, 0.035, M.led, 4.69, 1.542, -3.08, { cast: false });

    // range hood over the hob (X 5.38)
    kit.rbox(kitchen, 0.62, 0.10, 0.46, 0.03, matSteel, 5.38, 1.68, -3.15, { segments: 3 });
    kit.rbox(kitchen, 0.66, 0.035, 0.48, 0.015, matSteel, 5.38, 1.745, -3.15, { segments: 2 });
    kit.box(kitchen, 0.30, 0.80, 0.24, matSteel, 5.38, 2.16, -3.27, { cast: false });
    kit.box(kitchen, 0.46, 0.012, 0.035, M.led, 5.38, 1.628, -3.05, { cast: false });
    kit.rbox(kitchen, 0.09, 0.022, 0.03, 0.008, M.black, 5.66, 1.63, -2.945, { segments: 2, cast: false });
    // a small shelf with jars on the right of the hood, above the fridge-adjacent wall
    kit.rbox(kitchen, 0.10, 0.026, 0.36, 0.008, M.oak, 5.76, 1.52, -2.98, { segments: 2, cast: false });
    // (kept minimal: full-height fridge occupies X 5.78..6.36)
  }
  addCollider(5.06, -3.14, 0.76, 0.30); // X 4.30..5.82, Z -3.44..-2.84
  // Kitchen west partition wall (the thin return wall between the hall and the
  // north cabinet run, X 4.30..4.32, Z -3.19..-2.16). It is only 2 cm thick,
  // so the generic static-footprint filter skipped it and the chassis/arm
  // could clip the wall edge when approaching the kitchen from the north.
  addCollider(4.31, -2.80, 0.035, 0.64); // X 4.275..4.345, Z -3.44..-2.16

  // ---------- east run: X 5.78..6.36, Z -2.84..-1.06 ----------
  {
    const z0 = -2.84, z1 = -1.06, zc = (z0 + z1) / 2;
    kit.box(kitchen, 0.46, 0.10, z1 - z0, M.black, 6.12, 0.05, zc, { cast: false });
    kit.rbox(kitchen, 0.50, 0.752, z1 - z0, 0.012, M.cabinet, 6.09, 0.477, zc, { segments: 2, cast: true });
    kit.rbox(kitchen, 0.48, 0.045, z1 - z0 + 0.02, 0.012, M.counterDark, 6.10, CT - 0.0225, zc, { segments: 3, cast: true }); // X 5.86..6.34
    kit.rbox(kitchen, 0.078, 0.045, z1 - z0 + 0.02, 0.012, M.counterDark, 5.825, CT - 0.0225, zc, { segments: 2, cast: true }); // front lip to 5.786
    const fx = 5.838;
    // door 1 & 2 (Z -2.80..-2.47, -2.46..-2.14), door 3 (-2.11..-1.55), drawers (-1.52..-1.10)
    for (const [dz, dw] of [[-2.635, 0.325], [-2.30, 0.325], [-1.83, 0.56]]) {
      kit.rbox(kitchen, 0.028, 0.68, dw, 0.008, M.cabinet, fx, 0.48, dz, { segments: 2, cast: false });
      kit.rbox(kitchen, 0.012, 0.61, dw - 0.05, 0.004, M.cabinetEdge, fx - 0.012, 0.48, dz, { segments: 2, cast: false });
    }
    for (const dz of [-2.50, -2.40, -1.72]) kit.cyl(kitchen, 0.009, 0.009, 0.16, M.brass, fx - 0.04, 0.68, dz, { seg: 8, cast: false });
    for (const [hy, hh] of [[0.205, 0.15], [0.395, 0.20], [0.685, 0.36]]) {
      kit.rbox(kitchen, 0.028, hh, 0.40, 0.008, M.cabinet, fx, hy, -1.31, { segments: 2, cast: false });
      kit.cyl(kitchen, 0.009, 0.009, 0.22, M.brass, fx - 0.04, hy + hh * 0.16, -1.31, { rz: Math.PI / 2, seg: 8, cast: false });
    }
    // tile splash south of the window (Z -1.96..-1.08)
    kit.box(kitchen, 0.018, 0.62, 0.88, M.splashDark, 6.322, 1.22, -1.52, { cast: false });
    // upper cabinet on the east wall south of the window: X 5.99..6.34, Z -1.94..-1.14
    kit.rbox(kitchen, 0.34, 0.72, 0.80, 0.012, M.cabinetCream, 6.165, 1.905, -1.54, { segments: 2, cast: true });
    for (const dz of [-1.735, -1.345]) {
      kit.rbox(kitchen, 0.024, 0.67, 0.375, 0.008, M.cabinetCream, 5.99, 1.905, dz, { segments: 2, cast: false });
      kit.rbox(kitchen, 0.012, 0.60, 0.33, 0.004, M.oak, 5.978, 1.905, dz, { segments: 2, cast: false });
    }
    for (const dz of [-1.645, -1.435]) kit.cyl(kitchen, 0.009, 0.009, 0.12, M.brass, 5.955, 1.72, dz, { seg: 8, cast: false });
    kit.box(kitchen, 0.035, 0.014, 0.72, M.led, 5.995, 1.542, -1.54, { cast: false });

    // counter-top props (east run)
    // tray with kettle + cups (by the window)
    kit.rbox(kitchen, 0.30, 0.016, 0.42, 0.02, M.walnut, 6.06, CT + 0.008, -2.55, { segments: 2, cast: false });
    kit.cyl(kitchen, 0.068, 0.082, 0.13, matSteel, 6.06, CT + 0.085, -2.62, { seg: 24 });
    kit.cyl(kitchen, 0.05, 0.068, 0.03, M.black, 6.06, CT + 0.165, -2.62, { seg: 20 });
    kit.sphere(kitchen, 0.018, M.black, 6.06, CT + 0.19, -2.62, { seg: 10, hseg: 6 });
    kit.tube(kitchen, [[6.06, CT + 0.10, -2.56], [6.10, CT + 0.13, -2.50], [6.11, CT + 0.145, -2.46]], 0.013, matSteel, { segments: 10, radialSegments: 8 });
    kit.tube(kitchen, [[6.01, CT + 0.10, -2.685], [5.985, CT + 0.145, -2.69], [6.005, CT + 0.175, -2.67], [6.03, CT + 0.16, -2.655]], 0.010, M.black, { segments: 12, radialSegments: 8 });
    for (const dz of [-2.45, -2.37]) {
      kit.cyl(kitchen, 0.036, 0.028, 0.06, M.ceramicCream, 6.07, CT + 0.038, dz, { seg: 16 });
      kit.cyl(kitchen, 0.030, 0.030, 0.006, new THREE.MeshStandardMaterial({ color: 0x5b3a24, roughness: 0.6 }), 6.07, CT + 0.068, dz, { seg: 14, cast: false });
    }
    // two stoneware canisters + a stack of bowls
    kit.cyl(kitchen, 0.058, 0.068, 0.20, M.ceramicCream, 6.20, CT + 0.10, -2.25, { seg: 20 });
    kit.cyl(kitchen, 0.06, 0.06, 0.026, M.walnut, 6.20, CT + 0.212, -2.25, { seg: 20, cast: false });
    kit.cyl(kitchen, 0.05, 0.06, 0.145, M.ceramicDark, 6.20, CT + 0.073, -2.12, { seg: 20 });
    // fruit bowl
    kit.cyl(kitchen, 0.115, 0.072, 0.06, M.ceramic, 6.02, CT + 0.03, -2.20, { seg: 26 });
    for (let i = 0; i < 5; i++) {
      const a = i * 1.3;
      kit.sphere(kitchen, 0.036, matLemon, 6.02 + Math.cos(a) * 0.05, CT + 0.075 + (i % 2) * 0.022, -2.20 + Math.sin(a) * 0.045, { seg: 12, hseg: 9 });
    }
    // cutting board + folded tea towel
    kit.rbox(kitchen, 0.24, 0.022, 0.36, 0.018, M.oak, 6.20, CT + 0.011, -1.80, { ry: 0.12, segments: 2, cast: false });
    kit.rbox(kitchen, 0.20, 0.012, 0.26, 0.008, M.linen, 5.98, CT + 0.006, -1.50, { ry: -0.08, segments: 2, cast: false });
    // bud vase with dried stems (near the south end)
    vase(kit, T, M, kitchen, 6.22, CT, -1.24, 0.40, 14, M.ceramicCream);
  }
  addCollider(6.07, -1.95, 0.29, 0.90); // X 5.78..6.36, Z -2.85..-1.05

  // ---------- tall appliance tower (photo, previously the fridge): dark cabinet with a
  // stacked black-glass built-in oven + coffee machine on the +Z face ----------
  {
    const fx = 6.07, fz = -3.14;
    const matGlassBlack = new THREE.MeshStandardMaterial({ color: 0x0a0a0b, roughness: 0.08, metalness: 0.45, envMapIntensity: 1.3 });
    kit.box(kitchen, 0.60, 0.09, 0.58, M.black, fx, 0.045, fz, { cast: false });
    kit.rbox(kitchen, 0.57, 1.79, 0.59, 0.02, M.cabinet, fx, 0.975, fz, { segments: 3, cast: true });
    const fz2 = fz + 0.300;
    // upper oven
    kit.rbox(kitchen, 0.50, 0.52, 0.03, 0.012, matGlassBlack, fx, 1.335, fz2, { segments: 3, cast: false });
    kit.cyl(kitchen, 0.010, 0.010, 0.42, matSteel, fx, 1.565, fz2 + 0.035, { rz: Math.PI / 2, seg: 10, cast: false });
    kit.box(kitchen, 0.12, 0.03, 0.006, new THREE.MeshBasicMaterial({ color: new THREE.Color(1.6, 0.9, 0.42), toneMapped: true }), fx + 0.13, 1.52, fz2 + 0.018, { cast: false, receive: false });
    kit.box(kitchen, 0.40, 0.012, 0.008, matSteel, fx, 1.115, fz2 + 0.018, { cast: false });
    // lower built-in coffee machine
    kit.rbox(kitchen, 0.50, 0.46, 0.03, 0.012, matGlassBlack, fx, 0.79, fz2, { segments: 3, cast: false });
    kit.box(kitchen, 0.36, 0.055, 0.012, M.blackMatte, fx, 0.93, fz2 + 0.022, { cast: false });
    kit.cyl(kitchen, 0.014, 0.014, 0.05, matSteel, fx - 0.09, 0.865, fz2 + 0.045, { seg: 10, cast: false });
    kit.cyl(kitchen, 0.018, 0.022, 0.07, M.ceramicCream, fx - 0.09, 0.63, fz2 + 0.075, { seg: 14 });
    kit.box(kitchen, 0.44, 0.012, 0.10, matSteel, fx, 0.578, fz2 + 0.055, { cast: false });
    // slim steel trim between the two appliances
    kit.box(kitchen, 0.54, 0.014, 0.014, matSteel, fx, 1.07, fz2 + 0.006, { cast: false });
    // top cabinet (above 1.88): dark door
    kit.rbox(kitchen, 0.545, 0.62, 0.03, 0.01, M.cabinet, fx, 2.20, fz2, { segments: 2, cast: false });
  }
  addCollider(6.07, -3.14, 0.29, 0.30); // X 5.78..6.36, Z -3.44..-2.84

  // ---------- black-framed portal + parked glass sliding leaf between dining and kitchen ----------
  {
    const fm = M.frame;
    kit.box(kitchen, 0.10, 0.10, 2.35, fm, 4.20, 2.345, -2.125, { cast: false });
    kit.box(kitchen, 0.10, 2.36, 0.07, fm, 4.20, 1.18, -3.225, { cast: false });
    kit.box(kitchen, 0.10, 2.36, 0.07, fm, 4.20, 1.18, -1.025, { cast: false });
    // parked leaf on the kitchen side (north half of the opening): slim dark frame + glass
    const lx = 4.31, z0 = -3.19, z1 = -2.16, zc = (z0 + z1) / 2, zl = z1 - z0;
    kit.box(kitchen, 0.014, 2.26, zl, M.glass, lx, 1.18, zc, { cast: false, receive: false });
    kit.box(kitchen, 0.045, 2.30, 0.05, fm, lx, 1.18, z0 + 0.025, { cast: false });
    kit.box(kitchen, 0.045, 2.30, 0.05, fm, lx, 1.18, z1 - 0.025, { cast: false });
    kit.box(kitchen, 0.045, 0.06, zl, fm, lx, 2.30, zc, { cast: false });
    kit.box(kitchen, 0.045, 0.07, zl, fm, lx, 0.06, zc, { cast: false });
    kit.box(kitchen, 0.022, 0.32, 0.022, M.brass, lx - 0.04, 1.12, z1 - 0.09, { cast: false });
    // small brass dome pendants in the kitchen (photo: warm brass lights over the worktop)
    for (const [px, pz] of [[4.92, -2.28], [5.48, -2.28]]) {
      kit.cyl(kitchen, 0.006, 0.006, 2.74 - 2.26, M.brassDark, px, (2.74 + 2.26) / 2, pz, { seg: 8, cast: false });
      kit.cyl(kitchen, 0.022, 0.022, 0.03, M.brass, px, 2.735, pz, { seg: 14, cast: false });
      kit.cyl(kitchen, 0.022, 0.105, 0.13, M.brass, px, 2.20, pz, { seg: 24, open: true });
      kit.sphere(kitchen, 0.032, M.bulb, px, 2.15, pz, { seg: 12, hseg: 8, cast: false });
    }
  }

  // small café print on the kitchen's south wall (faces north)
  art(kit, kitchen, T, T.art1, 4.62, 1.62, -1.068, 0.34, 0.42, Math.PI, M.oak, M);
  // warm fill light for the kitchen
  mkPoint(0xffe4cc, 2.4, 4.8, 5.02, 2.30, -2.05);

﻿
  /* ================================================================== *
   *  PART 2 — PRIVATE ROOMS · ENTRY · BATHS · BALCONIES
   *  (master, bedroom 1, bedroom 2, entry, master/guest bath, balconies)
   * ================================================================== */
  const p2Porcelain = new THREE.MeshStandardMaterial({ color: 0xf3f0e8, roughness: 0.22, metalness: 0.02 });
  const p2Stone = new THREE.MeshStandardMaterial({ map: T.marble, color: 0xe9e2d4, roughness: 0.5 });
  const p2RugSage = new THREE.MeshStandardMaterial({ map: T.rugBedroom, color: 0xcfd0bd, roughness: 0.96 });
  const p2RugOat = new THREE.MeshStandardMaterial({ map: T.rugBedroom, color: 0xe7dcc7, roughness: 0.96 });
  const p2RugClay = new THREE.MeshStandardMaterial({ map: T.rugBedroom, color: 0xd9bda6, roughness: 0.96 });
  const p2Linen = new THREE.MeshStandardMaterial({ map: T.fabricLinen, color: 0xeee6d4, roughness: 0.94 });
  const p2Sage = new THREE.MeshStandardMaterial({ map: T.fabricOlive, color: 0xc3c4ab, roughness: 0.95 });
  const p2Clay = new THREE.MeshStandardMaterial({ map: T.fabricRust, color: 0xd0a487, roughness: 0.95 });
  const p2Towel = new THREE.MeshStandardMaterial({ map: T.fabricCream, color: 0xf3ecdd, roughness: 0.96 });
  const p2White = new THREE.MeshStandardMaterial({ color: 0xf1eee7, roughness: 0.34, metalness: 0.08 });
  const p2Dark = new THREE.MeshStandardMaterial({ color: 0x26282a, roughness: 0.36, metalness: 0.45 });

  // Tall wardrobe / cabinet: local +Z = front.  w along local X, d deep, h tall.
  function p2Wardrobe(parent, x, z, w, d, ry, o = {}) {
    const h = o.h || 2.26, body = o.body || M.walnut, door = o.door || M.oak;
    const g = kit.group(parent, x, 0, z, { ry });
    kit.rbox(g, w, h, d, 0.016, body, 0, h / 2 + 0.03, 0, { segments: 2 });
    kit.rbox(g, w - 0.05, 0.06, d - 0.08, 0.01, M.black, 0, 0.03, 0, { segments: 2, cast: false });
    kit.rbox(g, w + 0.02, 0.035, d + 0.02, 0.012, body, 0, h + 0.035, 0, { segments: 2, cast: false });
    const n = o.n || Math.max(2, Math.round(w / 0.42));
    const dw = (w - 0.03) / n;
    for (let i = 0; i < n; i++) {
      const cx = -w / 2 + 0.015 + dw * (i + 0.5);
      kit.rbox(g, dw - 0.012, h - 0.14, 0.02, 0.009, door, cx, h / 2 + 0.035, d / 2 + 0.006, { segments: 2 });
      kit.rbox(g, dw - 0.10, h - 0.30, 0.01, 0.007, o.panel || door, cx, h / 2 + 0.035, d / 2 + 0.02, { segments: 2, cast: false });
      const hx = i < n / 2 ? cx + dw / 2 - 0.06 : cx - dw / 2 + 0.06;
      kit.cyl(g, 0.0105, 0.0105, 0.24, M.brass, hx, 1.06, d / 2 + 0.041, { seg: 10, cast: false });
    }
    kit.blob(parent, x, z, w + 0.3, d + 0.34, 0.36, 0, 0.016);
    return h + 0.035;
  }

  // Bedside table: w 0.40 × d 0.42 × h 0.48, two drawers, local +Z = front.  Returns top Y.
  function p2Nightstand(parent, x, z, ry = 0, o = {}) {
    const w = o.w || 0.40, d = o.d || 0.42, h = o.h || 0.48;
    const g = kit.group(parent, x, 0, z, { ry });
    for (const sx of [-w / 2 + 0.05, w / 2 - 0.05]) for (const sz of [-d / 2 + 0.05, d / 2 - 0.05]) kit.cyl(g, 0.014, 0.02, 0.15, M.brassDark, sx, 0.075, sz, { seg: 10 });
    kit.rbox(g, w, h - 0.15, d - 0.02, 0.022, o.mat || M.walnut, 0, 0.15 + (h - 0.15) / 2, 0, { segments: 3 });
    kit.rbox(g, w + 0.02, 0.03, d + 0.015, 0.012, o.top || M.walnut, 0, h + 0.005, 0, { segments: 2 });
    for (const cy of [h - 0.105, h - 0.245]) {
      kit.rbox(g, w - 0.07, 0.105, 0.014, 0.008, o.drawer || M.oak, 0, cy, d / 2 + 0.004, { segments: 2, cast: false });
      kit.sphere(g, 0.016, M.brass, 0, cy, d / 2 + 0.026, { seg: 10, hseg: 8, cast: false });
    }
    kit.blob(parent, x, z, w + 0.26, d + 0.26, 0.4, 0, 0.017);
    return h + 0.02;
  }

  // WC: local -Z = cistern against the wall, +Z = bowl.  ~0.40 w × 0.62 deep.
  function p2Toilet(parent, x, z, ry = 0) {
    const g = kit.group(parent, x, 0, z, { ry });
    kit.rbox(g, 0.24, 0.34, 0.30, 0.06, p2Porcelain, 0, 0.17, -0.02, { segments: 4 });
    kit.rbox(g, 0.36, 0.16, 0.46, 0.085, p2Porcelain, 0, 0.37, 0.05, { segments: 5 });
    kit.rbox(g, 0.37, 0.028, 0.47, 0.06, p2Porcelain, 0, 0.462, 0.055, { segments: 4 });
    kit.rbox(g, 0.35, 0.022, 0.44, 0.05, p2Porcelain, 0, 0.49, 0.055, { segments: 4 });
    kit.rbox(g, 0.39, 0.40, 0.16, 0.035, p2Porcelain, 0, 0.63, -0.245, { segments: 4 });
    kit.rbox(g, 0.40, 0.028, 0.175, 0.014, p2Porcelain, 0, 0.845, -0.245, { segments: 2 });
    kit.cyl(g, 0.026, 0.026, 0.012, M.chrome, 0, 0.864, -0.245, { seg: 16, cast: false });
    kit.blob(parent, x, z, 0.55, 0.72, 0.4, 0, 0.016);
    return g;
  }

  // Vanity along a wall (wall at local -Z).  w wide, d 0.47, top ≈ 0.86.  Mirror is added by the caller.
  function p2Vanity(parent, x, z, w, ry = 0) {
    const d = 0.47;
    const g = kit.group(parent, x, 0, z, { ry });
    kit.rbox(g, w, 0.40, d, 0.022, M.walnut, 0, 0.62, 0, { segments: 3 });
    const n = Math.max(2, Math.round(w / 0.42));
    const dw = (w - 0.035) / n;
    for (let i = 0; i < n; i++) {
      const cx = -w / 2 + 0.0175 + dw * (i + 0.5);
      kit.rbox(g, dw - 0.012, 0.345, 0.016, 0.008, M.oak, cx, 0.62, d / 2 + 0.006, { segments: 2, cast: false });
      kit.cyl(g, 0.0085, 0.0085, 0.10, M.brass, cx + (i % 2 ? -1 : 1) * (dw / 2 - 0.07), 0.715, d / 2 + 0.028, { seg: 8, cast: false });
    }
    kit.blob(parent, x, z, w + 0.2, d + 0.26, 0.38, 0, 0.017);
    kit.rbox(g, w + 0.04, 0.035, d + 0.02, 0.012, M.marbleMatte, 0, 0.85, 0, { segments: 2 });
    // vessel basin + dark interior + slim brass waste
    kit.cyl(g, 0.185, 0.155, 0.115, p2Porcelain, 0, 0.925, 0.01, { seg: 32 });
    kit.cyl(g, 0.15, 0.15, 0.012, new THREE.MeshStandardMaterial({ color: 0x2c2b29, roughness: 0.38 }), 0, 0.972, 0.01, { seg: 24, cast: false });
    kit.cyl(g, 0.018, 0.018, 0.008, M.brass, 0, 0.982, 0.01, { seg: 14, cast: false });
    // gooseneck brass tap
    kit.cyl(g, 0.014, 0.018, 0.34, M.brass, 0, 0.86 + 0.17, -0.175, { seg: 12 });
    kit.tube(g, [[0, 1.19, -0.175], [0, 1.28, -0.175], [0, 1.32, -0.13], [0, 1.31, -0.02], [0, 1.25, 0.035]], 0.0125, M.brass, { segments: 18, radialSegments: 8 });
    kit.cyl(g, 0.008, 0.008, 0.07, M.brass, 0.075, 0.90, -0.175, { seg: 8, cast: false });
    // soap dispenser + tumbler
    kit.cyl(g, 0.026, 0.03, 0.13, M.ceramicDark, -w / 2 + 0.15, 0.93, -0.07, { seg: 16 });
    kit.cyl(g, 0.006, 0.006, 0.04, M.brassDark, -w / 2 + 0.15, 1.005, -0.07, { seg: 8, cast: false });
    kit.cyl(g, 0.034, 0.03, 0.095, M.glass, w / 2 - 0.17, 0.915, -0.05, { seg: 16, cast: false });
    kit.tube(g, [[w / 2 - 0.17, 0.965, -0.05], [w / 2 - 0.165, 1.01, -0.045], [w / 2 - 0.14, 1.04, -0.05]], 0.006, M.brass, { segments: 8, radialSegments: 5, cast: false });
    return g;
  }

  // Framed wall mirror on a wall whose face is at `zf` (facing +Z by default with ry=0).
  function p2WallMirror(parent, x, y, zf, w, h, ry = 0, Mref) {
    const g = kit.group(parent, x, y, zf, { ry });
    kit.rbox(g, w + 0.07, h + 0.07, 0.03, 0.014, M.brassDark, 0, 0, 0.018, { segments: 2, cast: false });
    kit.box(g, w, h, 0.012, M.mirror, 0, 0, 0.036, { cast: false, receive: false });
    kit.box(g, w - 0.04, 0.022, 0.026, M.led, 0, -h / 2 - 0.02, 0.045, { cast: false, receive: false });
    return g;
  }

  // rain-shower column on a wall; (wx, wz) = point on wall face, `axis` = 'x' (wall normal +X) or 'z' (normal +Z).
  function p2ShowerSet(parent, wx, wz, axis = 'x') {
    if (axis === 'x') {
      kit.cyl(parent, 0.011, 0.011, 1.10, M.chrome, wx + 0.035, 1.60, wz, { seg: 10 });
      kit.cyl(parent, 0.010, 0.010, 0.17, M.chrome, wx + 0.115, 2.135, wz, { rz: Math.PI / 2, seg: 10 });
      kit.cyl(parent, 0.105, 0.105, 0.020, M.chrome, wx + 0.20, 2.125, wz, { seg: 26 });
      kit.cyl(parent, 0.062, 0.062, 0.024, M.chrome, wx + 0.015, 1.06, wz, { rz: Math.PI / 2, seg: 20 });
      kit.cyl(parent, 0.017, 0.017, 0.07, M.chrome, wx + 0.045, 1.06, wz + 0.11, { rz: Math.PI / 2, seg: 10, cast: false });
    } else {
      kit.cyl(parent, 0.011, 0.011, 1.10, M.chrome, wx, 1.60, wz + 0.035, { seg: 10 });
      kit.cyl(parent, 0.010, 0.010, 0.17, M.chrome, wx, 2.135, wz + 0.115, { rx: Math.PI / 2, seg: 10 });
      kit.cyl(parent, 0.105, 0.105, 0.020, M.chrome, wx, 2.125, wz + 0.20, { seg: 26 });
      kit.cyl(parent, 0.062, 0.062, 0.024, M.chrome, wx, 1.06, wz + 0.015, { rx: Math.PI / 2, seg: 20 });
      kit.cyl(parent, 0.017, 0.017, 0.07, M.chrome, wx + 0.11, 1.06, wz + 0.045, { rx: Math.PI / 2, seg: 10, cast: false });
    }
  }

  /* ============================ MASTER BEDROOM ============================ */
  // X -6.30..-1.70 (minus corridor), Z 0.10..3.40.  Headboard on the south wall.
  const master = new THREE.Group(); master.name = 'MasterBedroom'; root.add(master);
  {
    kit.rbox(master, 2.60, 0.016, 2.30, 0.007, p2RugOat, -4.90, 0.011, 2.18, { segments: 2, cast: false });
    buildBed(kit, M, master, -4.95, 2.335, Math.PI, 1.80, 2.05, { duvet: p2Linen, accent: p2Clay, accent2: p2Sage, headboard: p2Linen });
    kit.blob(master, -4.95, 2.40, 2.25, 2.35, 0.46, 0, 0.019);
    addCollider(-4.95, 2.335, 0.92, 1.035); // X -5.87..-4.03, Z 1.30..3.37

    // nightstands + table lamps
    const nsY1 = p2Nightstand(master, -6.06, 3.11, Math.PI);
    tableLamp(kit, M, master, -6.06, nsY1, 3.11, 0.82);
    addCollider(-6.06, 3.11, 0.20, 0.21);
    const nsY2 = p2Nightstand(master, -3.81, 3.11, Math.PI);
    tableLamp(kit, M, master, -3.81, nsY2, 3.11, 0.82);
    addCollider(-3.81, 3.11, 0.20, 0.21);

    // art on the north wall (above the walking passage, y 1.26..1.98)
    art(kit, master, T, T.art2, -5.05, 1.62, 0.235, 1.05, 0.72, 0, M.walnut, M);
    // low dresser + mirror on the south wall of the entry vestibule (keeps the door lane z 1.46..2.6 clear)
    {
      const g = kit.group(master, -2.71, 0, 3.10, { ry: Math.PI });
      for (const sx of [-0.28, 0.28]) for (const sz of [-0.14, 0.14]) kit.cyl(g, 0.016, 0.022, 0.16, M.brassDark, sx, 0.08, sz, { seg: 10 });
      kit.rbox(g, 0.66, 0.60, 0.40, 0.022, M.walnut, 0, 0.46, 0, { segments: 3 });
      kit.rbox(g, 0.68, 0.03, 0.42, 0.012, M.walnut, 0, 0.775, 0, { segments: 2 });
      for (const cy of [0.60, 0.35]) {
        kit.rbox(g, 0.58, 0.20, 0.014, 0.008, M.oak, 0, cy, 0.206, { segments: 2, cast: false });
        kit.sphere(g, 0.016, M.brass, 0, cy, 0.228, { seg: 10, hseg: 8, cast: false });
      }
      kit.blob(master, -2.71, 3.10, 0.9, 0.56, 0.4, 0, 0.018);
      addCollider(-2.71, 3.10, 0.35, 0.20); // X -3.06..-2.36, Z 2.90..3.30
      tableLamp(kit, M, master, -2.93, 0.81, 3.11, 0.82);
      bookStack(kit, master, -2.64, 0.81, 3.10, 2, 13, M, 0.25);
      p2WallMirror(master, -2.71, 1.66, 3.292, 0.60, 0.72, Math.PI);
    }
    // tall wardrobe in the south-east corner (front faces -X)
    p2Wardrobe(master, -2.00, 3.02, 0.68, 0.59, -Math.PI / 2, { n: 2, h: 2.24 });
    addCollider(-2.00, 3.02, 0.305, 0.34); // X -2.305..-1.695, Z 2.68..3.36
    // sheer over the parked leaf of the sliding door
    curtain(master, M, -6.245, 2.09, 1.56, 2.36, Math.PI / 2, M.sheer, 26, 0.04, 0.05);
    // rubber plant beside the bed, east side
    rubberPlant(kit, master, -3.32, 3.14, 0.86, 22, M);
    kit.blob(master, -3.32, 3.14, 0.74, 0.74, 0.34, 0, 0.018);
    addCollider(-3.32, 3.14, 0.15, 0.15);
    mkPoint(0xffc08a, 2.7, 5.2, -4.60, 2.30, 1.95);
  }

  /* ============================== BEDROOM 1 ============================== */
  // X -5.80..-1.90, Z -2.90..0.10.  Headboard on the north (window) wall.
  const bed1 = new THREE.Group(); bed1.name = 'Bedroom1'; root.add(bed1);
  {
    kit.rbox(bed1, 2.15, 0.016, 1.75, 0.007, p2RugSage, -4.04, 0.011, -1.62, { segments: 2, cast: false });
    buildBed(kit, M, bed1, -4.05, -1.82, 0, 1.50, 2.00, { duvet: p2Sage, accent: p2Clay, accent2: p2Linen, headboard: p2Linen });
    kit.blob(bed1, -4.05, -1.80, 1.95, 2.28, 0.46, 0, 0.019);
    addCollider(-4.05, -1.82, 0.77, 1.015); // X -4.82..-3.28, Z -2.835..-0.805

    const b1y1 = p2Nightstand(bed1, -5.05, -2.60, 0);
    tableLamp(kit, M, bed1, -5.05, b1y1, -2.60, 0.80);
    addCollider(-5.05, -2.60, 0.20, 0.21);
    const b1y2 = p2Nightstand(bed1, -3.05, -2.60, 0);
    tableLamp(kit, M, bed1, -3.05, b1y2, -2.60, 0.80);
    addCollider(-3.05, -2.60, 0.20, 0.21);

    // 4-door wardrobe against the east wall (front faces -X)
    p2Wardrobe(bed1, -2.23, -1.745, 1.75, 0.54, -Math.PI / 2, { n: 4, h: 2.26 });
    addCollider(-2.23, -1.745, 0.27, 0.875); // X -2.50..-1.96, Z -2.62..-0.87

    // framed print on the south wall (west of the door)
    art(kit, bed1, T, T.art3, -5.15, 1.60, -0.03, 0.94, 0.66, Math.PI, M.oak, M);
    // low dresser under the print, against the south wall
    {
      const g = kit.group(bed1, -5.14, 0, -0.16, { ry: Math.PI });
      for (const sx of [-0.30, 0.30]) for (const sz of [-0.15, 0.15]) kit.cyl(g, 0.014, 0.02, 0.16, M.brassDark, sx, 0.08, sz, { seg: 10 });
      kit.rbox(g, 0.72, 0.60, 0.40, 0.022, M.walnut, 0, 0.46, 0, { segments: 3 });
      kit.rbox(g, 0.74, 0.03, 0.42, 0.012, M.walnut, 0, 0.775, 0, { segments: 2 });
      for (const cy of [0.60, 0.35]) {
        kit.rbox(g, 0.64, 0.20, 0.014, 0.008, M.oak, 0, cy, 0.206, { segments: 2, cast: false });
        kit.sphere(g, 0.016, M.brass, 0, cy, 0.228, { seg: 10, hseg: 8, cast: false });
      }
      kit.blob(bed1, -5.14, -0.16, 0.96, 0.56, 0.4, 0, 0.018);
      addCollider(-5.14, -0.16, 0.37, 0.21); // X -5.51..-4.77, Z -0.37..0.05
      tableLamp(kit, M, bed1, -5.37, 0.81, -0.13, 0.8);
      bookStack(kit, bed1, -5.02, 0.81, -0.17, 2, 23, M, 0.25);
    }
    // sheer behind the headboard (north window) + along the closed balcony-B slider
    curtain(bed1, M, -3.80, -2.832, 1.66, 2.46, 0, M.sheer, 28, 0.035, 0.05);
    curtain(bed1, M, -5.725, -1.46, 2.55, 2.40, Math.PI / 2, M.sheer, 30, 0.04, 0.05);
    // potted rubber plant in the south-west corner beside the sheer
    rubberPlant(kit, bed1, -5.47, -0.72, 0.94, 31, M);
    kit.blob(bed1, -5.47, -0.72, 0.8, 0.8, 0.34, 0, 0.018);
    addCollider(-5.47, -0.72, 0.16, 0.16);
    mkPoint(0xffc08a, 2.5, 5.0, -4.00, 2.30, -1.65);
  }

  /* ============================== BEDROOM 2 ============================== */
  // X 4.20..7.20, Z 1.40..4.20.  Headboard on the solid south wall.
  const bed2 = new THREE.Group(); bed2.name = 'Bedroom2'; root.add(bed2);
  {
    kit.rbox(bed2, 1.60, 0.016, 1.85, 0.007, p2RugClay, 5.02, 0.011, 3.02, { segments: 2, cast: false });
    buildBed(kit, M, bed2, 5.92, 3.12, Math.PI, 1.35, 2.00, { duvet: p2Sage, accent: p2Clay, accent2: p2Linen, headboard: p2Linen });
    kit.blob(bed2, 5.92, 3.12, 1.72, 2.22, 0.44, 0, 0.019);
    addCollider(5.92, 3.12, 0.69, 1.015); // X 5.23..6.61, Z 2.105..4.135

    const b2y = p2Nightstand(bed2, 6.82, 3.90, Math.PI);
    tableLamp(kit, M, bed2, 6.82, b2y, 3.90, 0.78);
    addCollider(6.82, 3.90, 0.20, 0.21);

    // wardrobe on the north wall (front faces +Z)
    p2Wardrobe(bed2, 6.70, 1.75, 0.82, 0.58, 0, { n: 2, h: 2.26 });
    addCollider(6.70, 1.75, 0.42, 0.30); // X 6.28..7.12, Z 1.45..2.05

    // art on the south wall above the headboard
    art(kit, bed2, T, T.art1, 5.92, 1.73, 4.125, 0.92, 0.66, Math.PI, M.walnut, M);
    // sheer on the east window
    curtain(bed2, M, 7.125, 2.83, 1.34, 2.36, -Math.PI / 2, M.sheer, 24, 0.035, 0.05);
    // small snake plant in the SW corner
    snakePlant(kit, bed2, 4.46, 3.99, 0.92, M, 7);
    kit.blob(bed2, 4.46, 3.99, 0.56, 0.56, 0.3, 0, 0.018);
    addCollider(4.46, 3.99, 0.13, 0.13);
    mkPoint(0xffc08a, 2.2, 4.6, 5.05, 2.30, 2.85);
  }

  /* ================================== ENTRY ================================== */
  // X 2.40..4.20, Z 1.40..4.20.  Lift door at Z=4.20; open to the living room at Z=1.40.
  const entry = new THREE.Group(); entry.name = 'Entry'; root.add(entry);
  {
    // coir runner in front of the lift door (flat, no collider)
    kit.rbox(entry, 1.14, 0.014, 0.70, 0.02, M.rugRunner, 3.48, 0.010, 3.70, { segments: 2, cast: false });

    // shoe cabinet on the west wall (front faces +X): X 2.47..2.81, Z 2.34..3.30
    {
      const g = kit.group(entry, 2.64, 0, 2.82, { ry: Math.PI / 2 });
      kit.rbox(g, 0.96, 0.88, 0.32, 0.02, M.walnut, 0, 0.50, 0, { segments: 3 });
      kit.rbox(g, 0.92, 0.05, 0.26, 0.01, M.black, 0, 0.025, 0, { segments: 2, cast: false });
      kit.rbox(g, 0.98, 0.035, 0.345, 0.014, M.oak, 0, 0.955, 0, { segments: 2 });
      for (let i = 0; i < 2; i++) for (let j = 0; j < 2; j++) {
        const cx = (i ? 1 : -1) * 0.228, cy = j ? 0.72 : 0.37;
        kit.rbox(g, 0.44, 0.32, 0.016, 0.009, M.oak, cx, cy, 0.168, { segments: 2 });
        kit.rbox(g, 0.37, 0.25, 0.008, 0.006, M.walnut, cx, cy, 0.18, { segments: 2, cast: false });
        kit.sphere(g, 0.014, M.brass, cx + (i ? -0.15 : 0.15), cy, 0.196, { seg: 10, hseg: 8, cast: false });
      }
      // top decor: vase with dried stems + little dish + succulent
      vase(kit, T, M, g, -0.26, 0.975, 0.0, 0.34, 6, M.ceramicCream);
      kit.cyl(g, 0.055, 0.07, 0.022, M.brass, 0.10, 0.985, 0.03, { seg: 20 });
      pot(kit, g, 0.30, -0.04, 0.07, 0.095, M.terracotta, M);
      for (let i = 0; i < 5; i++) kit.sphere(g, 0.038, M.grass, 0.30 + Math.cos(i * 1.3) * 0.03, 0.13, -0.04 + Math.sin(i * 1.3) * 0.03, { seg: 10, hseg: 8, sy: 0.7 });
    }
    addCollider(2.64, 2.82, 0.185, 0.49); // X 2.455..2.825, Z 2.33..3.31
    p2WallMirror(entry, 2.475, 1.68, 2.82, 0.56, 0.76, Math.PI / 2);

    // bench + coat corner on the east wall (Z 1.52..2.42); slim 0.26 m deep so the lane between
    // the shoe cabinet and the bench stays wide enough for the robot
    {
      const bx = 4.00;
      kit.rbox(entry, 0.26, 0.06, 0.88, 0.02, M.oak, bx, 0.415, 1.97, { segments: 3 });
      kit.rbox(entry, 0.22, 0.08, 0.80, 0.035, p2Linen, bx, 0.475, 1.97, { segments: 4 });
      for (const sz of [1.57, 2.37]) {
        for (const sx of [-0.10, 0.10]) kit.cyl(entry, 0.018, 0.024, 0.39, M.walnut, bx + sx, 0.195, sz, { seg: 10 });
        kit.rbox(entry, 0.22, 0.035, 0.03, 0.01, M.walnut, bx, 0.36, sz, { segments: 2, cast: false });
      }
      kit.blob(entry, bx, 1.97, 0.52, 1.10, 0.38, 0, 0.016);
      addCollider(bx, 1.97, 0.14, 0.45);
      // tote bag + folded coat hanging from the peg rail
      kit.rbox(entry, 0.09, 0.34, 0.30, 0.03, p2Linen, 4.10, 1.36, 1.72, { segments: 3 });
      kit.tube(entry, [[4.10, 1.53, 1.63], [4.075, 1.64, 1.72], [4.10, 1.53, 1.81]], 0.008, M.leather, { segments: 10, radialSegments: 5, cast: false });
      kit.rbox(entry, 0.075, 0.62, 0.36, 0.035, p2Sage, 4.095, 1.34, 2.14, { segments: 3 });
      kit.rbox(entry, 0.08, 0.10, 0.33, 0.03, p2Sage, 4.095, 1.62, 2.14, { segments: 3 });
    }
    // fiddle-leaf fig beside the lift door (west corner of the entry) — replaces the old living-room fig
    fiddle(kit, entry, 2.76, 3.80, 0.86, 29, M);
    kit.blob(entry, 2.76, 3.80, 0.72, 0.72, 0.34, 0, 0.018);
    addCollider(2.76, 3.80, 0.17, 0.17); // X 2.59..2.93, Z 3.63..3.97
    mkPoint(0xffc890, 2.1, 4.8, 3.35, 2.35, 2.85);
  }

  /* =============================== MASTER BATH =============================== */
  // X -1.70..0.50, Z 1.40..3.40.  Door at X=-1.70, Z 1.85..2.65.  Vanity on the north wall.
  const mbath = new THREE.Group(); mbath.name = 'MasterBath'; root.add(mbath);
  {
    p2Vanity(mbath, -0.125, 1.695, 0.86, 0);
    addCollider(-0.125, 1.695, 0.44, 0.25); // X -0.565..0.315, Z 1.445..1.945
    p2WallMirror(mbath, -0.125, 1.61, 1.472, 0.74, 0.68, 0);

    p2Toilet(mbath, -0.15, 3.02, Math.PI);
    addCollider(-0.15, 3.02, 0.21, 0.32); // X -0.36..0.06, Z 2.70..3.34

    // walk-in shower in the SW corner: X -1.66..-0.80, Z 2.56..3.36
    // single fixed side screen at x=-0.80 only (no front glass), so the robot can step in from the door
    kit.rbox(mbath, 0.86, 0.04, 0.80, 0.02, p2Stone, -1.23, 0.02, 2.96, { segments: 2, cast: false });
    // short fixed glass return panel (x=-0.80, z 2.90..3.36) with brass channel — keeps a lane in front
    kit.box(mbath, 0.012, 1.96, 0.46, M.showerGlass, -0.80, 1.04, 3.13, { cast: false, receive: false });
    kit.box(mbath, 0.022, 0.022, 0.48, M.brass, -0.80, 2.03, 3.13, { cast: false });
    kit.box(mbath, 0.022, 1.98, 0.022, M.brass, -0.80, 1.04, 3.36, { cast: false });
    addCollider(-0.80, 3.13, 0.025, 0.23);
    p2ShowerSet(mbath, -1.64, 2.96, 'x');
    // floor drain + shampoo bottles on the tray
    kit.cyl(mbath, 0.05, 0.05, 0.006, M.chrome, -1.00, 0.043, 3.20, { seg: 18, cast: false });
    kit.cyl(mbath, 0.033, 0.028, 0.16, M.ceramicDark, -0.92, 0.12, 3.27, { seg: 16 });
    kit.cyl(mbath, 0.011, 0.011, 0.03, M.brassDark, -0.92, 0.215, 3.27, { seg: 8, cast: false });
    kit.cyl(mbath, 0.028, 0.024, 0.13, p2Towel, -0.83, 0.105, 3.21, { seg: 14 });

    // towel rail + towel on the east wall (x=0.50 face 0.44)
    kit.cyl(mbath, 0.011, 0.011, 0.54, M.brass, 0.425, 1.30, 2.02, { rx: Math.PI / 2, seg: 10, cast: false });
    for (const zz of [1.76, 2.28]) kit.cyl(mbath, 0.008, 0.008, 0.05, M.brass, 0.445, 1.30, zz, { rz: Math.PI / 2, seg: 8, cast: false });
    kit.rbox(mbath, 0.055, 0.66, 0.40, 0.024, p2Towel, 0.405, 0.975, 2.02, { segments: 3 });
    kit.rbox(mbath, 0.062, 0.05, 0.41, 0.02, p2Towel, 0.405, 1.285, 2.02, { segments: 2, cast: false });

    // cotton bath mat + little stool
    kit.rbox(mbath, 0.62, 0.016, 0.40, 0.02, p2Towel, -0.52, 0.010, 2.24, { segments: 2, cast: false });
    kit.cyl(mbath, 0.14, 0.16, 0.035, M.oak, -1.36, 0.36, 2.28, { seg: 24 });
    for (const [sx, sz] of [[-0.10, -0.08], [0.10, -0.08], [-0.09, 0.09], [0.09, 0.09]]) kit.cyl(mbath, 0.016, 0.02, 0.35, M.walnut, -1.36 + sx, 0.175, 2.28 + sz, { seg: 10 });
    mkPoint(0xffd0a0, 1.7, 3.8, -0.40, 2.25, 2.45);
  }

  /* =============================== GUEST BATH ================================ */
  // X 0.50..2.40, Z 1.40..3.40.  Door at X=2.40, Z 1.50..2.25.  Vanity on the north wall.
  const gbath = new THREE.Group(); gbath.name = 'GuestBath'; root.add(gbath);
  {
    p2Vanity(gbath, 1.40, 1.695, 0.86, 0);
    addCollider(1.40, 1.695, 0.43, 0.25); // X 0.97..1.83, Z 1.445..1.945
    p2WallMirror(gbath, 1.40, 1.61, 1.472, 0.74, 0.68, 0);

    p2Toilet(gbath, 1.02, 3.02, Math.PI);
    addCollider(1.02, 3.02, 0.21, 0.32); // X 0.81..1.23, Z 2.70..3.34

    // shower in the SE corner: X 1.52..2.34, Z 2.60..3.36
    kit.rbox(gbath, 0.82, 0.04, 0.76, 0.02, p2Stone, 1.93, 0.02, 2.98, { segments: 2, cast: false });
    kit.box(gbath, 0.50, 1.96, 0.012, M.showerGlass, 1.77, 1.04, 2.60, { cast: false, receive: false });
    kit.box(gbath, 0.52, 0.022, 0.022, M.brass, 1.77, 2.03, 2.60, { cast: false });
    kit.box(gbath, 0.022, 1.98, 0.022, M.brass, 2.02, 1.04, 2.60, { cast: false });
    kit.box(gbath, 0.012, 1.96, 0.28, M.showerGlass, 1.52, 1.04, 2.74, { cast: false, receive: false });
    kit.box(gbath, 0.022, 0.022, 0.30, M.brass, 1.52, 2.03, 2.74, { cast: false });
    kit.box(gbath, 0.022, 1.98, 0.022, M.brass, 1.52, 1.04, 2.60, { cast: false });
    addCollider(1.77, 2.60, 0.25, 0.025);
    addCollider(1.52, 2.74, 0.025, 0.14);
    p2ShowerSet(gbath, 1.93, 3.34, 'z');
    kit.cyl(gbath, 0.05, 0.05, 0.006, M.chrome, 2.12, 0.043, 3.10, { seg: 18, cast: false });
    kit.cyl(gbath, 0.032, 0.027, 0.15, M.ceramicCream, 2.20, 0.115, 3.22, { seg: 16 });
    kit.cyl(gbath, 0.010, 0.010, 0.028, M.brassDark, 2.20, 0.205, 3.22, { seg: 8, cast: false });
    kit.cyl(gbath, 0.028, 0.024, 0.13, p2Clay, 2.22, 0.105, 3.08, { seg: 14 });
    // little shelf with a plant inside the corner
    kit.box(gbath, 0.30, 0.018, 0.16, M.oak, 1.68, 1.20, 3.26, { cast: false });
    pot(kit, gbath, 1.64, 3.25, 0.055, 0.085, M.ceramicCream, M);
    for (let i = 0; i < 6; i++) kit.sphere(gbath, 0.036, M.leaf, 1.64 + Math.cos(i * 1.1) * 0.035, 1.32, 3.25 + Math.sin(i * 1.1) * 0.03, { seg: 10, hseg: 8, sy: 0.7 });
    kit.box(gbath, 0.30, 0.016, 0.16, M.oak, 1.68, 0.86, 3.26, { cast: false });

    // towel rail + towels on the east wall, south of the door (x=2.40 face 2.34)
    kit.cyl(gbath, 0.011, 0.011, 0.52, M.brass, 2.325, 1.30, 2.13, { rx: Math.PI / 2, seg: 10, cast: false });
    for (const zz of [1.89, 2.37]) kit.cyl(gbath, 0.008, 0.008, 0.05, M.brass, 2.345, 1.30, zz, { rz: Math.PI / 2, seg: 8, cast: false });
    kit.rbox(gbath, 0.055, 0.62, 0.38, 0.024, p2Towel, 2.305, 1.00, 2.13, { segments: 3 });
    kit.rbox(gbath, 0.062, 0.05, 0.39, 0.02, p2Towel, 2.305, 1.285, 2.13, { segments: 2, cast: false });
    // cotton bath mat
    kit.rbox(gbath, 0.62, 0.016, 0.40, 0.02, p2Towel, 1.86, 0.010, 2.27, { segments: 2, cast: false });
    mkPoint(0xffd0a0, 1.6, 3.6, 1.55, 2.25, 2.40);
  }

  /* ================================ BALCONIES ================================ */
  // `balc` is the balcony group at apt y=-0.04 (its local y=0 is the deck top).
  {
    // --- balcony B (north): laundry stack + little sink against the north end ---
    // washer + dryer stacked: X -7.26..-6.66, Z -2.84..-2.24
    {
      const wx = -6.96, wz = -2.54;
      for (let k = 0; k < 2; k++) {
        const yb = k * 0.86;
        kit.rbox(balc, 0.60, 0.86, 0.60, 0.035, p2White, wx, yb + 0.44, wz, { segments: 3 });
        // dark door glass + chrome ring on the +Z face
        kit.cyl(balc, 0.215, 0.215, 0.022, M.chrome, wx, yb + 0.42, wz + 0.302, { rx: Math.PI / 2, seg: 30, cast: false });
        kit.cyl(balc, 0.19, 0.19, 0.02, M.glassDark, wx, yb + 0.42, wz + 0.315, { rx: Math.PI / 2, seg: 30, cast: false });
        kit.rbox(balc, 0.52, 0.075, 0.02, 0.015, p2Dark, wx, yb + 0.775, wz + 0.296, { segments: 2, cast: false });
        kit.sphere(balc, 0.022, M.led, wx + 0.19, yb + 0.775, wz + 0.312, { seg: 10, hseg: 8, cast: false });
        kit.cyl(balc, 0.028, 0.028, 0.02, M.chrome, wx - 0.19, yb + 0.775, wz + 0.312, { rx: Math.PI / 2, seg: 14, cast: false });
      }
      kit.rbox(balc, 0.62, 0.045, 0.62, 0.012, p2Stone, wx, 1.745, wz, { segments: 2 });
      addCollider(wx, wz, 0.31, 0.30);
    }
    // little laundry cabinet with a basin: X -6.62..-5.96, Z -2.84..-2.38
    {
      const g = kit.group(balc, -6.29, 0, -2.60, { ry: 0 });
      kit.rbox(g, 0.66, 0.82, 0.46, 0.022, M.cabinetCream, 0, 0.45, 0, { segments: 3 });
      kit.rbox(g, 0.70, 0.045, 0.49, 0.014, M.marbleMatte, 0, 0.885, 0, { segments: 2 });
      for (const cx of [-0.16, 0.16]) {
        kit.rbox(g, 0.30, 0.72, 0.014, 0.009, M.oak, cx, 0.45, 0.234, { segments: 2 });
        kit.sphere(g, 0.013, M.brass, cx, 0.60, 0.252, { seg: 10, hseg: 8, cast: false });
      }
      kit.rbox(g, 0.46, 0.05, 0.34, 0.03, p2Porcelain, 0, 0.918, 0.0, { segments: 4 });
      kit.cyl(g, 0.015, 0.018, 0.24, M.brass, 0, 1.03, -0.18, { seg: 12 });
      kit.tube(g, [[0, 1.14, -0.18], [0, 1.21, -0.16], [0, 1.225, -0.06], [0, 1.18, 0.0]], 0.012, M.brass, { segments: 14, radialSegments: 8 });
      kit.cyl(g, 0.036, 0.032, 0.14, M.ceramicDark, 0.24, 0.995, -0.10, { seg: 16 });
      // folded towel stack
      for (let i = 0; i < 3; i++) kit.rbox(g, 0.26, 0.026, 0.20, 0.012, i % 2 ? p2Towel : p2Sage, -0.18, 0.925 + i * 0.028, 0.06, { segments: 2 });
      addCollider(-6.29, -2.60, 0.34, 0.25);
      kit.blob(balc, -6.29, -2.60, 0.9, 0.66, 0.36, 0, 0.014);
    }
    // balcony B plants against the east wall (leave the A<->B lane x -6.91..-6.67 clear)
    oliveTree(kit, balc, -6.05, -1.05, 0.82, 14, M);
    addCollider(-6.05, -1.05, 0.15, 0.15);
    snakePlant(kit, balc, -5.95, -0.35, 1.0, M, 21);
    addCollider(-5.95, -0.35, 0.13, 0.13);
    // --- balcony A (south): lounge chair + bistro table at the far end (Z > 2.6); lane stays clear ---
    {
      // rattan lounge chair facing north (towards the view from inside)
      const g = kit.group(balc, -6.83, 0, 3.04, { ry: Math.PI - 0.18 });
      for (const sx of [-0.27, 0.27]) for (const sz of [-0.25, 0.26]) kit.cyl(g, 0.018, 0.026, 0.32, M.oak, sx, 0.16, sz, { seg: 12 });
      kit.rbox(g, 0.62, 0.12, 0.60, 0.05, matRattan, 0, 0.37, 0, { segments: 4 });
      kit.rbox(g, 0.56, 0.11, 0.54, 0.045, p2Linen, 0, 0.455, 0.01, { segments: 4 });
      kit.rbox(g, 0.62, 0.52, 0.10, 0.045, matRattan, 0, 0.68, -0.27, { rx: -0.16, segments: 4 });
      kit.rbox(g, 0.52, 0.40, 0.10, 0.045, p2Linen, 0, 0.69, -0.21, { rx: -0.16, segments: 4 });
      for (const sx of [-0.32, 0.32]) kit.rbox(g, 0.075, 0.26, 0.56, 0.035, matRattan, sx, 0.56, 0, { segments: 3 });
      kit.rbox(g, 0.38, 0.28, 0.11, 0.05, p2Clay, -0.02, 0.67, -0.12, { rx: 0.24, segments: 3 });
      kit.blob(balc, -6.83, 3.04, 0.86, 0.88, 0.42, 0, 0.015);
      addCollider(-6.83, 3.04, 0.30, 0.27);
      // small round side table
      kit.cyl(balc, 0.16, 0.16, 0.03, M.walnut, -6.50, 0.455, 3.18, { seg: 26 });
      kit.cyl(balc, 0.026, 0.036, 0.44, M.brassDark, -6.50, 0.225, 3.18, { seg: 12 });
      kit.cyl(balc, 0.13, 0.15, 0.02, M.brassDark, -6.50, 0.012, 3.18, { seg: 24 });
      kit.cyl(balc, 0.032, 0.027, 0.06, M.ceramic, -6.49, 0.50, 3.17, { seg: 16 });
      bookStack(kit, balc, -6.54, 0.475, 3.21, 2, 5, M, 0.5);
      kit.blob(balc, -6.50, 3.18, 0.44, 0.44, 0.38, 0, 0.016);
      addCollider(-6.50, 3.18, 0.16, 0.16);
      // planter box on the handrail (visual only, above the glass)
      for (const pz of [0.55, 1.42, 2.30]) {
        kit.rbox(balc, 0.15, 0.10, 0.42, 0.03, M.terracotta, -7.315, 1.13, pz, { segments: 2 });
        for (let i = 0; i < 5; i++) kit.sphere(balc, 0.07, i % 2 ? M.leaf : M.leafOlive, -7.31 + (i % 2) * 0.02, 1.20 + (i % 3) * 0.04, pz - 0.15 + i * 0.075, { seg: 10, hseg: 8, sy: 0.8 });
      }
    }
    // --- balcony A string lights along the building wall above the slider ---
    {
      const pts = [];
      for (let i = 0; i <= 8; i++) { const t = i / 8; pts.push([-6.40, 2.53 - Math.sin(t * Math.PI) * 0.14, 0.36 + t * 2.86]); }
      kit.tube(balc, pts, 0.004, p2Dark, { segments: 40, radialSegments: 5, cast: false });
      for (let i = 1; i < 8; i++) {
        const t = i / 8;
        kit.sphere(balc, 0.026, M.bulb, -6.40, 2.49 - Math.sin(t * Math.PI) * 0.14, 0.36 + t * 2.86, { seg: 10, hseg: 8, cast: false });
      }
      mkPoint(0xffb36b, 1.7, 3.6, -6.52, 2.15, 1.75);
    }
  }

  // the interior owns a handful of warm PointLights (see world.js lights list)
  return { lights };
}
