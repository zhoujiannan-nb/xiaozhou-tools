import * as THREE from 'three';
import { Sky } from 'three/addons/objects/Sky.js';
import { FLOOR_Y, WALL_H, makeMaterials, makeKit } from './builders.js';
import { buildInterior } from './interior.js';
import { buildOutdoor } from './outdoor.js';
import { buildElevator, LIFT } from './elevator.js';

/* ==================================================================== *
 *  虹缤之都 · 缤潮户型 · 4F hard fit-out (shell) for layout 115 (4室2厅2卫)
 *  Everything inside the apartment is apartment-local: y=0 is the floor,
 *  the apt group sits at world y = FLOOR_Y (9.0).
 *
 *  Layout (local XZ, metres):
 *    客餐厅  x -1.90..4.20  z -3.50..1.40     (north glass wall z=-3.50)
 *    厨房    x  4.20..6.40  z -3.50..-1.00
 *    书房    x  4.20..7.20  z -1.00..1.40
 *    次卧2   x  4.20..7.20  z  1.40..4.20
 *    玄关    x  2.40..4.20  z  1.40..4.20     (lift door at z=4.20)
 *    客卫    x  0.50..2.40  z  1.40..3.40
 *    主卫    x -1.70..0.50  z  1.40..3.40
 *    走廊    x -3.10..-1.90 z  0.10..1.40     (mouth at x=-1.70, z 0.16..1.34)
 *    主卧    x -6.30..-1.70 z  0.10..3.40
 *    次卧1   x -5.80..-1.90 z -2.90..0.10
 *    阳台A   x -7.30..-6.30 z  0.10..3.40     (west of master)
 *    阳台B   x -7.30..-5.80 z -2.90..0.10     (north of bed1)
 *  Exterior walls t=0.20 (centreline on the boundary), inner t=0.12.
 * ==================================================================== */

const R_DOOR_TRIM = 0.12;   // collider inset at hinged-door jambs (forgiveness for R_COLL=.37)
const DOOR_H = 2.10;

export function buildWorld(scene, renderer, T) {
  const M = makeMaterials(T);
  const colliders = [];
  const kit = makeKit(T, M, colliders);

  /* ------------------------------------------------------------------ *
   *  Atmosphere (v4 · real-home photo): soft, bright overcast daylight.
   *  The sun sits high to the north-east so it still rakes in through the
   *  full-height north glazing, but the key light is the big cool-white
   *  sky fill from the window side; lamps are warm-white (not amber).
   *  No shadow maps, no PMREM / RoomEnvironment.  The bake pipeline reads
   *  these ordinary lights; sky / hemi / sun stay exposed on the world.
   * ------------------------------------------------------------------ */
  const sunDir = new THREE.Vector3(0.34, 0.62, -0.71).normalize();
  const sky = new Sky();
  sky.name = 'Sky';
  sky.scale.setScalar(2400);
  {
    const u = sky.material.uniforms;
    u.turbidity.value = 9.0;
    u.rayleigh.value = 1.05;
    u.mieCoefficient.value = 0.008;
    u.mieDirectionalG.value = 0.72;
    u.sunPosition.value.copy(sunDir);
  }
  scene.add(sky);

  // look pass: neutral-cool daylight haze (overcast day)
  scene.fog = new THREE.FogExp2(0xd7dce1, 0.0011);

  const hemi = new THREE.HemisphereLight(0xdde5ef, 0xc7c0b5, 0.62);
  hemi.name = 'Hemi';
  scene.add(hemi);

  const skyFill = new THREE.DirectionalLight(0xe6edf8, 0.62);
  skyFill.name = 'SkyFill';
  skyFill.position.set(1.5, 24, -30);
  skyFill.castShadow = false;
  scene.add(skyFill);
  scene.add(skyFill.target);

  const sun = new THREE.DirectionalLight(0xfff1e0, 1.05);
  sun.name = 'Sun';
  sun.position.copy(sunDir).multiplyScalar(58).add(new THREE.Vector3(0, FLOOR_Y, 0));
  sun.target.position.set(0, FLOOR_Y + 1.0, 0);
  sun.castShadow = false;
  scene.add(sun);
  scene.add(sun.target);

  /* ------------------------------------------------------------------ *
   *  Apartment root + shared helpers
   * ------------------------------------------------------------------ */
  const apt = new THREE.Group();
  apt.name = 'APARTMENT_4F';
  apt.position.y = FLOOR_Y;
  scene.add(apt);

  const shell = new THREE.Group();
  shell.name = 'Shell';
  apt.add(shell);

  let wseq = 0;
  /** axis-aligned box from extents; tiny deterministic eps keeps overlapping
   *  wall boxes from z-fighting without any visible seam. */
  function boxE(x0, x1, z0, z1, y0, y1, mat, opts = {}) {
    const e = 0.0006 + (wseq++ % 5) * 0.00055;
    return kit.box(shell, (x1 - x0) + 2 * e, (y1 - y0), (z1 - z0) + 2 * e, mat,
      (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2,
      { cast: opts.cast !== false, receive: opts.receive !== false });
  }
  /** wall running along X, centred on z (thickness t) */
  function wZ(z, x0, x1, o = {}) {
    const t = o.t ?? 0.12;
    return boxE(x0, x1, z - t / 2, z + t / 2, o.y0 ?? 0, o.y1 ?? WALL_H, o.mat ?? M.wall, o);
  }
  /** wall running along Z, centred on x (thickness t) */
  function wX(x, z0, z1, o = {}) {
    const t = o.t ?? 0.12;
    return boxE(x - t / 2, x + t / 2, z0, z1, o.y0 ?? 0, o.y1 ?? WALL_H, o.mat ?? M.wall, o);
  }
  const col = (x0, x1, z0, z1) => kit.collider((x0 + x1) / 2, (z0 + z1) / 2, Math.abs(x1 - x0), Math.abs(z1 - z0));

  /* ---- materials derived from the shared palette ---- */
  function rep(tex, rx, ry) {
    const t = tex.clone();
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.repeat.set(rx, ry);
    t.needsUpdate = true;
    return t;
  }
  function woodMat(rx, ry) {
    const m = M.floorWood.clone();
    m.map = rep(T.woodFloor, rx, ry);
    m.needsUpdate = true;
    return m;
  }
  function stoneMat(rx, ry, base = M.stone) {
    const m = base.clone();
    m.map = rep(base.map, rx, ry);
    m.needsUpdate = true;
    return m;
  }
  const FROST = new THREE.MeshPhysicalMaterial({
    color: 0xdfe7e3, roughness: 0.5, metalness: 0.0, transparent: true, opacity: 0.66,
    side: THREE.DoubleSide, depthWrite: false,
  });
  const STUCCO = M.wall;                    // painted render for parapets
  const deckMatA = stoneMat(1.25, 3.3, M.stone);
  deckMatA.color.set(0xdcc5a6);
  const deckMatB = stoneMat(1.55, 3.0, M.stone);
  deckMatB.color.set(0xdcc5a6);

  function floorPlane(mat, x0, x1, z0, z1, y) {
    return kit.plane(apt, Math.abs(x1 - x0), Math.abs(z1 - z0), mat, (x0 + x1) / 2, y, (z0 + z1) / 2, { receive: true });
  }

  /* ================================================================== *
   *  1. FLOOR SLABS + FINISHES
   * ================================================================== */
  // structural slab: two pieces that stop at the balcony line
  kit.box(apt, 13.74, 0.18, 4.22, M.concreteDark, 0.45, -0.09, 2.21, { cast: false, receive: true });   // x -6.42..7.32, z 0.10..4.32
  kit.box(apt, 13.24, 0.18, 3.72, M.concreteDark, 0.70, -0.09, -1.76, { cast: false, receive: true });  // x -5.92..7.32, z -3.62..0.10

  // wood floors: one cloned map per room group so plank scale is metric (≈0.26 repeat/m)
  floorPlane(woodMat(11.8, 8.6), -6.30, -1.76, 0.10, 3.40, 0.0035);       // master + corridor base
  floorPlane(woodMat(10.4, 8.0), -5.88, -1.90, -2.96, 0.10, 0.0040);      // bed1
  // v4 · living + dining: honed warm-grey marble tiles (photo) — 0.80 m tiles
  {
    const livingTileMat = M.floorMarble.clone();
    livingTileMat.map = rep(T.marbleFloor, 3.8, 3.05);
    livingTileMat.needsUpdate = true;
    floorPlane(livingTileMat, -1.90, 4.20, -3.50, 1.40, 0.0042);          // living / dining
  }
  floorPlane(woodMat(3.4, 3.4), -3.16, -1.84, 0.10, 1.40, 0.0065);        // corridor overlay (own map origin)
  floorPlane(woodMat(7.8, 6.2), 4.20, 7.20, -1.00, 1.40, 0.0046);         // study
  floorPlane(woodMat(7.8, 7.2), 4.20, 7.20, 1.40, 4.20, 0.0046);          // bed2

  // stone overlays
  const kitStoneM = stoneMat(2.6, 2.8);
  floorPlane(kitStoneM, 4.14, 6.52, -3.62, -0.94, 0.0080);
  const entryStoneM = stoneMat(2.2, 3.4, M.stone);
  floorPlane(entryStoneM, 2.46, 4.26, 1.40, 4.26, 0.0080);
  const bathStoneM = stoneMat(3.2, 1.6, M.bathStone);
  floorPlane(bathStoneM, -1.76, 2.46, 1.40, 3.46, 0.0080);

  // brass / stone thresholds
  function threshold(x0, x1, z0, z1, mat = M.brass, y = 0.011) {
    return kit.box(shell, x1 - x0, 0.012, z1 - z0, mat, (x0 + x1) / 2, y, (z0 + z1) / 2, { cast: false, receive: true });
  }
  threshold(-1.925, -1.845, 0.16, 1.26);            // living ↔ corridor
  threshold(2.46, 4.14, 1.392, 1.428);              // living ↔ entry
  threshold(4.166, 4.234, -3.25, -1.00);            // living ↔ kitchen
  threshold(4.166, 4.234, -0.60, 0.35);             // study door
  threshold(4.166, 4.234, 2.50, 3.30);              // bed2 door
  threshold(2.366, 2.434, 1.50, 2.25);              // guest bath door
  threshold(-1.734, -1.666, 1.85, 2.65);            // master bath door
  threshold(-3.02, -2.24, 1.376, 1.424);            // master door
  threshold(-2.82, -2.02, 0.076, 0.124);            // bed1 door
  threshold(-6.345, -6.225, 0.30, 1.20, M.marbleMatte, 0.012); // slider A

  /* ================================================================== *
   *  2. EXTERIOR WALLS (t = 0.20, centreline on the boundary)
   * ================================================================== */

  /* ---- North facade, Z = -3.50 (band z -3.60..-3.40) ---- */
  wZ(-3.50, -2.00, -1.68, { t: 0.20 });                    // west pier
  wZ(-3.50, -1.68, 4.00, { t: 0.20, y0: 2.55 });           // header over glass
  wZ(-3.50, -1.68, 4.00, { t: 0.20, y1: 0.06 });           // plinth under glass
  wZ(-3.50, 4.00, 4.20, { t: 0.20 });                      // east pier / corner
  wZ(-3.50, 4.10, 6.50, { t: 0.20 });                      // kitchen north wall
  wZ(-3.50, 6.30, 7.30, { t: 0.20, y1: 1.10 });            // AC platform low wall
  col(-2.00, -1.68, -3.60, -3.40);                         // pier
  col(-1.68, 4.00, -3.60, -3.40);                          // living glass (full)
  col(4.10, 6.50, -3.60, -3.40);                           // kitchen north
  col(6.38, 7.22, -3.60, -3.40);                           // platform low wall

  // living / dining north glass wall  X -1.68..4.00, y 0.06..2.55, 4 panes
  {
    const z = -3.50, x0 = -1.68, x1 = 4.00, y0 = 0.06, y1 = 2.55;
    kit.box(shell, x1 - x0, y1 - y0, 0.012, M.glass, (x0 + x1) / 2, (y0 + y1) / 2, z, { cast: false, receive: false });
    const fm = M.frame, fd = 0.075;
    kit.box(shell, x1 - x0, 0.055, fd, fm, (x0 + x1) / 2, y0 + 0.028, z, { cast: false });
    kit.box(shell, x1 - x0, 0.055, fd, fm, (x0 + x1) / 2, y1 - 0.028, z, { cast: false });
    for (let i = 0; i <= 4; i++) {
      const mx = x0 + (x1 - x0) * i / 4;
      const w = i === 0 || i === 4 ? 0.07 : 0.05;
      kit.box(shell, w, y1 - y0, 0.09, fm, mx, (y0 + y1) / 2, z, { cast: false });
      // slim inner mullion reveal
      kit.box(shell, w * 0.5, y1 - y0, 0.11, M.frame, mx, (y0 + y1) / 2, z, { cast: false });
    }
    // low bronze kick rail along the floor
    kit.box(shell, x1 - x0, 0.05, 0.05, M.brassDark, (x0 + x1) / 2, 0.085, z - 0.065, { cast: false });
  }

  /* ---- East facade, X = 7.20 (band 7.10..7.30), z -1.00..4.20 ---- */
  wX(7.20, -0.45, 0.95, { t: 0.20, y1: 0.90 });            // study window sill wall
  wX(7.20, -0.45, 0.95, { t: 0.20, y0: 2.30 });            // study window header
  wX(7.20, 2.20, 3.50, { t: 0.20, y1: 0.90 });             // bed2 window sill wall
  wX(7.20, 2.20, 3.50, { t: 0.20, y0: 2.30 });             // bed2 window header
  wX(7.20, -1.00, -0.45, { t: 0.20 });                     // solid
  wX(7.20, 0.95, 2.20, { t: 0.20 });                       // solid
  wX(7.20, 3.50, 4.30, { t: 0.20 });                       // solid
  col(7.10, 7.30, -1.00, -0.45);                           // (covered by Z=-1.00 wall + this)
  col(7.10, 7.30, 0.95, 2.20);
  col(7.10, 7.30, 3.50, 4.30);
  col(7.10, 7.30, -0.45, 0.95);                            // study window glazing
  col(7.10, 7.30, 2.20, 3.50);                             // bed2 window glazing

  /* ---- South facade, Z = 4.20 (band 4.10..4.30) ---- */
  wZ(4.20, 2.30, 2.85, { t: 0.20 });                       // west of lift
  wZ(4.20, 2.85, 4.14, { t: 0.20, y0: 2.36 });             // lift lintel
  wZ(4.20, 4.14, 7.30, { t: 0.20 });                       // east of lift
  col(2.40, 2.85, 4.10, 4.30);
  col(4.14, 7.30, 4.10, 4.30);

  /* ---- X = 2.40 outer (entry west wall, z 3.30..4.30) ---- */
  wX(2.40, 3.30, 4.30, { t: 0.20 });
  col(2.30, 2.50, 3.30, 4.30);

  /* ---- Z = 3.40 facade (band 3.30..3.50), west → east ---- */
  wZ(3.40, -6.40, -4.46, { t: 0.20 });                     // A: behind balcony A
  wZ(3.40, -4.46, -3.03, { t: 0.20, y1: 0.90 });           // master window sill wall
  wZ(3.40, -4.46, -3.03, { t: 0.20, y0: 2.30 });           // master window header
  wZ(3.40, -3.03, -0.45, { t: 0.20 });                     // B
  wZ(3.40, -0.45, 0.15, { t: 0.20, y1: 1.30 });            // master bath window sill wall
  wZ(3.40, -0.45, 0.15, { t: 0.20, y0: 2.15 });            // master bath window header
  wZ(3.40, 0.15, 0.85, { t: 0.20 });                       // C
  wZ(3.40, 0.85, 1.45, { t: 0.20, y1: 1.30 });             // guest bath window sill wall
  wZ(3.40, 0.85, 1.45, { t: 0.20, y0: 2.15 });             // guest bath window header
  wZ(3.40, 1.45, 2.50, { t: 0.20 });                       // D
  col(-6.40, -4.46, 3.30, 3.50);
  col(-4.46, -3.03, 3.30, 3.50);                           // master window
  col(-3.03, -0.45, 3.30, 3.50);
  col(-0.45, 0.15, 3.30, 3.50);                            // master bath frosted window
  col(0.15, 0.85, 3.30, 3.50);
  col(0.85, 1.45, 3.30, 3.50);                             // guest bath frosted window
  col(1.45, 2.50, 3.30, 3.50);

  /* ---- X = -6.30: master → balcony A slider assembly (z 0.24..3.22) ---- */
  wX(-6.30, 0.00, 0.24, { t: 0.20 });                      // north jamb
  wX(-6.30, 3.22, 3.50, { t: 0.20 });                      // south jamb
  wX(-6.30, 0.00, 3.50, { t: 0.20, y0: 2.35 });            // header
  wX(-6.30, 0.24, 0.30, { t: 0.10, y0: 0.05, y1: 2.35, mat: M.brassDark }); // slim bronze post
  col(-6.34, -6.24, 0.00, 0.23);
  col(-6.34, -6.24, 1.27, 3.50);
  {
    const x = -6.30, y0 = 0.05, y1 = 2.35;
    // bronze track / head + sill
    kit.box(shell, 0.14, 0.075, 2.98, M.brassDark, x, y1, 1.73, { cast: false });
    kit.box(shell, 0.16, 0.035, 2.98, M.brassDark, x, 0.055, 1.73, { cast: false });
    // fixed glazing: z 1.20..3.22, 2 panes (mullion at 2.21)
    for (const [za, zb] of [[1.20, 2.21], [2.21, 3.22]]) {
      kit.box(shell, 0.012, y1 - y0, zb - za, M.glass, x, (y0 + y1) / 2, (za + zb) / 2, { cast: false, receive: false });
      kit.box(shell, 0.07, 0.06, zb - za, M.frame, x, y0 + 0.03, (za + zb) / 2, { cast: false });
      kit.box(shell, 0.07, 0.06, zb - za, M.frame, x, y1 - 0.03, (za + zb) / 2, { cast: false });
      kit.box(shell, 0.07, y1 - y0, 0.055, M.frame, x, (y0 + y1) / 2, za + 0.028, { cast: false });
      kit.box(shell, 0.07, y1 - y0, 0.055, M.frame, x, (y0 + y1) / 2, zb - 0.028, { cast: false });
    }
    // parked sliding leaf on the balcony-side track: z 1.20..2.21, x ≈ -6.36
    const lx = -6.365;
    kit.box(shell, 0.012, y1 - y0 - 0.10, 0.92, M.glass, lx, (y0 + y1) / 2, 1.71, { cast: false, receive: false });
    kit.box(shell, 0.045, y1 - y0, 0.05, M.frame, lx, (y0 + y1) / 2, 1.245, { cast: false });
    kit.box(shell, 0.045, y1 - y0, 0.05, M.frame, lx, (y0 + y1) / 2, 2.185, { cast: false });
    kit.box(shell, 0.045, 0.055, 0.94, M.frame, lx, y0 + 0.035, 1.71, { cast: false });
    kit.box(shell, 0.045, 0.055, 0.94, M.frame, lx, y1 - 0.035, 1.71, { cast: false });
    // slim vertical pull on the parked leaf
    kit.box(shell, 0.022, 0.30, 0.022, M.brass, lx - 0.035, 1.05, 1.31, { cast: false });
    kit.box(shell, 0.012, 0.05, 0.20, M.brass, lx - 0.03, 1.18, 1.33, { cast: false });
  }

  /* ---- X = -5.80: bed1 → balcony B slider (z -2.86..0.00, closed) ---- */
  wX(-5.80, -3.00, -2.86, { t: 0.20 });                    // north jamb
  wX(-5.80, -2.86, 0.00, { t: 0.20, y0: 2.35 });           // header
  col(-5.88, -5.72, -2.86, 0.00);
  {
    const x = -5.80, y0 = 0.05, y1 = 2.35, za = -2.86, zb = 0.00;
    kit.box(shell, 0.14, 0.075, zb - za, M.brassDark, x, y1, (za + zb) / 2, { cast: false });
    kit.box(shell, 0.16, 0.035, zb - za, M.brassDark, x, 0.055, (za + zb) / 2, { cast: false });
    for (const [a, b] of [[za, -1.43], [-1.43, zb]]) {
      kit.box(shell, 0.012, y1 - y0, b - a, M.glass, x, (y0 + y1) / 2, (a + b) / 2, { cast: false, receive: false });
      kit.box(shell, 0.07, 0.06, b - a, M.frame, x, y0 + 0.03, (a + b) / 2, { cast: false });
      kit.box(shell, 0.07, 0.06, b - a, M.frame, x, y1 - 0.03, (a + b) / 2, { cast: false });
      kit.box(shell, 0.07, y1 - y0, 0.055, M.frame, x, (y0 + y1) / 2, a + 0.028, { cast: false });
      kit.box(shell, 0.07, y1 - y0, 0.055, M.frame, x, (y0 + y1) / 2, b - 0.028, { cast: false });
    }
  }

  /* ---- Z = 0.10 exterior wall (bed1 south / balcony B south), x -6.40..-5.70 ---- */
  wZ(0.10, -6.40, -5.70, { t: 0.20 });
  col(-6.40, -5.70, 0.00, 0.20);

  /* ---- X = -1.90 outer piece + Z = -2.90 (bed1 north) ---- */
  wX(-1.90, -3.60, -2.90, { t: 0.20 });
  col(-2.00, -1.80, -3.60, -2.90);
  wZ(-2.90, -5.70, -4.30, { t: 0.20 });                    // seg A
  wZ(-2.90, -4.30, -3.30, { t: 0.20, y1: 0.90 });          // bed1 window sill wall
  wZ(-2.90, -4.30, -3.30, { t: 0.20, y0: 2.30 });          // bed1 window header
  wZ(-2.90, -3.30, -1.80, { t: 0.20 });                    // seg B
  col(-5.80, -4.30, -3.00, -2.80);
  col(-4.30, -3.30, -3.00, -2.80);                         // bed1 window glazing
  col(-3.30, -1.90, -3.00, -2.80);

  /* ---- X = 6.40: kitchen east exterior wall, z -3.50..-1.00, window z -2.82..-1.99 ---- */
  wX(6.40, -3.50, -2.82, { t: 0.20 });
  wX(6.40, -1.99, -0.90, { t: 0.20 });
  wX(6.40, -2.82, -1.99, { t: 0.20, y1: 1.00 });
  wX(6.40, -2.82, -1.99, { t: 0.20, y0: 2.30 });
  col(6.30, 6.50, -3.50, -2.82);
  col(6.30, 6.50, -1.99, -0.90);
  col(6.30, 6.50, -2.82, -1.99);
  // Z = -1.00 exterior wall east of the kitchen (platform south edge, x 6.40..7.30)
  wZ(-1.00, 6.30, 7.30, { t: 0.20 });
  col(6.40, 7.30, -1.10, -0.90);

  /* ================================================================== *
   *  3. INTERIOR WALLS (t = 0.12)
   * ================================================================== */

  /* ---- Z = -1.00: kitchen / study ---- */
  wZ(-1.00, 4.14, 6.46, { t: 0.12 });
  col(4.14, 6.40, -1.06, -0.94);

  /* ---- Z = 1.40: east wing (study+baths north / bed2+entry south) ---- */
  wZ(1.40, 4.14, 7.30, { t: 0.12 });
  col(4.14, 7.30, 1.34, 1.46);

  /* ---- Z = 1.40: west wing: W1 | master door lintel | W2 | bath north wall ---- */
  wZ(1.40, -3.16, -3.02, { t: 0.12 });
  wZ(1.40, -3.02, -2.24, { t: 0.12, y0: DOOR_H });
  wZ(1.40, -2.24, -1.70, { t: 0.12 });
  wZ(1.40, -1.70, 2.46, { t: 0.12 });
  col(-3.16, -3.14, 1.34, 1.46);                           // W1 trimmed 0.12 at master door
  col(-2.06, -1.64, 1.34, 1.46);                           // W2 + east corner (door trim 0.18 at -2.24 → -2.06)
  col(-1.90, 2.30, 1.34, 1.46);                            // baths north wall
  col(2.30, 2.40, 1.34, 1.41);                             // guest-bath door north jamb (thin, keeps the door band open)

  /* ---- Z = 0.10: master/bed1 (x -5.80..-2.82 solid, bed1 door -2.82..-2.02, return -2.02..-1.70) ---- */
  wZ(0.10, -5.80, -2.82, { t: 0.12 });
  wZ(0.10, -2.82, -2.02, { t: 0.12, y0: DOOR_H });          // bed1 door lintel
  wZ(0.10, -2.02, -1.70, { t: 0.12 });                      // east return (corridor mouth)
  col(-5.80, -2.94, 0.04, 0.16);                            // trimmed 0.12 at bed1 door
  col(-2.02, -1.70, 0.04, 0.16);                            // return

  /* ---- X = -1.90 inner: bed1 east wall + corridor east return, opening z 0.14..1.28 ---- */
  wX(-1.90, -2.90, 0.14, { t: 0.12 });
  wX(-1.90, 1.28, 1.40, { t: 0.12 });
  col(-1.96, -1.84, -2.90, 0.14);
  col(-1.96, -1.84, 1.28, 1.40);

  /* ---- X = -3.10: corridor west wall ---- */
  wX(-3.10, 0.10, 1.40, { t: 0.12 });
  col(-3.16, -3.04, 0.10, 1.40);

  /* ---- X = 4.20: kitchen/living partition, study door, bed2 door ---- */
  wX(4.20, -3.50, -3.25, { t: 0.12 });                     // pier beside glass wall
  wX(4.20, -3.25, -1.00, { t: 0.12, y0: 2.36 });           // kitchen lintel
  wX(4.20, -1.00, -0.60, { t: 0.12 });                     // seg
  wX(4.20, -0.60, 0.35, { t: 0.12, y0: DOOR_H });          // study door lintel
  wX(4.20, 0.35, 1.46, { t: 0.12 });                       // seg (through z=1.40 junction)
  wX(4.20, 1.40, 2.50, { t: 0.12 });                       // seg
  wX(4.20, 2.50, 3.30, { t: 0.12, y0: DOOR_H });           // bed2 door lintel
  wX(4.20, 3.30, 4.30, { t: 0.12 });                       // seg to south facade
  col(4.14, 4.26, -3.50, -3.25);
  col(4.14, 4.26, -1.00, -0.72);                           // trimmed 0.12 at study door
  col(4.14, 4.26, 0.47, 1.46);                             // trimmed 0.12 at study door / to corner
  col(4.14, 4.26, 1.40, 2.38);                             // trimmed 0.12 at bed2 door
  col(4.14, 4.26, 3.42, 4.30);
  // slim oak reveal under the kitchen lintel
  kit.box(shell, 0.10, 0.03, 2.25, M.oak, 4.20, 2.345, -2.125, { cast: false });

  /* ---- X = 2.40: guest bath east wall (door z 1.50..2.25) ---- */
  wX(2.40, 1.40, 1.50, { t: 0.12 });
  wX(2.40, 1.50, 2.25, { t: 0.12, y0: DOOR_H });
  wX(2.40, 2.25, 3.50, { t: 0.12 });
  // north stub is only 0.10 long before the door trim: collider from z 1.46 (wall) is enough
  col(2.34, 2.46, 2.37, 3.50);                             // trimmed 0.12 at door (2.25+0.12)

  /* ---- X = -1.70: master bath west wall (door z 1.85..2.65) ---- */
  wX(-1.70, 1.40, 1.85, { t: 0.12 });
  wX(-1.70, 1.85, 2.65, { t: 0.12, y0: DOOR_H });
  wX(-1.70, 2.65, 3.50, { t: 0.12 });
  col(-1.76, -1.64, 1.40, 1.73);                           // trimmed 0.12 at door
  col(-1.76, -1.64, 2.77, 3.50);                           // trimmed 0.12 at door

  /* ---- X = 0.50: bath divider ---- */
  wX(0.50, 1.40, 3.50, { t: 0.12 });
  col(0.44, 0.56, 1.40, 3.50);

  /* ================================================================== *
   *  4. WINDOW GLAZING + SILLS (exterior windows not part of sliders)
   * ================================================================== */
  function glazingZ(z, x0, x1, y0, y1, mat = M.glass, panes = 0) {
    kit.box(shell, x1 - x0, y1 - y0, 0.014, mat, (x0 + x1) / 2, (y0 + y1) / 2, z, { cast: false, receive: false });
    const fm = M.frame, fw = 0.05, fd = 0.085;
    kit.box(shell, x1 - x0, fw, fd, fm, (x0 + x1) / 2, y0 + fw / 2, z, { cast: false });
    kit.box(shell, x1 - x0, fw, fd, fm, (x0 + x1) / 2, y1 - fw / 2, z, { cast: false });
    kit.box(shell, fw, y1 - y0, fd, fm, x0 + fw / 2, (y0 + y1) / 2, z, { cast: false });
    kit.box(shell, fw, y1 - y0, fd, fm, x1 - fw / 2, (y0 + y1) / 2, z, { cast: false });
    for (let i = 1; i <= panes; i++) {
      kit.box(shell, 0.038, y1 - y0, fd * 0.88, fm, x0 + (x1 - x0) * i / (panes + 1), (y0 + y1) / 2, z, { cast: false });
    }
  }
  function glazingX(x, z0, z1, y0, y1, mat = M.glass, panes = 0) {
    kit.box(shell, 0.014, y1 - y0, z1 - z0, mat, x, (y0 + y1) / 2, (z0 + z1) / 2, { cast: false, receive: false });
    const fm = M.frame, fw = 0.05, fd = 0.085;
    kit.box(shell, fd, fw, z1 - z0, fm, x, y0 + fw / 2, (z0 + z1) / 2, { cast: false });
    kit.box(shell, fd, fw, z1 - z0, fm, x, y1 - fw / 2, (z0 + z1) / 2, { cast: false });
    kit.box(shell, fd, y1 - y0, fw, fm, x, (y0 + y1) / 2, z0 + fw / 2, { cast: false });
    kit.box(shell, fd, y1 - y0, fw, fm, x, (y0 + y1) / 2, z1 - fw / 2, { cast: false });
    for (let i = 1; i <= panes; i++) {
      kit.box(shell, fd * 0.88, y1 - y0, 0.038, fm, x, (y0 + y1) / 2, z0 + (z1 - z0) * i / (panes + 1), { cast: false });
    }
  }
  function sillZ(zface, x0, x1, y, dir = -1, mat = M.oak) {
    return kit.box(shell, x1 - x0 + 0.12, 0.038, 0.26, mat, (x0 + x1) / 2, y + 0.012, zface + dir * 0.11, { cast: false, receive: true });
  }
  function sillX(xface, z0, z1, y, dir = -1, mat = M.oak) {
    return kit.box(shell, 0.26, 0.038, z1 - z0 + 0.12, mat, xface + dir * 0.11, y + 0.012, (z0 + z1) / 2, { cast: false, receive: true });
  }

  glazingZ(-2.90, -4.30, -3.30, 0.90, 2.30, M.glass, 1);     // bed1 north window
  sillZ(-2.80, -4.30, -3.30, 0.90, -1);
  glazingX(7.20, -0.45, 0.95, 0.90, 2.30, M.glass, 1);       // study east window
  sillX(7.10, -0.45, 0.95, 0.90, -1);
  glazingX(7.20, 2.20, 3.50, 0.90, 2.30, M.glass, 1);        // bed2 east window
  sillX(7.10, 2.20, 3.50, 0.90, -1);
  glazingZ(3.40, -4.46, -3.03, 0.90, 2.30, M.glass, 1);      // master south window
  sillZ(3.30, -4.46, -3.03, 0.90, -1);
  glazingZ(3.40, -0.45, 0.15, 1.30, 2.15, FROST, 0);         // master bath frosted window
  sillZ(3.30, -0.45, 0.15, 1.30, -1, M.marbleMatte);
  glazingZ(3.40, 0.85, 1.45, 1.30, 2.15, FROST, 0);          // guest bath frosted window
  sillZ(3.30, 0.85, 1.45, 1.30, -1, M.marbleMatte);
  glazingX(6.40, -2.82, -1.99, 1.00, 2.30, M.glass, 1);      // kitchen east window
  sillX(6.30, -2.82, -1.99, 1.00, -1);

  /* ================================================================== *
   *  5. HINGED DOORS: casings, leaves, brass lever handles
   *  Collider policy: the wall colliders stop R_DOOR_TRIM short of every
   *  hinged-door jamb; the leaves themselves are visual only (their full
   *  collider would pinch an 0.80 m opening to < 0.10 m for R_COLL=.37).
   *  Each door's centre band is reported by the probe.
   * ================================================================== */
  function casingX(wallX, z0, z1, t = 0.12) {
    const w = 0.026, e = 0.011, h = DOOR_H + 0.052;
    for (const s of [-1, 1]) {
      const x = wallX + s * (t / 2 + e / 2);
      kit.box(shell, e, h, 0.055, M.walnut, x, h / 2, z0 - 0.026, { cast: false });
      kit.box(shell, e, h, 0.055, M.walnut, x, h / 2, z1 + 0.026, { cast: false });
      kit.box(shell, e, 0.058, z1 - z0 + 0.108, M.walnut, x, DOOR_H + 0.028, (z0 + z1) / 2, { cast: false });
    }
  }
  function casingZ(wallZ, x0, x1, t = 0.12) {
    const e = 0.011, h = DOOR_H + 0.052;
    for (const s of [-1, 1]) {
      const z = wallZ + s * (t / 2 + e / 2);
      kit.box(shell, 0.055, h, e, M.walnut, x0 - 0.026, h / 2, z, { cast: false });
      kit.box(shell, 0.055, h, e, M.walnut, x1 + 0.026, h / 2, z, { cast: false });
      kit.box(shell, x1 - x0 + 0.108, 0.058, e, M.walnut, (x0 + x1) / 2, DOOR_H + 0.028, z, { cast: false });
    }
  }
  /** open leaf (≈90°).  hinge at (hx,hz), extends dir*(len) along X or Z. */
  function doorLeaf(hx, hz, dx, dz, len, mat = M.walnut, h = 2.04, th = 0.045) {
    const alongX = Math.abs(dx) > 0.5;
    const cx = hx + dx * len / 2, cz = hz + dz * len / 2;
    kit.box(shell, alongX ? len : th, h, alongX ? th : len, mat, cx, h / 2 + 0.012, cz, { cast: true, receive: true });
    // raised inset panels, both faces
    for (const s of [-1, 1]) {
      if (alongX) kit.box(shell, len - 0.17, 1.42, 0.014, M.oak, cx, 1.07, cz + s * (th / 2 + 0.004), { cast: false });
      else kit.box(shell, 0.014, 1.42, len - 0.17, M.oak, cx + s * (th / 2 + 0.004), 1.07, cz, { cast: false });
    }
    // brass lever handles near the free edge, both faces
    const lx = hx + dx * (len - 0.11), lz = hz + dz * (len - 0.11);
    for (const s of [-1, 1]) {
      if (alongX) {
        kit.cyl(shell, 0.0105, 0.0105, 0.05, M.brass, lx, 1.02, lz + s * 0.046, { rx: Math.PI / 2, seg: 10, cast: false });
        kit.box(shell, 0.12, 0.017, 0.017, M.brass, lx - 0.045, 1.02, lz + s * 0.073, { cast: false });
      } else {
        kit.cyl(shell, 0.0105, 0.0105, 0.05, M.brass, lx + s * 0.046, 1.02, lz, { rz: Math.PI / 2, seg: 10, cast: false });
        kit.box(shell, 0.017, 0.017, 0.12, M.brass, lx + s * 0.073, 1.02, lz - 0.045, { cast: false });
      }
    }
    // three small brass hinges on the hinge edge
    for (const yy of [0.32, 0.98, 1.68]) {
      kit.cyl(shell, 0.011, 0.011, 0.085, M.brassDark, hx + dx * 0.006, yy, hz + dz * 0.006, alongX ? { rz: Math.PI / 2, seg: 8, cast: false } : { rx: Math.PI / 2, seg: 8, cast: false });
    }
  }

  // 书房 door: wall X=4.20, z -0.60..0.35, opens +X, hinge south jamb (4.20, 0.35)
  casingX(4.20, -0.60, 0.35);
  doorLeaf(4.20, 0.35, 1, 0, 0.93);
  // 次卧2 door: wall X=4.20, z 2.50..3.30, opens +X, hinge south jamb (4.20, 3.30)
  casingX(4.20, 2.50, 3.30);
  doorLeaf(4.20, 3.30, 1, 0, 0.80);
  // 客卫 door: wall X=2.40, z 1.50..2.25, opens -X into bath, hinge south jamb (2.40, 2.25)
  casingX(2.40, 1.50, 2.25);
  doorLeaf(2.40, 2.25, -1, 0, 0.75);
  // 主卫 door: wall X=-1.70, z 1.85..2.65, opens +X into bath, hinge north jamb (-1.70, 1.85)
  casingX(-1.70, 1.85, 2.65);
  doorLeaf(-1.70, 1.85, 1, 0, 0.80);
  // 主卧 door: wall Z=1.40, x -3.02..-2.24, opens +Z into master, hinge west jamb (-3.02, 1.40)
  casingZ(1.40, -3.02, -2.24);
  doorLeaf(-3.02, 1.40, 0, 1, 0.78);
  // 次卧1 door: wall Z=0.10, x -2.82..-2.02, opens -Z into bed1, hinge east jamb (-2.02, 0.10)
  casingZ(0.10, -2.82, -2.02);
  doorLeaf(-2.02, 0.10, 0, -1, 0.80);

  /* ================================================================== *
   *  6. BASEBOARDS (selected long runs; 0.09 h × 0.016 t)
   * ================================================================== */
  function baseX(xface, z0, z1, face = -1) {
    kit.box(shell, 0.016, 0.09, z1 - z0, M.baseboard, xface + face * 0.008, 0.045, (z0 + z1) / 2, { cast: false });
  }
  function baseZ(zface, x0, x1, face = -1) {
    kit.box(shell, x1 - x0, 0.09, 0.016, M.baseboard, (x0 + x1) / 2, 0.045, zface + face * 0.008, { cast: false });
  }
  baseZ(1.34, -1.70, 2.40, -1);          // living south (bath block north face)
  baseZ(1.34, 2.40, 4.14, -1);           // entry north face (west of lift)
  baseZ(1.334, 4.26, 7.10, -1);          // study south wall (north face)
  baseZ(-0.934, 4.26, 6.30, 1);          // study north wall (south face)
  baseX(7.092, -0.98, 1.30, -1);         // study east wall
  baseX(7.092, 1.48, 4.10, -1);          // bed2 east wall
  baseZ(4.092, 4.26, 7.10, -1);          // bed2 south wall
  baseZ(1.466, 4.26, 7.10, 1);           // bed2 north wall (south face)
  baseX(4.132, 1.48, 2.48, -1);          // entry east wall
  baseX(2.468, 2.28, 3.38, 1);           // entry west wall (south of guest-bath door)
  baseZ(3.292, -6.18, -1.76, -1);        // master south wall
  baseZ(3.292, -1.64, 2.34, -1);         // guest bath south wall
  baseZ(0.168, -6.18, -3.10, 1);         // master north wall (east face)
  baseX(-1.968, -2.80, 0.04, 1);         // bed1 east wall
  baseX(-5.708, -2.80, -0.04, -1);       // bed1 west wall
  baseZ(-2.792, -5.78, -1.92, 1);        // bed1 north wall
  baseX(-3.032, 0.18, 1.40, 1);          // corridor west wall
  baseX(-1.832, -2.90, 0.08, 1);         // living west wall (bed1 east exterior face)
  baseX(4.132, -1.00, -0.62, -1);        // living east wall segment
  baseX(4.132, 0.37, 1.40, -1);          // living east wall segment
  baseZ(0.18, -1.84, -1.70, 1);          // corridor mouth return (north side)

  /* ================================================================== *
   *  7. BALCONIES (deck, rails, pergola) + BEDS OF THE 退台
   * ================================================================== */
  const balcony = new THREE.Group();
  balcony.name = 'Balcony';
  balcony.position.y = -0.04;              // local y=0 → top of balcony deck
  apt.add(balcony);

  // balcony structural slabs (apt local, top at y=-0.04)
  kit.box(apt, 1.12, 0.18, 3.34, M.concreteDark, -6.86, -0.13, 1.77, { cast: false, receive: true });  // A x -7.42..-6.30, z 0.10..3.44
  kit.box(apt, 1.64, 0.18, 3.06, M.concreteDark, -6.60, -0.13, -1.43, { cast: false, receive: true }); // B x -7.42..-5.78, z -2.96..0.10
  // deck finish (balcony-local y = +0.004)
  kit.plane(balcony, 1.02, 3.34, deckMatA, -6.81, 0.004, 1.76, { receive: true });
  kit.plane(balcony, 1.56, 3.02, deckMatB, -6.55, 0.004, -1.41, { receive: true });

  /* balcony glass balustrade: 1.05 glass + slim handrail, bronze posts.
     rails are in apt-local x/z with local y offsets (group at -0.04). */
  function railRun(ax, az, bx, bz) {
    const dx = bx - ax, dz = bz - az, len = Math.hypot(dx, dz);
    const alongX = Math.abs(dx) > Math.abs(dz);
    const mx = (ax + bx) / 2, mz = (az + bz) / 2;
    // glass y 0.08..1.03 (balcony-local)
    kit.box(balcony, alongX ? len - 0.04 : 0.018, 0.95, alongX ? 0.018 : len - 0.04, M.glass, mx, 0.56, mz, { cast: false, receive: false });
    // bronze handrail on top
    kit.box(balcony, alongX ? len + 0.05 : 0.055, 0.045, alongX ? 0.055 : len + 0.05, M.brassDark, mx, 1.075, mz, { cast: true });
    // bottom shoe
    kit.box(balcony, alongX ? len : 0.06, 0.055, alongX ? 0.06 : len, M.brassDark, mx, 0.03, mz, { cast: false });
    // posts every ≤1.1 m
    const np = Math.max(1, Math.round(len / 1.05));
    for (let i = 0; i <= np; i++) {
      const t = i / np;
      kit.box(balcony, 0.045, 1.09, 0.045, M.brassDark, ax + dx * t, 0.545, az + dz * t, { cast: false });
    }
  }
  railRun(-7.30, -2.90, -7.30, 3.40);     // west run (A+B)
  railRun(-7.30, -2.90, -5.80, -2.90);    // B north
  railRun(-7.30, 3.40, -6.30, 3.40);      // A south
  // colliders for rails
  col(-7.325, -7.275, -2.90, 3.40);
  col(-7.30, -5.80, -2.925, -2.875);
  col(-7.30, -6.30, 3.375, 3.425);

  // pergola / canopy posts (balcony-local y 0 → deck; canopy itself is in ceilingGroup)
  for (const [px, pz] of [[-7.28, -2.84], [-7.28, 0.12], [-7.28, 3.34], [-5.84, -2.84]]) {
    kit.box(balcony, 0.075, 2.62, 0.075, M.walnut, px, 1.31, pz, { cast: true });
  }

  /* ---- 退台 (lower roof terraces): paving + low parapets + planters ---- */
  const terraceMat = stoneMat(7.0, 1.0, M.stone);
  terraceMat.color.set(0xc9b79e);
  const terraceMatN = stoneMat(5.2, 0.85, M.stone);
  terraceMatN.color.set(0xc9b79e);
  floorPlane(terraceMat, -7.44, 2.40, 3.44, 4.40, 0.0140);
  floorPlane(terraceMat, -7.44, -6.58, 3.44, 3.44, 0.0140); // (degenerate guard, no-op)
  floorPlane(terraceMatN, -7.44, -1.76, -3.78, -3.20, 0.0140);
  floorPlane(terraceMatN, -7.44, -7.30, -3.20, 3.44, 0.0140);
  // south terrace parapet
  kit.box(shell, 9.86, 0.34, 0.09, STUCCO, -2.50, 0.17, 4.365, { cast: true });
  kit.box(shell, 9.90, 0.035, 0.13, M.brassDark, -2.50, 0.357, 4.365, { cast: false });
  kit.box(shell, 0.09, 0.34, 0.92, STUCCO, -7.395, 0.17, 3.90, { cast: true });
  kit.box(shell, 0.13, 0.035, 0.96, M.brassDark, -7.395, 0.357, 3.90, { cast: false });
  // north strip parapet
  kit.box(shell, 5.70, 0.34, 0.09, STUCCO, -4.61, 0.17, -3.745, { cast: true });
  kit.box(shell, 5.74, 0.035, 0.13, M.brassDark, -4.61, 0.357, -3.745, { cast: false });
  kit.box(shell, 0.09, 0.34, 0.82, STUCCO, -7.395, 0.17, -3.34, { cast: true });
  kit.box(shell, 0.13, 0.035, 0.86, M.brassDark, -7.395, 0.357, -3.34, { cast: false });
  // planters on the south terrace (greenery)
  for (const [px, pw] of [[-5.05, 1.25], [0.95, 1.15]]) {
    kit.box(shell, pw, 0.38, 0.30, M.concrete, px, 0.19, 4.07, { cast: true, receive: true });
    kit.box(shell, pw + 0.06, 0.04, 0.36, M.walnut, px, 0.40, 4.07, { cast: false });
    const n = 6;
    for (let i = 0; i < n; i++) {
      const a = (i / n) * Math.PI * 2;
      kit.sphere(shell, 0.16 + (i % 3) * 0.03, i % 2 ? M.leaf : M.leafOlive,
        px + Math.cos(a) * pw * 0.33, 0.56 + (i % 2) * 0.09, 4.07 + Math.sin(a) * 0.06,
        { seg: 9, hseg: 7, sx: 1.25, sy: 0.8, sz: 0.95 });
    }
  }
  // planter on the north strip
  kit.box(shell, 1.4, 0.32, 0.30, M.concrete, -3.35, 0.16, -3.50, { cast: true, receive: true });
  for (let i = 0; i < 6; i++) {
    kit.sphere(shell, 0.14 + (i % 3) * 0.025, i % 2 ? M.leaf : M.leafOlive,
      -3.95 + i * 0.23, 0.46 + (i % 2) * 0.08, -3.50, { seg: 9, hseg: 7, sx: 1.2, sy: 0.8, sz: 0.9 });
  }

  /* ---- equipment platform (east of kitchen): AC outdoor unit ---- */
  const platformMat = stoneMat(1.0, 3.0, M.stone);
  platformMat.color.set(0xbdb2a1);
  floorPlane(platformMat, 6.50, 7.18, -3.48, -1.06, 0.0120);
  {
    const ax = 6.82, az = -2.72;
    kit.box(shell, 0.58, 0.56, 0.34, M.steel, ax, 0.34, az, { cast: true, receive: true });
    kit.box(shell, 0.62, 0.035, 0.38, M.blackMatte, ax, 0.635, az, { cast: false });
    for (let i = 0; i < 7; i++) kit.box(shell, 0.50, 0.022, 0.012, M.blackMatte, ax, 0.16 + i * 0.065, az - 0.176, { cast: false });
    kit.cyl(shell, 0.155, 0.155, 0.014, M.blackMatte, ax + 0.02, 0.36, az - 0.178, { rx: Math.PI / 2, seg: 22, cast: false });
    for (const fx of [-0.22, 0.22]) kit.box(shell, 0.05, 0.07, 0.38, M.blackMatte, ax + fx, 0.035, az, { cast: false });
    // refrigerant lines up the wall
    kit.cyl(shell, 0.014, 0.014, 1.1, M.blackMatte, 6.55, 0.75, az - 0.19, { seg: 8, cast: false });
  }

  /* ================================================================== *
   *  8. CEILINGS + ROOF + PERGOLA (all in ceilingGroup → hidden by cutaway)
   * ================================================================== */
  const ceilingGroup = new THREE.Group();
  ceilingGroup.name = 'CeilingAndRoof';
  apt.add(ceilingGroup);

  const ceilRooms = [
    [-1.96, 4.26, -3.60, 1.46],   // living + dining
    [4.14, 6.50, -3.60, -0.94],   // kitchen
    [4.14, 7.30, -1.06, 1.46],    // study
    [4.14, 7.30, 1.34, 4.30],     // bed2
    [2.34, 4.26, 1.34, 4.30],     // entry
    [-1.76, 2.46, 1.34, 3.50],    // both baths
    [-6.40, -1.64, 0.04, 3.50],   // master + corridor
    [-5.90, -1.84, -3.00, 0.16],  // bed1
  ];
  ceilRooms.forEach(([x0, x1, z0, z1], i) => {
    const yb = WALL_H + i * 0.0012;
    kit.box(ceilingGroup, x1 - x0, 0.10, z1 - z0, M.ceiling, (x0 + x1) / 2, yb + 0.05, (z0 + z1) / 2, { cast: false, receive: true });
  });

  // v4 · living + dining perimeter cove (photo: flat white ceiling with a dropped
  // border and a warm-white LED line washing the inner step).  All in ceilingGroup
  // so the cutaway view still opens the roof.
  {
    const x0 = -1.90, x1 = 4.20, z0 = -3.50, z1 = 1.40;
    const bw = 0.30, yb = 2.70, yt = 2.815, bandMat = new THREE.MeshStandardMaterial({ color: 0xded6c8, roughness: 0.95 });
    const bc = (yb + yt) / 2, bh = yt - yb;
    kit.box(ceilingGroup, x1 - x0, bh, bw, bandMat, (x0 + x1) / 2, bc, z0 + bw / 2, { cast: false, receive: true });
    kit.box(ceilingGroup, x1 - x0, bh, bw, bandMat, (x0 + x1) / 2, bc, z1 - bw / 2, { cast: false, receive: true });
    kit.box(ceilingGroup, bw, bh, z1 - z0 - 2 * bw, bandMat, x0 + bw / 2, bc, (z0 + z1) / 2, { cast: false, receive: true });
    kit.box(ceilingGroup, bw, bh, z1 - z0 - 2 * bw, bandMat, x1 - bw / 2, bc, (z0 + z1) / 2, { cast: false, receive: true });
    // warm-white LED line along the inner top edge of the soffit (4 runs)
    const coveGlow = new THREE.MeshBasicMaterial({ color: new THREE.Color(4.6, 3.5, 2.10), toneMapped: true, fog: false });
    const gy = 2.805, gt = 0.020, gd = 0.050;
    const ix0 = x0 + bw, ix1 = x1 - bw, iz0 = z0 + bw, iz1 = z1 - bw;
    kit.box(ceilingGroup, ix1 - ix0, gt, gd, coveGlow, (ix0 + ix1) / 2, gy, iz0 + gd / 2, { cast: false, receive: false });
    kit.box(ceilingGroup, ix1 - ix0, gt, gd, coveGlow, (ix0 + ix1) / 2, gy, iz1 - gd / 2, { cast: false, receive: false });
    kit.box(ceilingGroup, gd, gt, iz1 - iz0, coveGlow, ix0 + gd / 2, gy, (iz0 + iz1) / 2, { cast: false, receive: false });
    kit.box(ceilingGroup, gd, gt, iz1 - iz0, coveGlow, ix1 - gd / 2, gy, (iz0 + iz1) / 2, { cast: false, receive: false });
    // soft warm-white wash from the cove (baked — picked up from the scene graph);
    // kept low at room centre so it lifts the walls without a ceiling hot-spot.
    kit.point(apt, 0xffe2c0, 0.95, 7.0, 1.15, 1.95, -1.05, { decay: 2 });
    // ceiling smoke detector (photo, centre of living ceiling)
    kit.cyl(ceilingGroup, 0.055, 0.060, 0.022, M.ceiling, 0.92, 2.812, -1.45, { seg: 22, cast: false });
    kit.cyl(ceilingGroup, 0.012, 0.012, 0.026, M.trim, 0.92, 2.806, -1.45, { seg: 10, cast: false });
  }

  // roof slabs (staggered) — A stops short of the north 退台, B reaches the living glass wall
  const roofSlabs = [
    [-6.58, -1.72, -3.20, 3.70],
    [-1.72, 2.50, -3.80, 3.70],
    [2.50, 4.05, -3.80, 4.46],
    [4.05, 6.58, -3.80, 4.46],
    [6.58, 7.46, -1.15, 4.46],
  ];
  roofSlabs.forEach(([x0, x1, z0, z1], i) => {
    const yb = 3.10 + i * 0.006;
    kit.box(ceilingGroup, x1 - x0, 0.16, z1 - z0, M.concrete, (x0 + x1) / 2, yb + 0.08, (z0 + z1) / 2, { cast: true, receive: true });
  });
  // roof parapet
  const roofTop = 3.265;
  function parapetRun(ax, az, bx, bz) {
    const dx = bx - ax, dz = bz - az, len = Math.hypot(dx, dz);
    const alongX = Math.abs(dx) > Math.abs(dz);
    kit.box(ceilingGroup, alongX ? len : 0.11, 0.30, alongX ? 0.11 : len, STUCCO, (ax + bx) / 2, roofTop + 0.15, (az + bz) / 2, { cast: true });
    kit.box(ceilingGroup, alongX ? len + 0.03 : 0.15, 0.035, alongX ? 0.15 : len + 0.03, M.brassDark, (ax + bx) / 2, roofTop + 0.318, (az + bz) / 2, { cast: false });
  }
  const pp = [[-6.58, -3.20], [-1.72, -3.20], [-1.72, -3.80], [6.58, -3.80], [6.58, -1.15], [7.46, -1.15], [7.46, 4.46], [2.50, 4.46], [2.50, 3.70], [-6.58, 3.70]];
  for (let i = 0; i < pp.length; i++) parapetRun(pp[i][0], pp[i][1], pp[(i + 1) % pp.length][0], pp[(i + 1) % pp.length][1]);

  // pergola / canopy over balconies A+B (in ceilingGroup so cutaway also lifts it)
  {
    const yTop = 2.74;
    // perimeter fascia beams (walnut)
    kit.box(ceilingGroup, 1.20, 0.17, 0.085, M.walnut, -6.83, yTop, 3.48, { cast: true });
    kit.box(ceilingGroup, 1.20, 0.17, 0.085, M.walnut, -6.83, yTop, 0.06, { cast: true });
    kit.box(ceilingGroup, 1.70, 0.17, 0.085, M.walnut, -6.57, yTop, -2.98, { cast: true });
    kit.box(ceilingGroup, 0.085, 0.17, 3.02, M.walnut, -7.40, yTop, 1.76, { cast: true });
    kit.box(ceilingGroup, 0.085, 0.17, 1.60, M.walnut, -5.755, yTop, -0.80, { cast: true });
    // slats over A (run along X) every 0.13 in z 0.12..3.42
    for (let z = 0.15; z < 3.44; z += 0.135) kit.box(ceilingGroup, 1.18, 0.032, 0.052, M.walnut, -6.83, 2.625, z, { cast: false });
    // slats over B
    for (let z = -2.94; z < 0.06; z += 0.135) kit.box(ceilingGroup, 1.62, 0.032, 0.052, M.walnut, -6.56, 2.625, z, { cast: false });
    // three warm discs under the canopy
    const glow = new THREE.MeshBasicMaterial({ color: new THREE.Color(4.2, 2.6, 1.25), toneMapped: false, fog: false });
    for (const [dx, dz] of [[-6.82, 0.55], [-6.82, 2.25], [-6.55, -1.45]]) {
      kit.disc(ceilingGroup, 0.05, glow, dx, 2.598, dz, { rx: Math.PI / 2, seg: 18 });
    }
  }

  /* ---- downlights: warm emissive discs + dark trim rings ---- */
  const downGlow = new THREE.MeshBasicMaterial({ color: new THREE.Color(5.2, 3.15, 1.55), toneMapped: false, fog: false });
  const downPos = [
    [-1.08, -2.55], [-1.08, -0.45],                                        // living (2 recessed spots, photo)
    [2.62, -2.78], [3.78, -2.55],                                          // dining
    [4.90, -2.50], [5.70, -1.55],                                          // kitchen
    [5.20, 0.30], [6.40, 0.35],                                            // study
    [5.20, 2.40], [5.70, 3.50],                                            // bed2
    [3.30, 2.20], [3.30, 3.40],                                            // entry
    [-2.50, 0.75],                                                         // corridor
    [-5.00, 1.70], [-4.00, 2.70], [-2.35, 2.05],                           // master
    [-1.00, 1.80],                                                         // master bath
    [1.20, 1.80], [0.90, 2.80],                                            // guest bath
    [-4.00, -1.20], [-4.80, -0.40],                                        // bed1
  ];
  for (const [dx, dz] of downPos) {
    kit.disc(apt, 0.050, downGlow, dx, 2.8145, dz, { rx: Math.PI / 2, seg: 22 });
    kit.ring(apt, 0.052, 0.068, M.trim, dx, 2.8160, dz, { rx: Math.PI / 2, seg: 24 });
  }
  // hallway / passage extra pin spots (smaller): corridor mouth + lift lobby
  for (const [dx, dz] of [[-1.20, 0.75], [3.30, 1.75]]) {
    kit.disc(apt, 0.040, downGlow, dx, 2.8145, dz, { rx: Math.PI / 2, seg: 20 });
    kit.ring(apt, 0.042, 0.056, M.trim, dx, 2.8160, dz, { rx: Math.PI / 2, seg: 20 });
  }

  /* ---- warm-white practical lights (11 × PointLight, no shadows) ---- */
  const warm = 0xffe4cc;
  const lightSpecs = [
    [2.62, 1.95, -0.95, 3.6, 5.6],     // dining linear pendant
    [5.10, 2.20, -2.00, 4.2, 5.5],     // kitchen
    [5.50, 2.20, 0.40, 3.8, 5.2],      // study
    [5.60, 2.10, 2.90, 3.6, 4.8],      // bed2
    [-4.60, 1.65, 2.40, 3.8, 5.0],     // master
    [-2.50, 2.45, 0.75, 2.2, 3.5],     // corridor
    [1.35, 2.30, 2.20, 2.6, 3.8],      // guest bath
    [-0.65, 2.30, 2.30, 2.6, 3.8],     // master bath
    [3.30, 2.40, 2.60, 2.4, 4.2],      // entry
    [-6.80, 2.45, 1.60, 2.8, 5.0],     // balcony A
    [-4.00, 2.20, -1.20, 3.2, 4.8],    // bed1
  ];
  const lights = [];
  for (const [lx, ly, lz, inten, dist] of lightSpecs) lights.push(kit.point(apt, warm, inten, dist, lx, ly, lz));

  /* ================================================================== *
   *  9. INTERIOR (furniture / soft furnishings) — separate module
   * ================================================================== */
  const rest = buildInterior({ apt, T, M, kit, colliders, balcony, ceilingGroup, sunDir }) || {};
  const grabProps = rest.grabProps || [];

  /* ---- 1F street, lift tower, bins (existing modules, lower block adjusted) ---- */
  const streetColliders = [];
  const outdoor = buildOutdoor({ scene, T, M, kit, colliders, streetColliders }) || {};
  const streetRoot = outdoor.root || null;
  const elevator = buildElevator({ scene, apt, T, M, kit, colliders, streetColliders }) || null;
  const binsInfo = outdoor.binHandles || null;

  /* ================================================================== *
   *  10. WORLD ROOT — original EAST-UNIT drawing space (x kept as authored)
   *  ---------------------------------------------------------------
   *  v4 (2026-12-25): the real home photo (reference/user_home) shows the
   *  open kitchen + dining on the RIGHT when facing the north glazing and
   *  the TV wall on the LEFT — i.e. the original "east unit" of the
   *  marketing plan (interior.js / outdoor.js / elevator.js are authored in
   *  that space).  The v3 "west unit" mirror (scale.x = −1) has been
   *  removed: the static roots hang under an identity wrapper (kept under
   *  the historical `mirrorRoot` property name for tooling), the canvas
   *  lettering is NOT pre-flipped any more and colliders stay in the
   *  authored east-unit coordinates.  Gameplay constants (robots.js,
   *  leneo_demo.js, main.js) are expressed in the same east-unit space.
   * ================================================================== */
  const mirrorRoot = new THREE.Group();
  mirrorRoot.name = 'Root_EastUnit';
  scene.add(mirrorRoot);
  const atRoot = new Set([sky, hemi, skyFill, skyFill.target, sun, sun.target, mirrorRoot]);
  for (const o of scene.children.slice()) {
    if (atRoot.has(o)) continue;
    mirrorRoot.add(o);            // apt (4F), outdoor root / vista / dusk, lift tower + cars
  }

  // roots that the robot layer may animate / re-parent (none beyond the standard set yet)
  const dynamicRoots = [];

  let cutaway = false;
  function setCutaway(v) {
    cutaway = !!v;
    ceilingGroup.visible = !cutaway;
    if (rest.setCutaway) rest.setCutaway(cutaway);
  }
  function update(dt) {
    if (rest.update) rest.update(dt);
    if (outdoor.update) outdoor.update(dt);
  }

  return {
    apt, M, T, kit, colliders,
    mirrorRoot,
    sun, sunDir, sky, hemi, skyFill,
    ceilingGroup, balcony,
    robotStart: { x: 1.84, z: -0.90, yaw: Math.PI / 2 },
    outdoor, streetColliders, streetRoot, elevator, LIFT, binsInfo,
    interior: rest, grabProps, dynamicRoots,
    get cutaway() { return cutaway; },
    setCutaway, update,
    lights,
  };
}
