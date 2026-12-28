/* ===================================================================== *
 *  src/lightbake.js — CPU light bake + static batching + lightweight pipe
 *  for HABITAT / 04 (虹缤之都 · 缤潮户型 115 m²).
 *
 *  What it does (one async call, before the first frame):
 *    1. Traverses the scene graph (no hard-coded coordinates / names).
 *    2. Keeps dynamic roots (robot, pickables, elevator doors, bin lids,
 *       world.dynamicRoots, anything flagged userData.dynamic) out of the
 *       static merge; they are re-materialised as MeshLambertMaterial and
 *       lit by the one real DirectionalLight + one HemisphereLight left on.
 *    3. Bakes static geometry into world space, subdivides large triangles
 *       (so vertex lighting / shadows actually have a shape — ≤ maxEdge),
 *       evaluates warm sun (soft, shadow-rayed through an AABB BVH),
 *       hemisphere + warm ambient, warmth from every Point/Spot light
 *       (distance attenuation + shadow ray), cheap contact AO and a
 *       view-independent sky/environment reflection for metals & glass.
 *    4. The lighting *and* the material albedo are folded into vertex colours;
 *       every PBR material becomes a MeshBasicMaterial (map kept, tint moved
 *       into vertex colour), so all untinted materials collapse into a
 *       handful of draw calls.  Blobs / glass / sheer / emissive lamps are
 *       kept as their own transparent / unlit batches (alpha in vertex alpha).
 *    5. Stops shadow maps, PMREM, all baked PointLights and the sky shader
 *       (replaced by a cheap gradient dome, still world.sky / visible).
 *
 *  Only this file is new — main.js needs a ~25 line integration (see
 *  tools/_perf_INTEGRATION.md).  Everything is reversible enough for a demo;
 *  installLightBake() reports everything it did and stores it in
 *  window.__BAKE__ / scene.userData.lightbake.
 * ===================================================================== */

import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const PI = Math.PI;
const INV_PI = 1 / PI;
const TAU = PI * 2;
const now = () => (typeof performance !== 'undefined' ? performance.now() : Date.now());

/* ------------------------------------------------------------------ *
 *  Tunable defaults.  All can be overridden through `settings: {...}`.
 * ------------------------------------------------------------------ */

export const DEFAULT_SETTINGS = {
  /* static geometry */
  maxEdge: 0.34,              // max triangle edge (m) after subdivision for lit geometry
  maxDepth: 12,

  /* sun */
  sunSamples: 4,              // soft-shadow rays per lit vertex (0/1 = hard shadow)
  sunSoftness: 0.030,         // tangent of the sun disc radius used for jittered rays
  sunGain: 1.05,
  sunMaxDist: 90,
  shadowBias: 0.022,          // normal offset for ray origins
  fillGain: 1.0,

  /* interior practicals */
  pointGain: 0.56,            // practicals keep local warm pools, no longer wash the whole room orange
  pointShadows: true,
  pointNearBias: 0.30,        // ignore occluders closer than this to the light centre
  pointMinStrength: 0.022,    // skip the shadow ray for negligible contributions

  /* ambient / environment */
  ambientGain: 1.40,
  ambBase: [0.305, 0.279, 0.243],  // linear warm-white bounce (v4: warm greige home under an overcast day)
  hemiGain: 1.0,
  ao: true,
  aoSamples: 3,
  aoRadius: 0.62,
  aoStrength: 0.68,
  aoPointStrength: 0.38,

  /* materials */
  emissiveThreshold: 0.15,
  emissiveGain: 1.0,
  translucentRoughness: 0.45,
  metalnessThreshold: 0.5,
  metalGain: 1.15,
  specGain: 1.55,
  glassGain: 1.7,
  glassSunGlint: 0.9,

  /* white balance: a *ceiling* on how warm a lamp may be (linear RGB ratios to the red
   * channel).  Lights already at/below the ceiling pass through untouched, so the bake
   * stays calibrated whether world.js hands us amber sunset lamps or warm-white ones. */
  whiteBalance: {
    sun: [1.0, 0.86, 0.70],
    practical: [1.0, 0.81, 0.65],    // warm-white ceiling, v3: 0.76/0.56 tinted walls too orange (checked against ref05/08/10)
    fill: [0.66, 0.82, 1.0],
    hemiGround: [1.0, 0.80, 0.68],
  },

  /* reflection environment (linear RGB) */
  env: {
    zenith: [0.46, 0.60, 0.80],
    horizon: [1.06, 1.03, 0.99],
    ground: [0.38, 0.36, 0.33],
    sunGlow: [2.8, 2.7, 2.5],
    ceilingGlow: [1.05, 0.98, 0.88],  // soft indoor overhead bounce for floor / marble / metal reflections
    cam: [12.0, 19.5, 22.0],  // fallback viewer position for reflections (overview-ish)
  },

  /* sky gradient dome (painted in sRGB, shown without tone mapping) */
  sky: 'gradient',            // 'gradient' | 'keep' | 'none'
  skyRadius: 900,
  skyColors: {
    top: [0.55, 0.64, 0.73],
    horizon: [0.84, 0.88, 0.92],
    horizonWarm: [0.86, 0.87, 0.88],
    below: [0.44, 0.44, 0.44],
    sunGlow: [0.92, 0.92, 0.90],
  },

  /* remaining real lights for the dynamic objects (Lambert) */
  dynamicSunGain: 1.0,
  dynamicHemiGain: 1.08,      // robot / orange / pickables sit in the backlit arm view: v3 r2 lift

  /* pipeline */
  toneMapping: 'aces',        // 'aces' | 'agx' | 'neutral' | 'reinhard' | 'linear'
  exposure: 0.80,
  maxPixelRatio: 1,
  applyRendererSettings: true,
  log: false,
};

/* ------------------------------------------------------------------ *
 *  Small helpers
 * ------------------------------------------------------------------ */

function clamp01(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
function s2l(c) { return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }
// White-balance ceiling: raise G/B (relative to the brightest channel) until the light is no
// warmer than `target`.  Already-neutral or cooler lights are returned untouched, in place.
function wbClamp(col, target) {
  if (!target) return col;
  const m = Math.max(col[0], col[1], col[2], 1e-6);
  return [col[0], Math.max(col[1], m * target[1]), Math.max(col[2], m * target[2])];
}
function hash3(x, y, z) {
  const s = Math.sin(x * 12.9898 + y * 78.233 + z * 37.719) * 43758.5453;
  return s - Math.floor(s);
}
function isAncestor(parent, node) {
  let p = node && node.parent;
  while (p) { if (p === parent) return true; p = p.parent; }
  return false;
}

/* ------------------------------------------------------------------ *
 *  AABB BVH — any-hit ray queries (sun / point shadows and AO)
 * ------------------------------------------------------------------ */

class AABBTree {
  constructor(boxes) {
    const n = boxes.length;
    this.n = n;
    this.boxes = new Float64Array(n * 6);
    this.cent = new Float64Array(n * 3);
    const maxNodes = Math.max(4, 2 * n + 4);
    this.bmin = new Float64Array(maxNodes * 3);
    this.bmax = new Float64Array(maxNodes * 3);
    this.left = new Int32Array(maxNodes);
    this.right = new Int32Array(maxNodes);
    this.start = new Int32Array(maxNodes);
    this.count = new Int32Array(maxNodes);
    this.stack = new Int32Array(96);
    this.nodeCount = 0;
    for (let i = 0; i < n; i++) {
      const b = boxes[i];
      this.boxes.set(b, i * 6);
      this.cent[i * 3] = (b[0] + b[3]) * 0.5;
      this.cent[i * 3 + 1] = (b[1] + b[4]) * 0.5;
      this.cent[i * 3 + 2] = (b[2] + b[5]) * 0.5;
    }
    if (n > 0) {
      const idx = new Int32Array(n);
      for (let i = 0; i < n; i++) idx[i] = i;
      this._build(0, n, idx);
    }
  }

  _build(lo, hi, idx) {
    const node = this.nodeCount++;
    const bmin = this.bmin, bmax = this.bmax, boxes = this.boxes, cent = this.cent;
    let x0 = Infinity, y0 = Infinity, z0 = Infinity, x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
    let cx0 = Infinity, cy0 = Infinity, cz0 = Infinity, cx1 = -Infinity, cy1 = -Infinity, cz1 = -Infinity;
    for (let k = lo; k < hi; k++) {
      const i = idx[k], b = i * 6;
      if (boxes[b] < x0) x0 = boxes[b]; if (boxes[b + 3] > x1) x1 = boxes[b + 3];
      if (boxes[b + 1] < y0) y0 = boxes[b + 1]; if (boxes[b + 4] > y1) y1 = boxes[b + 4];
      if (boxes[b + 2] < z0) z0 = boxes[b + 2]; if (boxes[b + 5] > z1) z1 = boxes[b + 5];
      const cx = cent[i * 3], cy = cent[i * 3 + 1], cz = cent[i * 3 + 2];
      if (cx < cx0) cx0 = cx; if (cx > cx1) cx1 = cx;
      if (cy < cy0) cy0 = cy; if (cy > cy1) cy1 = cy;
      if (cz < cz0) cz0 = cz; if (cz > cz1) cz1 = cz;
    }
    bmin[node * 3] = x0; bmin[node * 3 + 1] = y0; bmin[node * 3 + 2] = z0;
    bmax[node * 3] = x1; bmax[node * 3 + 1] = y1; bmax[node * 3 + 2] = z1;
    const count = hi - lo;
    if (count <= 6) {
      this.start[node] = lo; this.count[node] = count; this.left[node] = -1; this.right[node] = -1;
      return node;
    }
    const ex = cx1 - cx0, ey = cy1 - cy0, ez = cz1 - cz0;
    const axis = ex >= ey && ex >= ez ? 0 : (ey >= ez ? 1 : 2);
    const mid = (lo + hi) >> 1;
    // quickselect (nth element) by centroid on the chosen axis
    let l = lo, r = hi - 1, k = mid;
    while (l < r) {
      const pivot = cent[idx[(l + r) >> 1] * 3 + axis];
      let i = l, j = r;
      while (i <= j) {
        while (cent[idx[i] * 3 + axis] < pivot) i++;
        while (cent[idx[j] * 3 + axis] > pivot) j--;
        if (i <= j) { const t = idx[i]; idx[i] = idx[j]; idx[j] = t; i++; j--; }
      }
      if (k <= j) r = j; else if (k >= i) l = i; else break;
    }
    this.start[node] = 0; this.count[node] = 0;
    const lc = this._build(lo, mid, idx);
    const rc = this._build(mid, hi, idx);
    this.left[node] = lc; this.right[node] = rc;
    return node;
  }

  /* returns true if any box (other than `skip`) is hit by the ray before tMax */
  anyHit(ox, oy, oz, dx, dy, dz, tMax, skip) {
    if (this.n === 0 || tMax <= 0) return false;
    const ix = 1 / dx, iy = 1 / dy, iz = 1 / dz;
    const bmin = this.bmin, bmax = this.bmax, left = this.left, right = this.right;
    const start = this.start, count = this.count, boxes = this.boxes, stack = this.stack;
    let sp = 0;
    stack[sp++] = 0;
    while (sp > 0) {
      const node = stack[--sp];
      const n3 = node * 3;
      let a = (bmin[n3] - ox) * ix, b = (bmax[n3] - ox) * ix;
      let t0 = a < b ? a : b, t1 = a < b ? b : a;
      a = (bmin[n3 + 1] - oy) * iy; b = (bmax[n3 + 1] - oy) * iy;
      let lo = a < b ? a : b, hi = a < b ? b : a;
      if (lo > t0) t0 = lo; if (hi < t1) t1 = hi;
      a = (bmin[n3 + 2] - oz) * iz; b = (bmax[n3 + 2] - oz) * iz;
      lo = a < b ? a : b; hi = a < b ? b : a;
      if (lo > t0) t0 = lo; if (hi < t1) t1 = hi;
      if (t0 > t1 || t1 < 0 || t0 > tMax) continue;
      const c = count[node];
      if (c > 0) {
        const s = start[node], e = s + c;
        for (let i = s; i < e; i++) {
          if (i === skip) continue;
          const bi = i * 6;
          a = (boxes[bi] - ox) * ix; b = (boxes[bi + 3] - ox) * ix;
          t0 = a < b ? a : b; t1 = a < b ? b : a;
          a = (boxes[bi + 1] - oy) * iy; b = (boxes[bi + 4] - oy) * iy;
          lo = a < b ? a : b; hi = a < b ? b : a;
          if (lo > t0) t0 = lo; if (hi < t1) t1 = hi;
          a = (boxes[bi + 2] - oz) * iz; b = (boxes[bi + 5] - oz) * iz;
          lo = a < b ? a : b; hi = a < b ? b : a;
          if (lo > t0) t0 = lo; if (hi < t1) t1 = hi;
          if (t0 <= t1 && t1 >= 0 && t0 <= tMax) return true;
        }
      } else {
        stack[sp++] = left[node];
        stack[sp++] = right[node];
      }
    }
    return false;
  }
}

/* ------------------------------------------------------------------ *
 *  Dynamic-root discovery
 * ------------------------------------------------------------------ */

export function collectDynamicRoots({ world = {}, robot, pickables, dynamicRoots = [], scene } = {}) {
  const out = [];
  const seen = new Set();
  const add = (o) => {
    if (!o || !o.isObject3D || seen.has(o)) return;
    seen.add(o); out.push(o);
  };
  if (Array.isArray(dynamicRoots)) for (const o of dynamicRoots) add(o);
  else add(dynamicRoots);
  if (Array.isArray(world.dynamicRoots)) for (const o of world.dynamicRoots) add(o);
  else add(world.dynamicRoots);

  // robot (explicit arg, world.robot, or the known scene-graph name as a fallback)
  const rb = robot || world.robot;
  if (rb) add(rb.isObject3D ? rb : rb.root);
  if (scene && out.length === 0) {
    const named = scene.getObjectByName('LeneoL01');
    if (named) add(named);
  }
  if (scene) { const named = scene.getObjectByName('LeneoL01'); if (named && !seen.has(named)) add(named); }

  // pickables: group + fake shadow blob
  for (const src of [pickables, world.pickables, world.grabProps]) {
    if (!Array.isArray(src)) continue;
    for (const p of src) {
      if (!p) continue;
      if (p.isObject3D) add(p);
      else { add(p.group); add(p.blob); }
    }
  }

  // elevator: sliding doors (and anything door-ish in the returned handles)
  const el = world.elevator;
  if (el && typeof el === 'object') {
    for (const k of ['door4', 'gLeft', 'gRight', 'door', 'door1', 'door4F', 'door1F', 'leftDoor', 'rightDoor']) add(el[k]);
    for (const k of Object.keys(el)) {
      const o = el[k];
      if (!o || !o.isObject3D) continue;
      const label = k + ' ' + (o.name || '');
      if (/door|slid|gate/i.test(label) && !/car|cabin/i.test(label)) add(o);
    }
    if (el.tower && el.tower.isObject3D) {
      for (const c of el.tower.children || []) {
        if (c && c.isObject3D && /door|gate/i.test(c.name || '') && !/car|cabin/i.test(c.name || '')) add(c);
      }
    }
  }

  // bin lids
  const handles = world.outdoor && world.outdoor.binHandles;
  if (handles) {
    const list = Array.isArray(handles) ? handles : Object.values(handles);
    for (const h of list) if (h) { add(h.lid || h.lidGroup || h.top); }
  }
  return out;
}

/* ------------------------------------------------------------------ *
 *  Renderer configuration helper (optional; installLightBake also applies
 *  the same settings unless applyRendererSettings:false).
 * ------------------------------------------------------------------ */

export function configureLightRenderer(renderer, options = {}) {
  const s = { ...DEFAULT_SETTINGS, ...(options.settings || {}) };
  renderer.shadowMap.enabled = false;
  renderer.toneMapping = toneMappingFor(s.toneMapping);
  if (options.exposure !== undefined) renderer.toneMappingExposure = options.exposure;
  else if (s.exposure !== undefined) renderer.toneMappingExposure = s.exposure;
  if (renderer.outputColorSpace !== undefined) renderer.outputColorSpace = THREE.SRGBColorSpace;
  if (options.pixelRatio !== undefined) renderer.setPixelRatio(Math.min(options.pixelRatio, s.maxPixelRatio));
  if (renderer.info) renderer.info.autoReset = true;
  return renderer;
}

function toneMappingFor(name) {
  switch (name) {
    case 'agx': return THREE.AgXToneMapping;
    case 'neutral': return THREE.NeutralToneMapping;
    case 'reinhard': return THREE.ReinhardToneMapping;
    case 'linear': return THREE.LinearToneMapping;
    case 'aces':
    default: return THREE.ACESFilmicToneMapping;
  }
}

/* ------------------------------------------------------------------ *
 *  Texture canonicalisation: bake the texture repeat/offset matrix into
 *  UVs, share one identity-transform clone per source image.  Materials
 *  that only differ by tint / repeat can then share a batch.
 * ------------------------------------------------------------------ */

function makeTextureCanon(ctx) {
  const cache = new Map();
  return function canonical(map) {
    const src = map.source || map.image || map;
    const sid = src.uuid || src.id || 'img';
    const sig = [sid, map.wrapS, map.wrapT, map.colorSpace || '', map.flipY ? 1 : 0, map.minFilter, map.magFilter,
      map.generateMipmaps ? 1 : 0, map.premultiplyAlpha ? 1 : 0, map.channel || 0].join('~');
    let c = cache.get(sig);
    if (c) return c;
    const tex = map.clone();
    tex.repeat.set(1, 1);
    tex.offset.set(0, 0);
    tex.rotation = 0;
    tex.center.set(0, 0);
    tex.matrixAutoUpdate = false;
    tex.matrix.identity();
    tex.needsUpdate = true;
    if (ctx.renderer) {
      const maxAniso = ctx.renderer.capabilities ? ctx.renderer.capabilities.getMaxAnisotropy() : 8;
      tex.anisotropy = Math.min(map.anisotropy || 8, maxAniso);
    }
    tex.name = 'LB_' + (map.name || sid);
    c = { id: cache.size + 1, tex };
    cache.set(sig, c);
    ctx.textures.push(tex);
    return c;
  };
}

/* ------------------------------------------------------------------ *
 *  Sky: replace the PMREM/Sky-shader sphere with a cheap vertex-coloured
 *  gradient dome (kept on the same object so world.sky.visible still works).
 * ------------------------------------------------------------------ */

function replaceSky(sky, sunDir, ctx) {
  if (!sky || !sky.isMesh || !sky.material) return false;
  const mat = sky.material;
  if (!mat.isShaderMaterial && !mat.isRawShaderMaterial) return false;
  if (sky.userData && sky.userData.__lightbakeSky) return true;
  const s = ctx.settings;
  const col = s.skyColors;
  const top = col.top.map(s2l), hor = col.horizon.map(s2l), warm = col.horizonWarm.map(s2l), below = col.below.map(s2l), glow = col.sunGlow.map(s2l);
  const geo = new THREE.SphereGeometry(s.skyRadius, 32, 16);
  const pos = geo.attributes.position;
  const colors = new Float32Array(pos.count * 3);
  const sunXZ = Math.hypot(sunDir.x, sunDir.z) || 1;
  const sxz = sunDir.x / sunXZ, szz = sunDir.z / sunXZ;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
    const len = Math.hypot(x, y, z) || 1;
    const dx = x / len, dy = y / len, dz = z / len;
    let r, g, b;
    if (dy >= 0) {
      const k = Math.pow(1 - Math.min(dy, 1), 1.7);
      // warm horizon only in the sun's half of the sky
      const hlen = Math.hypot(dx, dz) || 1;
      const az = Math.pow(Math.max(0, (dx / hlen) * sxz + (dz / hlen) * szz), 2.0);
      const hr = hor[0] + (warm[0] - hor[0]) * az;
      const hg = hor[1] + (warm[1] - hor[1]) * az;
      const hb = hor[2] + (warm[2] - hor[2]) * az;
      r = top[0] + (hr - top[0]) * k;
      g = top[1] + (hg - top[1]) * k;
      b = top[2] + (hb - top[2]) * k;
    } else {
      const k = Math.pow(-dy, 0.55);
      r = hor[0] + (below[0] - hor[0]) * k;
      g = hor[1] + (below[1] - hor[1]) * k;
      b = hor[2] + (below[2] - hor[2]) * k;
    }
    // soft glow around the sun
    const sd = Math.max(0, dx * sunDir.x + dy * sunDir.y + dz * sunDir.z);
    const gl = Math.pow(sd, 5) * 0.35 + Math.pow(sd, 48) * 0.75;
    r += glow[0] * gl; g += glow[1] * gl; b += glow[2] * gl;
    colors[i * 3] = r; colors[i * 3 + 1] = g; colors[i * 3 + 2] = b;
  }
  geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  const domeMat = new THREE.MeshBasicMaterial({
    vertexColors: true, side: THREE.BackSide, depthWrite: false, depthTest: true,
    toneMapped: false, fog: false, name: 'LB_sky_dome',
  });
  const oldGeo = sky.geometry;
  sky.geometry = geo;
  sky.material = domeMat;
  sky.scale.set(1, 1, 1);
  sky.position.set(0, 0, 0);
  sky.rotation.set(0, 0, 0);
  sky.frustumCulled = false;
  sky.renderOrder = -1000;
  sky.name = sky.name || 'Sky';
  sky.userData = sky.userData || {};
  sky.userData.__lightbakeSky = true;
  sky.userData.oldGeometryDisposed = false;
  if (oldGeo && oldGeo !== geo) { try { oldGeo.dispose(); } catch (e) { /* ignore */ } sky.userData.oldGeometryDisposed = true; }
  try { mat.dispose(); } catch (e) { /* ignore */ }
  ctx.skyReplaced = true;
  return true;
}

/* ================================================================== *
 *  installLightBake — the one call main.js needs.
 * ================================================================== */

export async function installLightBake(options = {}) {
  const T0 = now();
  const scene = options.scene;
  const renderer = options.renderer;
  if (!scene || !renderer) throw new Error('installLightBake({scene, renderer, ...}) is required');
  const world = options.world || {};
  const settings = { ...DEFAULT_SETTINGS, ...(options.settings || {}) };
  if (options.settings && options.settings.env) settings.env = { ...DEFAULT_SETTINGS.env, ...options.settings.env };
  if (options.settings && options.settings.skyColors) settings.skyColors = { ...DEFAULT_SETTINGS.skyColors, ...options.settings.skyColors };
  const progress = typeof options.progress === 'function' ? options.progress : () => {};
  const warnings = [];
  const yieldFrame = () => new Promise((r) => setTimeout(r, 0));
  let lastYield = now();
  const maybeYield = async () => { if (now() - lastYield > 28) { await yieldFrame(); lastYield = now(); } };

  const report = {
    version: 1,
    startedAt: new Date().toISOString(),
    phases: {}, source: {}, result: {}, dynamic: {}, lights: {}, settings, warnings,
  };
  progress(0, '光照烘焙 · 收集场景');
  await yieldFrame();

  scene.updateMatrixWorld(true);

  /* ---------------- 1. constants / lighting environment ---------------- */

  const sunObj = options.sun || world.sun || null;
  const hemiObj = options.hemi || world.hemi || null;
  let sunDir;
  if (options.sunDir && options.sunDir.isVector3) sunDir = options.sunDir.clone().normalize();
  else if (world.sunDir && world.sunDir.isVector3) sunDir = world.sunDir.clone().normalize();
  else if (sunObj && sunObj.target) {
    const sp = new THREE.Vector3(), tp = new THREE.Vector3();
    sunObj.getWorldPosition(sp); sunObj.target.getWorldPosition(tp);
    sunDir = sp.sub(tp).normalize();
  } else sunDir = new THREE.Vector3(-0.69, 0.215, 0.57).normalize();
  if (sunDir.y < 0) sunDir.negate();

  const wb = settings.whiteBalance || {};
  const sunColor = wbClamp(sunObj ? [sunObj.color.r, sunObj.color.g, sunObj.color.b] : [1.0, 0.72, 0.49], wb.sun);
  const sunIntensity = sunObj ? sunObj.intensity : 2.35;
  const sunK = (settings.sunGain * sunIntensity) * INV_PI;
  const sunR = sunColor[0] * sunK, sunG = sunColor[1] * sunK, sunB = sunColor[2] * sunK;

  const hemiSky = hemiObj ? [hemiObj.color.r, hemiObj.color.g, hemiObj.color.b] : [0.36, 0.50, 0.72];
  const hemiGround = wbClamp(hemiObj ? [hemiObj.groundColor.r, hemiObj.groundColor.g, hemiObj.groundColor.b] : [0.46, 0.23, 0.13], wb.hemiGround);
  const hemiIntensity = hemiObj ? hemiObj.intensity : 0.42;
  const hiK = hemiIntensity * settings.hemiGain * INV_PI;
  const ambBase = settings.ambBase;
  // ambient radiance (per albedo) as a linear function of t = 0.5+0.5*N.y
  const aDownR = hemiGround[0] * hiK + ambBase[0] * settings.ambientGain;
  const aDownG = hemiGround[1] * hiK + ambBase[1] * settings.ambientGain;
  const aDownB = hemiGround[2] * hiK + ambBase[2] * settings.ambientGain;
  const aUpR = hemiSky[0] * hiK + ambBase[0] * settings.ambientGain * 0.96;
  const aUpG = hemiSky[1] * hiK + ambBase[1] * settings.ambientGain * 0.96;
  const aUpB = hemiSky[2] * hiK + ambBase[2] * settings.ambientGain * 0.96;

  // reflection environment palette (linear)
  const envPal = settings.env;
  const envZen = envPal.zenith, envHor = envPal.horizon, envGnd = envPal.ground, envSun = envPal.sunGlow;
  const envCeil = envPal.ceilingGlow || [0, 0, 0];
  const envFn = (dx, dy, dz, out) => {
    let r, g, b;
    if (dy >= 0) {
      const k = Math.pow(Math.min(dy, 1), 0.62);
      r = envHor[0] + (envZen[0] - envHor[0]) * k;
      g = envHor[1] + (envZen[1] - envHor[1]) * k;
      b = envHor[2] + (envZen[2] - envHor[2]) * k;
    } else {
      const k = Math.pow(Math.min(-dy, 1), 0.5);
      r = envHor[0] + (envGnd[0] - envHor[0]) * k;
      g = envHor[1] + (envGnd[1] - envHor[1]) * k;
      b = envHor[2] + (envGnd[2] - envHor[2]) * k;
    }
    const sd = dx * sunDir.x + dy * sunDir.y + dz * sunDir.z;
    if (sd > 0) {
      const g1 = Math.pow(sd, 10) * 0.42 + Math.pow(sd, 96) * 1.8;
      r += envSun[0] * g1; g += envSun[1] * g1; b += envSun[2] * g1;
    }
    // indoor overhead bounce: a broad soft pool of practical light around the zenith so
    // floor sheen, marble, brass and glass reflect the *room*, not just an outdoor sky.
    if (dy > 0.18) {
      const cg = Math.pow(Math.min(1, (dy - 0.18) / 0.82), 1.6) * 0.72;
      r += envCeil[0] * cg; g += envCeil[1] * cg; b += envCeil[2] * cg;
    }
    out[0] = r; out[1] = g; out[2] = b;
  };
  const envOut = [0, 0, 0];
  let camPos = envPal.cam;
  if (options.camera && options.camera.getWorldPosition) {
    const cw = options.camera.getWorldPosition(new THREE.Vector3());
    camPos = [cw.x, cw.y, cw.z];
  }
  const camX = camPos[0], camY = camPos[1], camZ = camPos[2];

  /* ---------------- 2. dynamic roots / isolation roots ---------------- */

  const dynRoots = collectDynamicRoots({
    world, robot: options.robot, pickables: options.pickables,
    dynamicRoots: options.dynamicRoots, scene,
  });
  const dynSet = new Set(dynRoots);

  // "own" roots are baked separately and their merged mesh is parented back
  // under the original root: ceilingGroup (cut-away toggle), elevator cars.
  const ownRoots = [];
  const ownSet = new Set();
  const addOwn = (o) => {
    if (!o || !o.isObject3D || ownSet.has(o) || dynSet.has(o)) return;
    if ([...dynSet].some((d) => isAncestor(d, o))) return;
    ownSet.add(o); ownRoots.push(o);
  };
  for (const o of options.keepRoots || options.ownRoots || []) addOwn(o);
  addOwn(world.ceilingGroup);
  if (options.autoElevatorCars !== false && world.elevator) {
    for (const k of Object.keys(world.elevator)) {
      const o = world.elevator[k];
      if (!o || !o.isObject3D) continue;
      if (/car|cabin|轿/i.test(k + ' ' + (o.name || '')) && !/door/i.test(k + ' ' + (o.name || ''))) addOwn(o);
    }
  }
  // drop roots nested inside another own root
  for (let i = ownRoots.length - 1; i >= 0; i--) {
    const o = ownRoots[i];
    if (ownRoots.some((p) => p !== o && isAncestor(p, o))) { ownSet.delete(o); ownRoots.splice(i, 1); }
  }

  /* ---------------- 3. collect static meshes ---------------- */

  const staticList = [];        // { mesh, mat, ownRoot, occIdx }
  const miscList = [];          // meshes we cannot batch (multi-material / instanced / custom materials) -> Lambert
  const dynExtra = [];          // userData.dynamic objects found while traversing
  const ownFound = new Set();
  let sourceMeshes = 0, sourceTris = 0;
  const sourceMats = new Set();
  scene.traverse((o) => {
    if (o.isMesh || o.isInstancedMesh || o.isSprite || o.isLine || o.isPoints) {
      sourceMeshes++;
      const g = o.geometry;
      if (g) {
        if (g.index) sourceTris += g.index.count / 3;
        else if (g.attributes && g.attributes.position) sourceTris += g.attributes.position.count / 3;
      }
      if (o.material) { if (Array.isArray(o.material)) for (const m of o.material) m && sourceMats.add(m); else sourceMats.add(o.material); }
    }
  });
  report.source = { meshes: sourceMeshes, triangles: Math.round(sourceTris) || 0, materials: sourceMats.size, textures: 0 };

  const handleMesh = (mesh, ownRoot) => {
    if (mesh.userData && mesh.userData.dynamic === true) { dynExtra.push(mesh); return; }
    if (mesh.userData && mesh.userData.noBake === true) return;
    const mat = mesh.material;
    const basic = mat && mat.isMeshBasicMaterial === true;
    const pbr = mat && mat.isMeshStandardMaterial === true;
    if (mesh.isInstancedMesh || Array.isArray(mat) || !mat || mat.isShaderMaterial || mat.isRawShaderMaterial || (!basic && !pbr)) {
      miscList.push({ mesh, ownRoot: ownRoot || null }); return;
    }
    if (mat.visible === false) return;
    if (mat.transparent && mat.opacity <= 0.004) return;
    staticList.push({ mesh, mat, ownRoot: ownRoot || null, occIdx: -1 });
  };

  const visit = (obj, ownRoot) => {
    if (obj === scene) { for (const c of scene.children.slice()) visit(c, null); return; }
    if (!ownRoot) {
      if (dynSet.has(obj)) return;
      if (obj.userData && obj.userData.dynamic === true) { dynExtra.push(obj); return; }
      if (obj.userData && obj.userData.noBake === true) return;
      if (ownSet.has(obj)) { ownFound.add(obj); for (const c of obj.children.slice()) visit(c, obj); return; }
      if (obj.visible === false) return;
    } else {
      if (obj !== ownRoot && obj.visible === false) return;
      if (obj !== ownRoot && obj.userData && obj.userData.noBake === true) return;
      if (obj !== ownRoot && obj.userData && obj.userData.dynamic === true) { dynExtra.push(obj); return; }
    }
    if (obj.isMesh || obj.isInstancedMesh || obj.isSprite || obj.isLine || obj.isPoints) {
      if (obj.isSprite || obj.isLine || obj.isPoints) return;
      handleMesh(obj, ownRoot); return;
    }
    for (const c of obj.children.slice()) visit(c, ownRoot);
  };
  visit(scene, null);

  // any dynamic-flagged object discovered during traversal becomes a dynamic root
  for (const o of dynExtra) {
    if (!dynSet.has(o)) {
      let covered = false;
      for (const d of dynSet) if (d === o || isAncestor(d, o)) { covered = true; break; }
      if (!covered) { dynSet.add(o); dynRoots.push(o); }
    }
  }
  for (const o of ownRoots) if (!ownFound.has(o)) warnings.push('own root not found under scene: ' + (o.name || o.type));

  /* ---------------- 4. practical lights ---------------- */

  const allLights = [];
  scene.traverse((o) => { if (o.isLight) allLights.push(o); });
  const worldV = new THREE.Vector3();
  const lTargetV = new THREE.Vector3();
  const pointLights = [];
  const fillLights = [];
  const bakedLights = [];
  const keptLights = [];
  let hemiCount = 0, dirCount = 0;
  for (const l of allLights) {
    if (l === sunObj) { dirCount++; continue; }
    if (l === hemiObj) { hemiCount++; continue; }
    // lights inside a dynamic root stay alive (e.g. the robot's own little glow)
    let insideDyn = false;
    for (const d of dynSet) if (d === l || isAncestor(d, l)) { insideDyn = true; break; }
    if (insideDyn) { keptLights.push(l); continue; }
    if (l.intensity <= 0) { l.visible = false; continue; }
    l.getWorldPosition(worldV);
    const col = wbClamp([l.color.r, l.color.g, l.color.b], l.isDirectionalLight ? wb.fill : wb.practical);
    const gain = l.isDirectionalLight ? settings.fillGain : settings.pointGain;
    if (l.isDirectionalLight) {
      const td = l.target ? (l.target.getWorldPosition(lTargetV), lTargetV.clone().sub(worldV).normalize()) : new THREE.Vector3(0, -1, 0);
      const k = l.intensity * gain * INV_PI;
      fillLights.push({ x: td.x, y: td.y, z: td.z, r: col[0] * k, g: col[1] * k, b: col[2] * k });
      bakedLights.push(l);
    } else if (l.isPointLight || l.isSpotLight) {
      const k = l.intensity * gain * INV_PI;
      const dist = l.distance || 0;
      const p = { x: worldV.x, y: worldV.y, z: worldV.z, r: col[0] * k, g: col[1] * k, b: col[2] * k, dist, dist2: dist * dist, decay: l.decay === undefined ? 2 : l.decay, spot: false };
      if (l.isSpotLight) {
        p.spot = true;
        const tgt = l.target ? l.target.getWorldPosition(lTargetV) : worldV;
        const dx = tgt.x - worldV.x, dy = tgt.y - worldV.y, dz = tgt.z - worldV.z;
        const dl = Math.hypot(dx, dy, dz) || 1;
        p.dx = dx / dl; p.dy = dy / dl; p.dz = dz / dl;
        p.coneCos = Math.cos(l.angle || 0.6);
        p.penCos = Math.cos((l.angle || 0.6) * (1 - (l.penumbra === undefined ? 0 : l.penumbra)));
      }
      pointLights.push(p);
      bakedLights.push(l);
    } else {
      // RectAreaLight / others: no baked support, just switch off and mention it
      bakedLights.push(l);
      warnings.push('unsupported light type switched off: ' + l.type);
    }
  }
  // hemisphere lights other than the main one: fold into ambient? just switch off (rare)
  for (const l of allLights) {
    if (l.isHemisphereLight && l !== hemiObj) { if (!bakedLights.includes(l)) { bakedLights.push(l); warnings.push('extra HemisphereLight switched off'); } }
  }
  report.lights = {
    sun: sunObj ? 1 : 0, hemisphere: hemiObj ? 1 : 0,
    points: pointLights.length, fills: fillLights.length,
    baked: bakedLights.length, kept: keptLights.length,
    sunDir: [sunDir.x, sunDir.y, sunDir.z],
    sunIntensity, sunColor, hemiIntensity,
    hemiSky, hemiGround,
  };

  /* ---------------- 5. occluders + BVH ---------------- */

  const occBoxes = [];
  const occMeshInfo = []; // for diagnostics
  for (const item of staticList) {
    if (item.ownRoot) continue;                    // ceiling / lift cars: not occluders of the main bake
    const mat = item.mat;
    if (!mat.isMeshStandardMaterial) continue;     // Basic = decals, bulbs, labels, far skyline cards
    if (mat.transparent || mat.opacity < 0.9 || mat.alphaTest > 0.05) continue;
    if ((mat.emissive.r + mat.emissive.g + mat.emissive.b) * (mat.emissiveIntensity === undefined ? 1 : mat.emissiveIntensity) >= settings.emissiveThreshold) continue;
    if ((mat.metalness || 0) >= settings.metalnessThreshold) continue;
    const mesh = item.mesh;
    if (mesh.userData && mesh.userData.noOccluder === true) continue;
    const geo = mesh.geometry;
    if (!geo) continue;
    if (!geo.boundingBox) { try { geo.computeBoundingBox(); } catch (e) { continue; } }
    if (!geo.boundingBox) continue;
    const bb = geo.boundingBox;
    const sx = (bb.max.x - bb.min.x) * mesh.matrixWorld.getMaxScaleOnAxis();
    const sy = (bb.max.y - bb.min.y) * mesh.matrixWorld.getMaxScaleOnAxis();
    const sz = (bb.max.z - bb.min.z) * mesh.matrixWorld.getMaxScaleOnAxis();
    const maxDim = Math.max(sx, sy, sz), minDim = Math.min(sx, sy, sz);
    if (maxDim < 0.06 || minDim < 0.016) continue;
    if (mesh.castShadow === false && maxDim < 0.62) continue;
    const box = bb.clone().applyMatrix4(mesh.matrixWorld);
    const arr = [box.min.x, box.min.y, box.min.z, box.max.x, box.max.y, box.max.z];
    item.occIdx = occBoxes.length;
    occBoxes.push(arr);
    occMeshInfo.push(mesh.name || mesh.uuid);
  }
  const tree = new AABBTree(occBoxes);
  const occNames = new Set(occMeshInfo);
  report.result.occluders = occBoxes.length;

  /* ---------------- 6. bake geometry ---------------- */

  const ctx = {
    settings, renderer, scene,
    tree, sunDir, sunSamples: settings.sunSamples, sunSoftness: settings.sunSoftness,
    sunR, sunG, sunB, fills: fillLights, points: pointLights,
    camX, camY, camZ, envFn, envOut,
    aDownR, aDownG, aDownB, aUpR, aUpG, aUpB,
    shadowBias: settings.shadowBias, sunMaxDist: settings.sunMaxDist,
    aoOn: !!settings.ao && settings.aoSamples > 0, aoSamples: settings.aoSamples, aoRadius: settings.aoRadius,
    aoStrength: settings.aoStrength, aoPointStrength: settings.aoPointStrength,
    pointShadows: !!settings.pointShadows, pointNearBias: settings.pointNearBias, pointMinStrength: settings.pointMinStrength,
    matInfo: new Map(), canonicalTexture: null, textures: [], buckets: new Map(),
    ownIds: new Map(), ownRoots, skyReplaced: false,
  };
  ctx.canonicalTexture = makeTextureCanon(ctx);
  for (let i = 0; i < ownRoots.length; i++) ctx.ownIds.set(ownRoots[i], i + 1);

  // sun tangent frame for the soft-shadow disk
  const sunT = new THREE.Vector3(), sunBv = new THREE.Vector3();
  {
    const up = Math.abs(sunDir.y) < 0.9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);
    sunT.crossVectors(up, sunDir).normalize();
    sunBv.crossVectors(sunDir, sunT).normalize();
  }
  const sunTx = sunT.x, sunTy = sunT.y, sunTz = sunT.z, sunBx = sunBv.x, sunBy = sunBv.y, sunBz = sunBv.z;
  const nSamples = Math.max(1, Math.round(settings.sunSamples));
  // precomputed soft-shadow offsets (disk sampling, golden-angle spiral)
  const sunOff = new Float32Array(nSamples * 2);
  for (let i = 0; i < nSamples; i++) {
    const a = i * 2.399963229728653;
    const rr = nSamples === 1 ? 0 : Math.sqrt((i + 0.5) / nSamples) * settings.sunSoftness;
    sunOff[i * 2] = Math.cos(a) * rr;
    sunOff[i * 2 + 1] = Math.sin(a) * rr;
  }

  const infoFor = (mat) => {
    let info = ctx.matInfo.get(mat);
    if (info) return info;
    const s = settings;
    const isBasic = mat.isMeshBasicMaterial === true;
    const albedo = [mat.color.r, mat.color.g, mat.color.b];
    let mode, rough = 0.8, metal = 0, emis = null, emisI = 1;
    if (isBasic) {
      mode = (mat.transparent && mat.toneMapped === false) ? 'blob' : 'unlit';
    } else {
      rough = mat.roughness === undefined ? 0.8 : mat.roughness;
      metal = mat.metalness === undefined ? 0 : mat.metalness;
      const em = mat.emissive;
      emisI = mat.emissiveIntensity === undefined ? 1 : mat.emissiveIntensity;
      const emMax = Math.max(em.r, em.g, em.b) * emisI;
      if (emMax >= s.emissiveThreshold) { mode = 'emissive'; emis = [em.r, em.g, em.b]; }
      else if (mat.transparent) mode = rough >= s.translucentRoughness ? 'lit' : 'glass';
      else if (metal >= s.metalnessThreshold) mode = 'metal';
      else mode = 'lit';
    }
    let srcMap = null;
    if (mode === 'emissive') srcMap = mat.emissiveMap || mat.map || null;
    else if (mode === 'blob' || mode === 'unlit') srcMap = mat.map || null;
    else srcMap = mat.map || null;
    let canon = null, uvMat = null;
    if (srcMap) {
      canon = ctx.canonicalTexture(srcMap);
      if (srcMap.matrixAutoUpdate !== false) srcMap.updateMatrix();
      if (srcMap.matrix) uvMat = Array.from(srcMap.matrix.elements);
    }
    info = { mode, albedo, rough, metal, emis, emisI, canon, uvMat, hasEmisMap: !!(mode === 'emissive' && mat.emissiveMap) };
    ctx.matInfo.set(mat, info);
    return info;
  };

  const buckets = ctx.buckets;
  function bucketFor(mat, info, item) {
    const side = mat.side === undefined ? 0 : mat.side;
    const transparent = !!mat.transparent;
    const depthWrite = mat.depthWrite !== false;
    const depthTest = mat.depthTest !== false;
    const alphaTest = mat.alphaTest || 0;
    const toneMapped = mat.toneMapped !== false;
    const fog = mat.fog !== false;
    const blending = mat.blending === undefined ? 1 : mat.blending;
    const premult = mat.premultipliedAlpha ? 1 : 0;
    const poly = mat.polygonOffset ? 1 : 0;
    const renderOrder = item.mesh.renderOrder || 0;
    const ownId = item.ownRoot ? (ctx.ownIds.get(item.ownRoot) || 1) : 0;
    const mapId = info.canon ? info.canon.id : 0;
    const key = [mapId, side, transparent ? 1 : 0, depthWrite ? 1 : 0, depthTest ? 1 : 0, alphaTest, toneMapped ? 1 : 0, fog ? 1 : 0, blending, premult, poly, mat.polygonOffsetFactor || 0, mat.polygonOffsetUnits || 0, renderOrder, ownId].join('|');
    let b = buckets.get(key);
    if (b) return b;
    b = {
      key, mapId, canon: info.canon, alpha: transparent, transparent, side, depthWrite, depthTest, alphaTest,
      toneMapped, fog, blending, premult, poly, renderOrder,
      polygonOffsetFactor: mat.polygonOffsetFactor || 0, polygonOffsetUnits: mat.polygonOffsetUnits || 0,
      ownRoot: item.ownRoot || null, chunks: [], tris: 0, verts: 0, meshes: 0, modes: {},
    };
    buckets.set(key, b);
    return b;
  }

  function makeEvaluator(info, occIdx) {
    const mode = info.mode;
    const ar = info.albedo[0], ag = info.albedo[1], ab = info.albedo[2];
    const isMetal = mode === 'metal';
    const shadowBias = settings.shadowBias;
    const treeX = tree;

    const ambient = (ny) => {
      // returns nothing; fills closure vars ar_/ag_/ab_
      const t = 0.5 + 0.5 * ny;
      ambR = aDownR + (aUpR - aDownR) * t;
      ambG = aDownG + (aUpG - aDownG) * t;
      ambB = aDownB + (aUpB - aDownB) * t;
    };
    let ambR = 0, ambG = 0, ambB = 0;

    const sunVis = (px, py, pz, nx, ny, nz, ox, oy, oz) => {
      if (nSamples === 1) return treeX.anyHit(ox, oy, oz, sunDir.x, sunDir.y, sunDir.z, settings.sunMaxDist, occIdx) ? 0 : 1;
      const rot = hash3(px * 1.31, py * 1.71, pz * 1.13) * TAU;
      let hits = 0;
      for (let i = 0; i < nSamples; i++) {
        const oi = i * 2;
        const c = Math.cos(rot + Math.atan2(sunOff[oi + 1], sunOff[oi]));
        // rotate the precomputed disk offset by the per-vertex random angle
        const rr = Math.hypot(sunOff[oi], sunOff[oi + 1]);
        const cs = Math.cos(rot + i * 2.399963229728653), sn = Math.sin(rot + i * 2.399963229728653);
        const a = rr * cs, b = rr * sn;
        let dx = sunDir.x + sunTx * a + sunBx * b;
        let dy = sunDir.y + sunTy * a + sunBy * b;
        let dz = sunDir.z + sunTz * a + sunBz * b;
        const il = 1 / Math.hypot(dx, dy, dz);
        dx *= il; dy *= il; dz *= il;
        if (treeX.anyHit(ox, oy, oz, dx, dy, dz, settings.sunMaxDist, occIdx)) hits++;
      }
      return 1 - hits / nSamples;
    };

    if (mode === 'unlit' || mode === 'blob') {
      return (v) => {
        v.r = ar * v.cr; v.g = ag * v.cg; v.b = ab * v.cb;
      };
    }

    if (mode === 'emissive') {
      const er = info.emis[0] * info.emisI * settings.emissiveGain;
      const eg = info.emis[1] * info.emisI * settings.emissiveGain;
      const eb = info.emis[2] * info.emisI * settings.emissiveGain;
      const ambK = info.hasEmisMap ? 0.35 : 1.0;
      return (v) => {
        ambient(v.ny);
        v.r = er + ar * ambR * ambK;
        v.g = eg + ag * ambG * ambK;
        v.b = eb + ab * ambB * ambK;
      };
    }

    if (mode === 'glass') {
      const gGain = settings.glassGain;
      return (v) => {
        const nx = v.nx, ny = v.ny, nz = v.nz;
        let vx = camX - v.px, vy = camY - v.py, vz = camZ - v.pz;
        const vl = 1 / (Math.hypot(vx, vy, vz) || 1);
        vx *= vl; vy *= vl; vz *= vl;
        const ndv = nx * vx + ny * vy + nz * vz;
        const rx = 2 * ndv * nx - vx, ry = 2 * ndv * ny - vy, rz = 2 * ndv * nz - vz;
        envFn(rx, ry, rz, envOut);
        const fres = 0.04 + 0.96 * Math.pow(1 - clamp01(ndv), 5);
        const k = gGain * (0.55 + 0.85 * fres);
        // sun glint (blinn) — glass does not do shadow rays, keep it subtle
        let hx = sunDir.x + vx, hy = sunDir.y + vy, hz = sunDir.z + vz;
        const hl = 1 / (Math.hypot(hx, hy, hz) || 1);
        const ndh = Math.max(0, (nx * hx + ny * hy + nz * hz) * hl);
        const glint = Math.pow(ndh, 90) * settings.glassSunGlint * settings.sunGain * sunIntensity;
        v.r = ar * envOut[0] * k + sunColor[0] * glint;
        v.g = ag * envOut[1] * k + sunColor[1] * glint;
        v.b = ab * envOut[2] * k + sunColor[2] * glint;
      };
    }

    if (mode === 'metal') {
      const rough = info.rough, mg = settings.metalGain;
      const gloss = 1 - rough;
      const specExp = 6 + 180 * gloss * gloss;
      const envScale = mg * (0.55 + 0.55 * gloss);
      return (v) => {
        const nx = v.nx, ny = v.ny, nz = v.nz;
        let vx = camX - v.px, vy = camY - v.py, vz = camZ - v.pz;
        const vl = 1 / (Math.hypot(vx, vy, vz) || 1);
        vx *= vl; vy *= vl; vz *= vl;
        const ndv = nx * vx + ny * vy + nz * vz;
        const rx = 2 * ndv * nx - vx, ry = 2 * ndv * ny - vy, rz = 2 * ndv * nz - vz;
        envFn(rx, ry, rz, envOut);
        let hx = sunDir.x + vx, hy = sunDir.y + vy, hz = sunDir.z + vz;
        const hl = 1 / (Math.hypot(hx, hy, hz) || 1);
        const ndh = Math.max(0, (nx * hx + ny * hy + nz * hz) * hl);
        let spec = 0;
        if (ndh > 0.15) {
          spec = Math.pow(ndh, specExp) * (0.55 + 1.2 * gloss);
          if (spec > 0.02) {
            // is the sun actually visible from this point?
            const ox = v.px + nx * shadowBias, oy = v.py + ny * shadowBias, oz = v.pz + nz * shadowBias;
            if (treeX.anyHit(ox, oy, oz, sunDir.x, sunDir.y, sunDir.z, settings.sunMaxDist, occIdx)) spec = 0;
          }
        }
        const sr = sunColor[0] * spec * settings.sunGain * sunIntensity;
        const sg = sunColor[1] * spec * settings.sunGain * sunIntensity;
        const sb = sunColor[2] * spec * settings.sunGain * sunIntensity;
        v.r = ar * (envOut[0] * envScale + sr);
        v.g = ag * (envOut[1] * envScale + sg);
        v.b = ab * (envOut[2] * envScale + sb);
      };
    }

    // ---- lit dielectric ----
    const rough = info.rough;
    const gloss = Math.max(0, 1 - rough);
    const useSpec = settings.specGain > 0 && (rough < 0.72);
    const specExp = 18 + 160 * gloss * gloss;
    const aoOn = ctx.aoOn;
    const aoSamples = ctx.aoSamples;
    const aoRadius = ctx.aoRadius;
    const aoStrength = ctx.aoStrength;
    const aoPointStrength = ctx.aoPointStrength;
    const pointShadows = ctx.pointShadows;
    const pointNearBias = ctx.pointNearBias;
    const pointMinStrength = ctx.pointMinStrength;
    const fills = ctx.fills;
    const points = ctx.points;
    const fillsN = fills.length, pointsN = points.length;
    const sunMaxDist = ctx.sunMaxDist;
    return (v) => {
      const px = v.px, py = v.py, pz = v.pz, nx = v.nx, ny = v.ny, nz = v.nz;
      let aoVis = 1;
      let ox = px + nx * shadowBias, oy = py + ny * shadowBias, oz = pz + nz * shadowBias;
      if (aoOn) {
        // tangent frame around N
        let hx, hy, hz;
        if (Math.abs(ny) < 0.9) { hx = 0; hy = 1; hz = 0; } else { hx = 1; hy = 0; hz = 0; }
        // t = normalize(cross(h, n))
        let tx = hy * nz - hz * ny, ty = hz * nx - hx * nz, tz = hx * ny - hy * nx;
        const tl = 1 / (Math.hypot(tx, ty, tz) || 1); tx *= tl; ty *= tl; tz *= tl;
        const bx = ny * tz - nz * ty, by = nz * tx - nx * tz, bz = nx * ty - ny * tx;
        const ax = px + nx * 0.028, ay = py + ny * 0.028, az = pz + nz * 0.028;
        let blocked = 0;
        for (let i = 0; i < aoSamples; i++) {
          const u1 = hash3(px * 0.91 + i * 7.13, py * 1.17 + i * 3.71, pz * 1.03 + i * 5.37);
          const u2 = hash3(px * 1.33 + i * 2.19, py * 0.87 + i * 6.41, pz * 1.51 + i * 4.03);
          const r = Math.sqrt(u1);
          const phi = TAU * u2;
          const lx = r * Math.cos(phi), ly = r * Math.sin(phi), lz = Math.sqrt(Math.max(0, 1 - u1));
          const dx = tx * lx + bx * ly + nx * lz;
          const dy = ty * lx + by * ly + ny * lz;
          const dz = tz * lx + bz * ly + nz * lz;
          if (treeX.anyHit(ax, ay, az, dx, dy, dz, aoRadius, -1)) blocked++;
        }
        aoVis = 1 - blocked / aoSamples;
      }
      ambient(ny);
      const aoA = 1 - aoStrength * (1 - aoVis);
      const aoP = 1 - aoPointStrength * (1 - aoVis);
      let lr = ambR * aoA, lg = ambG * aoA, lb = ambB * aoA;

      // secondary sky fill directional lights (no shadow)
      for (let i = 0; i < fillsN; i++) {
        const f = fills[i];
        const ndl = nx * f.x + ny * f.y + nz * f.z;
        if (ndl > 0) { lr += f.r * ndl; lg += f.g * ndl; lb += f.b * ndl; }
      }

      // sun (soft shadow, N·L + jittered visibility)
      const sndl = nx * sunDir.x + ny * sunDir.y + nz * sunDir.z;
      if (sndl > 0) {
        const vis = sunVis(px, py, pz, nx, ny, nz, ox, oy, oz);
        if (vis > 0) {
          const k = sndl * vis;
          lr += sunR * k; lg += sunG * k; lb += sunB * k;
        }
      }

      // practical point lights + shadow rays
      for (let i = 0; i < pointsN; i++) {
        const p = points[i];
        let lx = p.x - px, ly = p.y - py, lz = p.z - pz;
        const d2 = lx * lx + ly * ly + lz * lz;
        if (d2 < 1e-4) continue;
        if (p.dist2 > 0 && d2 > p.dist2) continue;
        const d = Math.sqrt(d2), inv = 1 / d;
        lx *= inv; ly *= inv; lz *= inv;
        const ndl = nx * lx + ny * ly + nz * lz;
        if (ndl <= 0) continue;
        let atten = 1 / Math.max(Math.pow(d, p.decay), 0.01);
        if (p.dist > 0) {
          const q = d / p.dist; const q2 = q * q; const cut = 1 - q2 * q2;
          atten *= cut * cut;
        }
        if (p.spot) {
          const cd = -(lx * p.dx + ly * p.dy + lz * p.dz);
          if (cd <= p.coneCos) continue;
          if (cd < p.penCos) { const tt = (cd - p.coneCos) / (p.penCos - p.coneCos); atten *= tt * tt * (3 - 2 * tt); }
        }
        const e = atten * ndl;
        const strength = e * Math.max(p.r, p.g, p.b);
        if (strength < 0.0006) continue;
        let vis = 1;
        const near = Math.min(pointNearBias, d * 0.5);
        if (pointShadows && strength >= pointMinStrength && d > near + 0.04) {
          const rx = px + nx * shadowBias + lx * 0.012, ry = py + ny * shadowBias + ly * 0.012, rz = pz + nz * shadowBias + lz * 0.012;
          if (treeX.anyHit(rx, ry, rz, lx, ly, lz, d - near, occIdx)) vis = 0;
        }
        if (vis > 0) {
          const k = e * vis * aoP;
          lr += p.r * k; lg += p.g * k; lb += p.b * k;
        }
      }

      // subtle dielectric specular / sheen (most visible on clear-coated floors, marble, ceramics)
      if (useSpec) {
        let vx = camX - px, vy = camY - py, vz = camZ - pz;
        const vl = 1 / (Math.hypot(vx, vy, vz) || 1);
        vx *= vl; vy *= vl; vz *= vl;
        const ndv = nx * vx + ny * vy + nz * vz;
        const rx = 2 * ndv * nx - vx, ry = 2 * ndv * ny - vy, rz = 2 * ndv * nz - vz;
        envFn(rx, ry, rz, envOut);
        const fres = 0.04 + 0.96 * Math.pow(1 - clamp01(ndv), 5);
        const sg = gloss * gloss * settings.specGain;
        const k = fres * sg;
        lr += envOut[0] * k; lg += envOut[1] * k; lb += envOut[2] * k;
        // sun glint (cheap: gated by N·H, and only if sun-facing)
        if (sndl > 0) {
          let hx = sunDir.x + vx, hy = sunDir.y + vy, hz = sunDir.z + vz;
          const hl = 1 / (Math.hypot(hx, hy, hz) || 1);
          const ndh = Math.max(0, (nx * hx + ny * hy + nz * hz) * hl);
          if (ndh > 0.2) {
            const spec = Math.pow(ndh, specExp) * sg * 0.9;
            if (spec > 0.004) {
              let vis = 1;
              if (treeX.anyHit(ox, oy, oz, sunDir.x, sunDir.y, sunDir.z, sunMaxDist, occIdx)) vis = 0;
              if (vis > 0) {
                lr += sunColor[0] * spec * settings.sunGain * sunIntensity;
                lg += sunColor[1] * spec * settings.sunGain * sunIntensity;
                lb += sunColor[2] * spec * settings.sunGain * sunIntensity;
              }
            }
          }
        }
      }

      v.r = ar * lr; v.g = ag * lg; v.b = ab * lb;
    };
  }

  // material for converted PBR -> Basic; texture matrices already baked
  const STEP = 24;
  const tBake0 = now();
  for (let mi = 0; mi < staticList.length; mi++) {
    const item = staticList[mi];
    const mesh = item.mesh, mat = item.mat;
    const geo = mesh.geometry;
    if (!geo || !geo.attributes || !geo.attributes.position) { warnings.push('no geometry: ' + (mesh.name || mesh.uuid)); continue; }
    let info;
    try { info = infoFor(mat); } catch (e) { warnings.push('material classify failed: ' + e.message); continue; }
    const bucket = bucketFor(mat, info, item);
    const mode = info.mode;
    bucket.modes[mode] = (bucket.modes[mode] || 0) + 1;

    const alpha4 = bucket.alpha;
    const opacity = alpha4 ? (mat.opacity === undefined ? 1 : clamp01(mat.opacity)) : 1;
    const ar = info.albedo[0], ag = info.albedo[1], ab = info.albedo[2];
    const useUv = !!info.canon && !!geo.attributes.uv;
    const uvM = info.uvMat;

    const me = mesh.matrixWorld.elements;
    const nm = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
    const ne = nm.elements;
    const negDet = mesh.matrixWorld.determinant() < 0;

    const pa = geo.attributes.position;
    const na = geo.attributes.normal || null;
    const ua = useUv ? geo.attributes.uv : null;
    const ca = geo.attributes.color || null;
    const posInter = !!pa.isInterleavedBufferAttribute;
    const parr = pa.array;
    const parrStride = pa.isInterleavedBufferAttribute ? 0 : (pa.itemSize || 3);
    const useRawPos = !posInter && parrStride === 3;
    const useRawNrm = na && !na.isInterleavedBufferAttribute && na.itemSize === 3;
    const useRawUv = ua && !ua.isInterleavedBufferAttribute && ua.itemSize === 2;
    const useRawCol = ca && !ca.isInterleavedBufferAttribute;
    const uvScaleU = uvM ? uvM[0] : 1, uvOffU = uvM ? uvM[6] : 0, uvSkewU = uvM ? uvM[3] : 0;
    const uvScaleV = uvM ? uvM[4] : 1, uvOffV = uvM ? uvM[7] : 0, uvSkewV = uvM ? uvM[1] : 0;
    const doSubdiv = mode === 'lit' || mode === 'glass';
    const maxLen2 = doSubdiv ? settings.maxEdge * settings.maxEdge : 0;
    const naLength = na ? na.count : 0;
    const uaLength = ua ? ua.count : 0;
    const caLength = ca ? ca.count : 0;
    const vcount = pa.count;

    let nextId = 0;
    const srcVerts = new Array(vcount);
    let weld = null;
    if (!geo.index) weld = new Map();

    const vertAt = (i) => {
      let v = srcVerts[i];
      if (v !== undefined) return v;
      let px, py, pz;
      if (useRawPos) { const i3 = i * 3; px = parr[i3]; py = parr[i3 + 1]; pz = parr[i3 + 2]; }
      else { px = pa.getX(i); py = pa.getY(i); pz = pa.getZ(i); }
      // world position (column-major)
      const wx = me[0] * px + me[4] * py + me[8] * pz + me[12];
      const wy = me[1] * px + me[5] * py + me[9] * pz + me[13];
      const wz = me[2] * px + me[6] * py + me[10] * pz + me[14];
      let nx = 0, ny = 1, nz = 0;
      if (na) {
        let lx, ly, lz;
        if (useRawNrm) { const i3 = i * 3; lx = na.array[i3]; ly = na.array[i3 + 1]; lz = na.array[i3 + 2]; }
        else { lx = na.getX(i); ly = na.getY(i); lz = na.getZ(i); }
        if (!na) { lx = 0; ly = 1; lz = 0; }
        nx = ne[0] * lx + ne[3] * ly + ne[6] * lz;
        ny = ne[1] * lx + ne[4] * ly + ne[7] * lz;
        nz = ne[2] * lx + ne[5] * ly + ne[8] * lz;
        const il = 1 / (Math.hypot(nx, ny, nz) || 1);
        nx *= il; ny *= il; nz *= il;
      }
      let u = 0, vv = 0;
      if (useUv) {
        let lu, lv;
        if (useRawUv) { const i2 = i * 2; lu = ua.array[i2]; lv = ua.array[i2 + 1]; }
        else { lu = ua.getX(i); lv = ua.getY(i); }
        u = uvScaleU * lu + uvSkewU * lv + uvOffU;
        vv = uvSkewV * lu + uvScaleV * lv + uvOffV;
      }
      let cr = 1, cg = 1, cb = 1;
      if (ca && i < caLength) {
        if (useRawCol) {
          const c4 = ca.itemSize || 3, i4 = i * c4;
          cr = ca.array[i4]; cg = ca.array[i4 + 1]; cb = ca.array[i4 + 2];
        } else { cr = ca.getX(i); cg = ca.getY(i); cb = ca.getZ(i); }
      }
      const key = weld ? Math.round(wx * 4096) + ',' + Math.round(wy * 4096) + ',' + Math.round(wz * 4096) + ',' + Math.round(nx * 320) + ',' + Math.round(ny * 320) + ',' + Math.round(nz * 320) : null;
      if (weld) {
        const ex = weld.get(key);
        if (ex !== undefined) { srcVerts[i] = ex; return ex; }
      }
      v = {
        id: nextId++, px: wx, py: wy, pz: wz, nx, ny, nz, u, v: vv, cr, cg, cb,
        done: false, r: 0, g: 0, b: 0,
      };
      if (weld) weld.set(key, v);
      srcVerts[i] = v;
      return v;
    };

    const evaluator = makeEvaluator(info, item.occIdx);
    const outP = [], outC = [], outU = [];
    const ensure = (v) => { if (!v.done) { v.done = true; evaluator(v); } };

    const emit = doSubdiv
      ? (v) => {
          if (!v.done) { v.done = true; evaluator(v); }
          outP.push(v.px, v.py, v.pz);
          if (useUv) outU.push(v.u, v.v);
          outC.push(v.r * v.cr, v.g * v.cg, v.b * v.cb);
          if (alpha4) outC.push(opacity);
        }
      : (v) => {
          if (!v.done) { v.done = true; evaluator(v); }
          outP.push(v.px, v.py, v.pz);
          if (useUv) outU.push(v.u, v.v);
          outC.push(v.r * v.cr, v.g * v.cg, v.b * v.cb);
          if (alpha4) outC.push(opacity);
        };

    const edgeCache = doSubdiv ? new Map() : null;
    const mid = (a, b) => {
      const lo = a.id < b.id ? a.id : b.id, hi = a.id < b.id ? b.id : a.id;
      const key = lo * 2097152 + hi;
      let m = edgeCache.get(key);
      if (m !== undefined) return m;
      let nx = a.nx + b.nx, ny = a.ny + b.ny, nz = a.nz + b.nz;
      const il = 1 / (Math.hypot(nx, ny, nz) || 1);
      m = {
        id: nextId++, px: (a.px + b.px) * 0.5, py: (a.py + b.py) * 0.5, pz: (a.pz + b.pz) * 0.5,
        nx: nx * il, ny: ny * il, nz: nz * il,
        u: (a.u + b.u) * 0.5, v: (a.v + b.v) * 0.5,
        cr: (a.cr + b.cr) * 0.5, cg: (a.cg + b.cg) * 0.5, cb: (a.cb + b.cb) * 0.5,
        done: false, r: 0, g: 0, b: 0,
      };
      edgeCache.set(key, m);
      return m;
    };
    const emitTri = (a, b, c, depth) => {
      if (doSubdiv) {
        const ex = a.px - b.px, ey = a.py - b.py, ez = a.pz - b.pz; const ab = ex * ex + ey * ey + ez * ez;
        const fx = b.px - c.px, fy = b.py - c.py, fz = b.pz - c.pz; const bc = fx * fx + fy * fy + fz * fz;
        const gx = c.px - a.px, gy = c.py - a.py, gz = c.pz - a.pz; const ca = gx * gx + gy * gy + gz * gz;
        if (Math.max(ab, bc, ca) > maxLen2 && depth < settings.maxDepth) {
          if (ab >= bc && ab >= ca) { const m = mid(a, b); emitTri(a, m, c, depth + 1); emitTri(m, b, c, depth + 1); return; }
          if (bc >= ca) { const m = mid(b, c); emitTri(a, b, m, depth + 1); emitTri(a, m, c, depth + 1); return; }
          const m = mid(c, a); emitTri(a, b, m, depth + 1); emitTri(m, b, c, depth + 1); return;
        }
      }
      emit(a); emit(b); emit(c);
    };

    try {
      const idx = geo.index;
      if (idx) {
        const ia = idx.array, n = idx.count;
        for (let t = 0; t + 2 < n; t += 3) {
          const a = vertAt(ia[t]), b = vertAt(ia[t + 1]), c = vertAt(ia[t + 2]);
          if (negDet) emitTri(a, c, b, 0); else emitTri(a, b, c, 0);
        }
      } else {
        for (let i = 0; i + 2 < vcount; i += 3) {
          const a = vertAt(i), b = vertAt(i + 1), c = vertAt(i + 2);
          if (negDet) emitTri(a, c, b, 0); else emitTri(a, b, c, 0);
        }
      }
    } catch (e) {
      warnings.push('bake failed for mesh ' + (mesh.name || mesh.uuid) + ': ' + e.message);
      continue;
    }

    const nTris = outP.length / 9;
    if (nTris === 0) continue;
    const chunk = new THREE.BufferGeometry();
    chunk.setAttribute('position', new THREE.BufferAttribute(new Float32Array(outP), 3));
    chunk.setAttribute('color', new THREE.BufferAttribute(new Float32Array(outC), alpha4 ? 4 : 3));
    if (useUv) chunk.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(outU), 2));
    bucket.chunks.push(chunk);
    bucket.tris += nTris;
    bucket.verts += outP.length / 3;
    bucket.meshes++;

    if ((mi & (STEP - 1)) === STEP - 1) {
      progress(8 + Math.min(70, 70 * (mi + 1) / staticList.length), '光照烘焙 · ' + (mi + 1) + ' / ' + staticList.length);
      await maybeYield();
    }
  }
  const tBake1 = now();
  report.phases.bakeMs = Math.round(tBake1 - tBake0);

  /* ---------------- 7. merge batches + build Basic materials ---------------- */

  progress(80, '合批 · 合并几何');
  await yieldFrame();
  const tMerge0 = now();
  const lbGroup = new THREE.Group();
  lbGroup.name = 'LIGHTBAKE_STATIC';
  lbGroup.matrixAutoUpdate = false;
  scene.add(lbGroup);

  const batchReport = [];
  const ownInv = new Map();
  for (const r of ownRoots) ownInv.set(r, new THREE.Matrix4().copy(r.matrixWorld).invert());
  ctx.textures.length = 0; // keep count only
  let bakedTris = 0, bakedVerts = 0, bakedBatches = 0, texturedBatches = 0, transparentBatches = 0;
  for (const b of buckets.values()) {
    if (!b.chunks.length) continue;
    let merged;
    try { merged = mergeGeometries(b.chunks, false); } catch (e) { warnings.push('merge failed: ' + e.message); merged = null; }
    if (!merged) { warnings.push('merge failed for batch ' + b.key); continue; }
    merged.computeBoundingSphere();
    const mat = new THREE.MeshBasicMaterial({
      map: b.canon ? b.canon.tex : null,
      vertexColors: true,
      transparent: b.transparent,
      opacity: 1,
      side: b.side,
      depthWrite: b.depthWrite,
      depthTest: b.depthTest,
      alphaTest: b.alphaTest || 0,
      toneMapped: b.toneMapped,
      fog: b.fog,
      blending: b.blending,
      premultipliedAlpha: !!b.premult,
      polygonOffset: !!b.poly,
      polygonOffsetFactor: b.polygonOffsetFactor,
      polygonOffsetUnits: b.polygonOffsetUnits,
      name: 'LB_' + b.key,
    });
    mat.color.setRGB(1, 1, 1);
    const mesh = new THREE.Mesh(merged, mat);
    mesh.name = 'LB_batch_' + bakedBatches + (b.canon ? '_tex' + b.mapId : '');
    mesh.renderOrder = b.renderOrder;
    mesh.matrixAutoUpdate = false;
    mesh.castShadow = false; mesh.receiveShadow = false;
    mesh.frustumCulled = true;
    if (b.ownRoot) {
      mesh.matrix.copy(ownInv.get(b.ownRoot));
      b.ownRoot.add(mesh);
    } else {
      mesh.matrix.identity();
      lbGroup.add(mesh);
    }
    bakedTris += b.tris; bakedVerts += b.verts; bakedBatches++;
    if (b.canon) texturedBatches++;
    if (b.transparent) transparentBatches++;
    batchReport.push({
      name: mesh.name, tris: Math.round(b.tris), verts: Math.round(b.verts), meshes: b.meshes,
      map: b.canon ? b.canon.tex.name : null, transparent: b.transparent, renderOrder: b.renderOrder,
      ownRoot: b.ownRoot ? (b.ownRoot.name || b.ownRoot.type) : null, modes: b.modes,
    });
    for (const c of b.chunks) c.dispose();
  }
  batchReport.sort((a, b) => b.tris - a.tris);
  report.result = {
    ...report.result,
    batches: batchReport,
    sources: staticList.length,
    meshesBaked: batchReport.reduce((s, b) => s + b.meshes, 0),
    drawCalls: bakedBatches,
    triangles: Math.round(bakedTris),
    vertices: Math.round(bakedVerts),
    texturedBatches, transparentBatches, untexturedBatches: bakedBatches - texturedBatches,
    textures: ctx.textures.length,
    ownRoots: ownRoots.map((o) => o.name || o.type),
    maps: [...new Set(batchReport.map((b) => b.map).filter(Boolean))],
  };
  report.source.textures = ctx.textures.length;
  report.phases.mergeMs = Math.round(now() - tMerge0);

  /* ---------------- 8. remove original static meshes ---------------- */

  for (const item of staticList) {
    const p = item.mesh.parent;
    if (p) p.remove(item.mesh);
  }
  // meshes that could not be batched (multi-material / instanced / custom): convert to Lambert in place
  for (const m of miscList) if (!miscList._handled) { /* handled below in dynamic pass */ }

  /* ---------------- 9. dynamic roots -> Lambert ---------------- */

  progress(90, '动态对象 · 轻量材质');
  await yieldFrame();
  const tDyn0 = now();
  const lambertCache = new Map();
  const dynMeshes = new Set();
  const toLambert = (mat) => {
    if (!mat || !mat.isMeshStandardMaterial) return mat; // Basic / shader untouched
    let lm = lambertCache.get(mat);
    if (lm) return lm;
    lm = new THREE.MeshLambertMaterial({
      name: 'LBL_' + (mat.name || mat.uuid),
      color: mat.color ? mat.color.clone() : new THREE.Color(0xffffff),
      map: mat.map || null,
      emissive: mat.emissive ? mat.emissive.clone() : new THREE.Color(0x000000),
      emissiveMap: mat.emissiveMap || null,
      emissiveIntensity: mat.emissiveIntensity === undefined ? 1 : mat.emissiveIntensity,
      transparent: !!mat.transparent,
      opacity: mat.opacity === undefined ? 1 : mat.opacity,
      alphaTest: mat.alphaTest || 0,
      side: mat.side,
      depthWrite: mat.depthWrite !== false,
      depthTest: mat.depthTest !== false,
      toneMapped: mat.toneMapped !== false,
      fog: mat.fog !== false,
      vertexColors: !!mat.vertexColors,
      blending: mat.blending,
    });
    if (mat.userData && mat.userData.keepEmissive === false) lm.emissive.setRGB(0, 0, 0);
    lambertCache.set(mat, lm);
    return lm;
  };
  const convertSubtree = (root) => {
    if (!root || !root.isObject3D) return;
    root.traverse((o) => {
      if (!(o.isMesh || o.isInstancedMesh)) return;
      if (o.userData && o.userData.noBake === true) return;
      if (dynMeshes.has(o)) return;
      dynMeshes.add(o);
      if (Array.isArray(o.material)) o.material = o.material.map(toLambert);
      else o.material = toLambert(o.material);
      o.castShadow = false; o.receiveShadow = false;
    });
  };
  for (const r of dynRoots) convertSubtree(r);
  for (const m of miscList) {
    const o = m.mesh;
    if (!o || dynMeshes.has(o)) continue;
    if (o.isInstancedMesh || Array.isArray(o.material) || (o.material && !o.material.isMeshBasicMaterial && !o.material.isMeshStandardMaterial)) {
      if (Array.isArray(o.material)) o.material = o.material.map(toLambert);
      else if (o.material && o.material.isMeshStandardMaterial) o.material = toLambert(o.material);
      o.castShadow = false; o.receiveShadow = false;
      dynMeshes.add(o);
    }
  }
  let dynTris = 0;
  const dynMats = new Set();
  for (const o of dynMeshes) {
    const g = o.geometry;
    if (g) {
      if (g.index) dynTris += g.index.count / 3; else if (g.attributes && g.attributes.position) dynTris += g.attributes.position.count / 3;
    }
    const mm = o.material;
    if (Array.isArray(mm)) for (const x of mm) x && dynMats.add(x); else if (mm) dynMats.add(mm);
  }
  report.dynamic = {
    roots: dynRoots.map((o) => o.name || o.type || 'root'),
    meshes: dynMeshes.size,
    materials: dynMats.size,
    triangles: Math.round(dynTris),
  };
  report.phases.dynamicMs = Math.round(now() - tDyn0);

  /* ---------------- 10. lights, sky, environment ---------------- */

  progress(93, '光照烘焙 · 切换轻量管线');
  await yieldFrame();
  const tFin0 = now();

  for (const l of bakedLights) l.visible = false;
  for (const l of keptLights) l.visible = true;
  if (sunObj) {
    sunObj.castShadow = false;
    sunObj.shadow && (sunObj.shadow.autoUpdate = false);
    sunObj.intensity = sunIntensity * settings.dynamicSunGain * settings.sunGain;
    sunObj.visible = true;
  }
  if (hemiObj) {
    hemiObj.intensity = hemiIntensity * settings.dynamicHemiGain * 1.55;
    hemiObj.visible = true;
  }
  // any other hemisphere / ambient lights: off
  for (const l of allLights) {
    if (l === sunObj || l === hemiObj) continue;
    if (l.isHemisphereLight || l.isAmbientLight) l.visible = false;
  }

  scene.environment = null;
  if ('environmentIntensity' in scene) scene.environmentIntensity = 0;

  // sky gradient dome
  let skyReplaced = false;
  if (settings.sky !== 'none' && settings.sky !== 'keep') {
    let sky = options.sky && options.sky.isMesh ? options.sky : (world.sky && world.sky.isMesh ? world.sky : null);
    if (!sky) {
      scene.traverse((o) => { if (!sky && o.isMesh && o.material && o.material.isShaderMaterial) sky = o; });
    }
    if (sky) skyReplaced = replaceSky(sky, sunDir, ctx);
    else warnings.push('sky: no ShaderMaterial sky mesh found (left as is)');
  }
  report.result.skyReplaced = skyReplaced;

  // renderer pipeline
  if (settings.applyRendererSettings !== false) {
    renderer.shadowMap.enabled = false;
    renderer.toneMapping = toneMappingFor(settings.toneMapping);
    if (options.exposure !== undefined) renderer.toneMappingExposure = options.exposure;
    else if (settings.exposure !== undefined) renderer.toneMappingExposure = settings.exposure;
    if (options.pixelRatio !== undefined) renderer.setPixelRatio(Math.min(options.pixelRatio, settings.maxPixelRatio));
    if (renderer.outputColorSpace !== undefined) renderer.outputColorSpace = THREE.SRGBColorSpace;
    if (renderer.info) renderer.info.autoReset = true;
  }

  report.phases.finalizeMs = Math.round(now() - tFin0);
  report.phases.totalMs = Math.round(now() - T0);
  report.bakeMs = report.phases.totalMs;
  report.elapsedMs = Math.round(now() - T0);
  report.finishedAt = new Date().toISOString();
  report.success = true;
  report.bakedTris = report.result.triangles;
  report.batches = report.result.drawCalls;
  report.mergedFrom = report.result.meshesBaked;
  report.dynamicMeshes = dynMeshes.size;

  if (options.saveReport !== false) {
    try { scene.userData.lightbake = report; } catch (e) { /* ignore */ }
    try { globalThis.__BAKE__ = report; } catch (e) { /* ignore */ }
  }
  progress(100, '光照烘焙完成');
  if (settings.log && typeof console !== 'undefined') {
    console.log('[lightbake] ' + report.bakeMs + ' ms | ' + report.result.meshesBaked + ' meshes -> ' + report.result.drawCalls + ' batches | ' + report.result.triangles + ' tris | occluders ' + report.result.occluders + ' | ' + warnings.length + ' warnings');
    if (warnings.length) console.warn('[lightbake] warnings:', warnings);
  }
  return report;
}

export default installLightBake;
