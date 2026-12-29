import * as THREE from 'three';

/* ====================================================================== *
 *  LENEO L–01 — SINGLE-ARM SO-101 mobile manipulator for HABITAT / 04
 *
 *  Geometry / kinematics / controls are aligned with the open-source LeNeo
 *  project (github.com/llros007/leneo, Apache-2.0), in the one-arm build a
 *  home buyer can actually afford:
 *    · the official CAD / SO-101 STL meshes (simplified to a compact
 *      quantised buffer — see tools/build_leneo_meshes.py, assets/leneo/),
 *    · the official URDF joint tree (37 joints, lift prismatic 600 mm,
 *      two SO-101 6-DOF arms, D435 on the mast) with the WHOLE right SO-101
 *      chain (arm mount, 6 joints, gripper, wrist camera — 12 joints / 12
 *      links / 18 meshes) pruned at load: 25 joints, 26 links, 28 meshes,
 *      only ONE SO-101, mounted on the left of the shoulder beam,
 *    · the official control mapping (simulation/common/control.py):
 *      W/S ↑/↓ 0.15 m/s, A/D ←/→ 0.55 rad/s, Q/E · R/F lift ±0.05 m/s
 *      (+0.01 m nudge on R/F), 1–6 select joint, J/K ±0.6 rad/s (gripper:
 *      J opens, K closes), H home, V follow, C polycarbonate cover,
 *      Esc stop/overview.  Tab (select arm) is a no-op on this build: there
 *      is only one arm, so the UI toast explains that instead of switching.
 *
 *  Coordinates inside the URDF hierarchy are the URDF's own (X forward,
 *  Y left, Z up, metres, base origin at chassis centre / wheel ground).
 *  The root group keeps the scene's robot-local frame (x = left, y = up,
 *  z = forward): local = (Y_urdf, Z_urdf, X_urdf).
 * ====================================================================== */

const DEG = Math.PI / 180;

/* ---- LeNeo model_parameters.json / home_positions.json / control.py ---- */
export const LIFT_MIN = -0.23595126947209008;     // lift_joint lower limit [m]
export const LIFT_MAX = 0.3640487305279099;       // lift_joint upper limit [m]
export const LIFT_STROKE = 0.60;                  // usable stroke [m]
export const LIFT_RATE = 0.25;                   // Q/E continuous lift [m/s]
export const LIFT_STEP = 0.01;                    // R/F single nudge [m]
export const ARM_RATE = 1.8;                      // J/K joint speed [rad/s] — can run while driving
export const LINEAR = 0.45;                       // W/S base speed [m/s]
export const ANGULAR = 1.65;                      // A/D yaw rate [rad/s]
export const TRACK = 0.4414;                      // drive wheel track [m]
export const WHEEL_R = 0.0425;                    // drive wheel radius [m]
export const WHEEL_W = 0.0334;                    // drive wheel width [m]
export const GRIP_CLOSE = 0.51683;                // orange grasp gripper angle [rad]
export const GRIP_OPEN = 1.45;                    // release / open [rad]
export const GRIP_HOME = 1.570796274366496;       // home (fully open) [rad]
export const GRIP_RELEASE = 1.00;                 // auto release when opening past this [rad]
export const GRIP_FORCE_LEVELS = [1, 2, 5, 10];   // fixed gripper clamp-force settings [N]
export const GRIP_FORCE_DEFAULT = 2;              // default clamp force when using the plain K key
export const ARM_TRACK_RATE = 2.0;                // joints track targets at <= 2 rad/s (URDF velocity)
export const LIFT_TRACK_RATE = 0.35;              // lift servo follow speed for large target jumps

export const ARM_JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll', 'gripper'];
export const ARM_LIMITS = {
  shoulder_pan: [-1.91986, 1.91986],
  shoulder_lift: [-1.74533, 1.74533],
  elbow_flex: [-1.69, 1.69],
  wrist_flex: [-1.65806, 1.65806],
  wrist_roll: [-2.74385, 2.84121],
  gripper: [-0.174533, 1.74533],
};
export const ARM_HOME = {
  shoulder_pan: -9.964480349977564e-7,
  shoulder_lift: -1.5707926856454855,
  elbow_flex: 1.5707926535897927,
  wrist_flex: -6.877395790134681e-5,
  wrist_roll: 0.048675824707132644,
  gripper: 1.570796274366496,
};
export const ARM_LIMITS_DEG = Object.fromEntries(Object.entries(ARM_LIMITS).map(([k, v]) => [k, [v[0] / DEG, v[1] / DEG]]));

/* HABITAT 115 · 缤潮户型 (EAST UNIT = the real home, v4 un-mirrored after the user photo):
 * robot waits between the sofa and the dining table, facing north toward the orange PICK ZONE. */
export const LENEO_START = { x: 1.84, z: -0.90, yaw: Math.PI / 2 };
// where the robot re-appears on the kerb side after the lift lands at 1F
export const STREET_START = { x: 3.495, z: 6.95, yaw: 0 };

/* horizontal support surfaces (apartment-local, y = top of the surface). */
export const SUPPORT_SURFACES = [
  { name: 'bar', x0: 2.14, x1: 3.03, z0: -1.925, z1: 0.025, y: 0.76 },
];

export function supportYAt(x, z, surfaces = SUPPORT_SURFACES) {
  let y = 0;
  let surface = 'floor';
  for (const s of surfaces) {
    if (x >= s.x0 && x <= s.x1 && z >= s.z0 && z <= s.z1) { y = s.y; surface = s.name; }
  }
  return { y, surface };
}

export const ROBOT = {
  R_COLL: 0.33,            // footprint radius used by the navigation collider
  R_WHEEL: WHEEL_R,
  R_CASTER: 0.025,
  TRACK,
  WHEEL_W,
  WHEELBASE: 0.227 + 0.23,
  LIFT_MIN, LIFT_MAX, LIFT_STROKE, LIFT_RATE, ARM_RATE, LINEAR, ANGULAR,
  GRIP_CLOSE, GRIP_OPEN, ARM_JOINTS, ARM_LIMITS, ARM_HOME,
  BASE: { length: 0.48, width: 0.40 },
  TOWER: { height: 0.80, width: 0.106, depth: 0.115 },
  BEAM: { length: 0.40 },
  ARM_MOUNT_Y: 0.14,       // shoulder_beam_fixed child y = ±0.14 (URDF)
  ARM_MOUNT_Z: 0.4776,     // arm base height above ground at lift = 0
  // Single on-body camera rig (practical modification, 2026-12-29): the D435 sits on a
  // rear-left observation boom above the lift carriage, so one feed shows both the SO-101
  // arm and the room / floor ahead.  This is deliberately NOT the stock URDF camera_fixed
  // mount on the mast.  It remains rigid on the robot, rides the real lift joint, and has
  // no gimbal, pan/tilt or second view.  Robot-local (left, up, forward) metres at lift = 0;
  // at the top of the lift stroke (+0.364 m) the optical centre is 1.38 m above the floor.
  CAMERA_HOME: [0.14, 1.38 - LIFT_MAX, -0.28],
  CAMERA_PITCH: -28,
  CAMERA_VFOV: 58,
};

export const MAGIC = {
  R_COLL: ROBOT.R_COLL, LINEAR, ANGULAR,
};

/** wrap an angle to (−π, π] */
export function wrapAngle(a) {
  a = (a + Math.PI) % (Math.PI * 2);
  if (a < 0) a += Math.PI * 2;
  return a - Math.PI;
}

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

/* ---------------------------------------------------------------------- *
 *  ASSET LOADER — URDF model JSON + quantised mesh buffer
 * ---------------------------------------------------------------------- */
let LENEO_ASSETS = null;

export function leneoMaterials() {
  const S = (color, roughness, metalness) => new THREE.MeshStandardMaterial({ color, roughness, metalness });
  return {
    alu: S(0xc2c7cc, 0.36, 0.72),        // natural aluminium extrusion
    satin: S(0xaab0b6, 0.5, 0.55),       // satin metal brackets
    steel: S(0xc9cdd1, 0.28, 0.86),      // steel hubs / screws / bearings
    servo: S(0x181b1f, 0.48, 0.18),      // ST3215 servo shells
    dark: S(0x23272c, 0.6, 0.08),        // black anodised / GX80 parts
    white: S(0xe8ebee, 0.58, 0.02),      // white plastic end caps
    arm: S(0xa6d0e8, 0.56, 0.02),        // pale SO-101 blue (LeNeo display colour)
    rubber: S(0x121416, 0.94, 0.0),      // tyres
    lens: S(0x04060a, 0.08, 0.6),        // D435 lens glass
    milky: S(0xe2e5e7, 0.42, 0.0),       // diffuser / milky acrylic
    pcb: S(0x1f5639, 0.58, 0.12),        // green PCB
    pp: new THREE.MeshLambertMaterial({ color: 0xf2f5f9, transparent: true, opacity: 0.94, depthWrite: true, side: THREE.DoubleSide }),
  };
}

export async function loadLeneoAssets(onProgress = () => {}) {
  if (LENEO_ASSETS) { onProgress(1, 'LENEO 网格已缓存'); return LENEO_ASSETS; }
  const rel = (p) => new URL('../assets/leneo/' + p, import.meta.url).href;
  const EMB = globalThis.__LENEO_EMBED__ || null;
  onProgress(0.08, '读取 LeNeo 官方 URDF 结构清单 …');
  const getJson = async (p) => {
    if (EMB && EMB[p]) return JSON.parse(JSON.stringify(EMB[p]));
    const r = await fetch(rel(p), { cache: 'no-cache' });
    if (!r.ok) throw new Error(p + ' HTTP ' + r.status);
    return r.json();
  };
  const model = await getJson('robot_model.json');
  pruneToSingleArm(model);
  onProgress(0.3, '校验 26 links · 25 joints · 单臂 SO-101（左装）…');
  const manifest = await getJson('robot_meshes.json');
  onProgress(0.42, '读取 ' + manifest.meshes.length + ' 个官方网格切片 …');
  let buf;
  if (EMB && EMB['robot_meshes.bin']) {
    // single-file build: the mesh buffer is embedded as base64 in the page
    const bin = atob(EMB['robot_meshes.bin']);
    const u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    buf = u8.buffer;
  } else {
    const res = await fetch(rel('robot_meshes.bin'));
    if (!res.ok) throw new Error('robot_meshes.bin HTTP ' + res.status);
    buf = await res.arrayBuffer();
  }
  if (buf.byteLength !== manifest.bytes) throw new Error('robot_meshes.bin size mismatch: ' + buf.byteLength + ' vs ' + manifest.bytes);
  onProgress(0.62, '解码 CAD / SO-101 网格（' + manifest.tris.toLocaleString() + ' 三角面）…');
  const geos = new Map();
  for (const m of manifest.meshes) {
    const lo = [m.bbox[0], m.bbox[1], m.bbox[2]];
    const hi = [m.bbox[3], m.bbox[4], m.bbox[5]];
    const q = new Uint16Array(buf, m.po, m.v * 3);
    const pos = new Float32Array(m.v * 3);
    for (let c = 0; c < 3; c++) {
      const s = (hi[c] - lo[c]) / 65535;
      for (let i = 0; i < m.v; i++) pos[i * 3 + c] = lo[c] + q[i * 3 + c] * s;
    }
    const nrm = new Int8Array(buf, m.no, m.v * 3);
    const idx = new Uint16Array(buf, m.io, m.t * 3);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(nrm, 3, true));
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    g.computeBoundingSphere();
    g.computeBoundingBox();
    g.name = m.key;
    geos.set(m.key, { geometry: g, mat: m.mat, tris: m.t, src: m.src });
  }
  onProgress(0.96, '装配 URDF 关节树 …');
  LENEO_ASSETS = { model, manifest, geos, materials: leneoMaterials(), meta: manifest.meta };
  return LENEO_ASSETS;
}

/* ====================================================================== *
 *  SINGLE-ARM BUILD — the retail kit is ONE SO-101, so the upstream LeNeo
 *  dual-arm URDF is pruned at load.  The right SO-101 chain (mount + 6
 *  joints + gripper + wrist camera) disappears; the right drive wheel and
 *  caster stay because they belong to the chassis.  assets/leneo/* stays
 *  byte-for-byte upstream; this is a runtime filter only.
 * ====================================================================== */
const RIGHT_ARM_JOINTS = new Set([
  'right_arm_mount_fixed', 'right_shoulder_pan', 'right_shoulder_lift', 'right_elbow_flex',
  'right_wrist_flex', 'right_wrist_roll', 'right_gripper', 'right_gripper_frame_joint', 'right_tool_fixed',
  'right_wrist_camera_mount_fixed', 'right_wrist_camera_fixed', 'right_wrist_camera_optical_fixed',
]);
const RIGHT_ARM_LINKS = new Set([
  'right_base_link', 'right_shoulder_link', 'right_upper_arm_link', 'right_lower_arm_link',
  'right_wrist_link', 'right_gripper_link', 'right_gripper_frame_link', 'right_moving_jaw_so101_v1_link',
  'right_tool0', 'right_wrist_camera_mount_link', 'right_wrist_camera_link', 'right_wrist_camera_optical_frame',
]);
/** v3 single-arm: drop the whole right SO-101 chain from the loaded URDF model. */
function pruneToSingleArm(model) {
  const links = {};
  for (const [name, visuals] of Object.entries(model.links)) {
    if (!RIGHT_ARM_LINKS.has(name)) links[name] = visuals;
  }
  model.links = links;
  model.joints = model.joints.filter((j) => !RIGHT_ARM_JOINTS.has(j.name) && !RIGHT_ARM_LINKS.has(j.parent) && !RIGHT_ARM_LINKS.has(j.child));
  model.arms = (model.arms || ['left', 'right']).filter((s) => s === 'left');
  model.meta = {
    ...(model.meta || {}),
    config: 'single SO-101 (left arm only)',
    derivation: 'LeNeo dual-arm URDF with the right SO-101 chain pruned at load (12 joints / 12 links / 18 meshes removed)',
  };
  return model;
}

/* ====================================================================== *
 *  PICKABLES — orange on the floor, a small parcel & spare cell beside it,
 *  a food-waste bag in the kitchen.
 * ====================================================================== */

function makeCanvasTexture(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

function labelTex({ title, sub, w = 512, h = 128, bg = '#1b2224', fg = '#f2ead9', accent = '#d9ac6c', border = true, titleSize = 62 }) {
  return makeCanvasTexture(w, h, (g) => {
    g.fillStyle = bg; g.fillRect(0, 0, w, h);
    if (border) {
      g.strokeStyle = accent; g.lineWidth = Math.max(2, h * 0.025);
      g.strokeRect(h * 0.055, h * 0.055, w - h * 0.11, h - h * 0.11);
    }
    g.textBaseline = 'middle';
    g.fillStyle = fg;
    g.font = `600 ${titleSize}px Bahnschrift, "Segoe UI", Arial, sans-serif`;
    if (sub) {
      g.fillText(title, h * 0.14, h * 0.41);
      g.fillStyle = accent;
      g.font = `500 ${Math.round(titleSize * 0.34)}px Bahnschrift, "Segoe UI", Arial, sans-serif`;
      g.fillText(sub, h * 0.15, h * 0.76);
    } else {
      g.textAlign = 'center';
      g.fillText(title, w / 2, h * 0.53);
    }
  });
}

/* ---------------------------------------------------------------------- *
 *  PICKABLES — orange on the floor, a small parcel & spare cell beside it,
 *  a brass canister and a sensor module waiting on the kitchen island.
 * ---------------------------------------------------------------------- */

export function createPickables({ apt, T, M, kit }) {
  const list = [];
  const brass = M.brass;
  const dark = new THREE.MeshStandardMaterial({ color: 0x1d2325, roughness: 0.46, metalness: 0.4 });
  const kraft = new THREE.MeshStandardMaterial({ color: 0xb68b58, roughness: 0.86 });
  const tape = new THREE.MeshStandardMaterial({ color: 0xe6d7ba, roughness: 0.8 });
  const cream = new THREE.MeshStandardMaterial({ color: 0xe9dcc4, roughness: 0.55, metalness: 0.06 });
  const tealMat = new THREE.MeshStandardMaterial({ color: 0x2f7d82, roughness: 0.42, metalness: 0.22 });
  const copper = new THREE.MeshStandardMaterial({ color: 0xbd7040, roughness: 0.36, metalness: 0.5 });
  const leafMat = new THREE.MeshStandardMaterial({ color: 0x4c7a3c, roughness: 0.72 });
  const orangeMat = new THREE.MeshPhysicalMaterial({ color: 0xe8842c, roughness: 0.55, metalness: 0.0, clearcoat: 0.35, clearcoatRoughness: 0.45, emissive: 0x3a1602, emissiveIntensity: 0.22 });
  const lens = new THREE.MeshPhysicalMaterial({ color: 0x0d1d24, roughness: 0.05, metalness: 0.7, clearcoat: 1, envMapIntensity: 1.5 });
  const ledAmber = new THREE.MeshBasicMaterial({ color: new THREE.Color(3.6, 2.0, 0.7) });
  const ledTeal = new THREE.MeshBasicMaterial({ color: new THREE.Color(0.5, 2.6, 2.8) });

  function register(group, name, meta, homeX, homeZ, surfaceY, homeYaw = 0, blockR = 0.06) {
    const halfH = meta.halfH;
    const radius = meta.radius;
    group.position.set(homeX, surfaceY + halfH, homeZ);
    group.rotation.y = homeYaw;
    group.userData = {
      name, halfH, radius, homeX, homeZ, homeYaw,
      restY: surfaceY + halfH, surface: surfaceY > 0.3 ? 'bar' : 'floor', blockR, heldBy: null,
    };
    apt.add(group);
    const blob = kit.blob(apt, homeX, homeZ, radius * 3.1, radius * 3.1, 0.42, 0, 0.019);
    blob.visible = surfaceY < 0.3;
    list.push({
      group, name, halfH, radius, blob, homeX, homeZ, homeYaw,
      restY: surfaceY + halfH, surface: surfaceY > 0.3 ? 'bar' : 'floor',
      blockR, fall: null, heldBy: null, gripW: meta.gripW ?? radius * 0.8,
      level: 'apt', disposed: false,       // which floor the item currently rests on
    });
    return group;
  }

  /* ---- the pick-zone floor decal (a printed brass-cream target) ---- */
  {
    const tex = makeCanvasTexture(512, 512, (g) => {
      g.clearRect(0, 0, 512, 512);
      const cx = 256, cy = 256;
      // soft inner wash
      const grad = g.createRadialGradient(cx, cy, 60, cx, cy, 238);
      grad.addColorStop(0, 'rgba(244,229,204,0.16)');
      grad.addColorStop(0.72, 'rgba(244,229,204,0.07)');
      grad.addColorStop(1, 'rgba(244,229,204,0)');
      g.fillStyle = grad; g.beginPath(); g.arc(cx, cy, 238, 0, Math.PI * 2); g.fill();
      g.strokeStyle = 'rgba(250,236,212,0.9)'; g.lineWidth = 5;
      g.beginPath(); g.arc(cx, cy, 226, 0, Math.PI * 2); g.stroke();
      g.setLineDash([13, 13]); g.lineWidth = 3; g.strokeStyle = 'rgba(250,236,212,0.66)';
      g.beginPath(); g.arc(cx, cy, 202, 0, Math.PI * 2); g.stroke(); g.setLineDash([]);
      for (let i = 0; i < 48; i++) {
        const a = (i / 48) * Math.PI * 2;
        const r0 = i % 4 === 0 ? 188 : 194, r1 = 202;
        g.strokeStyle = i % 4 === 0 ? 'rgba(250,236,212,0.92)' : 'rgba(250,236,212,0.5)';
        g.lineWidth = i % 4 === 0 ? 4 : 2;
        g.beginPath(); g.moveTo(cx + Math.cos(a) * r0, cy + Math.sin(a) * r0); g.lineTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); g.stroke();
      }
      g.textAlign = 'center'; g.textBaseline = 'middle';
      g.fillStyle = 'rgba(252,240,218,0.96)';
      g.font = '600 40px Bahnschrift, "Segoe UI", Arial, sans-serif';
      g.fillText('P I C K   Z O N E', cx, 62);
      g.font = '500 23px Bahnschrift, "Segoe UI", Arial, sans-serif';
      g.fillStyle = 'rgba(250,232,200,0.8)';
      g.fillText('ORANGE  →  TABLE', cx, 446);
      // four brass corner ticks
      for (const [dx, dy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
        g.strokeStyle = 'rgba(250,232,200,0.85)'; g.lineWidth = 4;
        g.beginPath(); g.moveTo(cx + dx * 170, cy + dy * 214); g.lineTo(cx + dx * 190, cy + dy * 214); g.stroke();
      }
    });
    const mat = new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0.86, depthWrite: false, toneMapped: true });
    const m = new THREE.Mesh(new THREE.PlaneGeometry(0.66, 0.66), mat);
    // EAST UNIT (v4, un-mirrored real-home layout): the robot walks up to the PICK ZONE
    // from the south (start pose facing north) — orient the decal (rotation.z = π) so the
    // lettering reads upright from the approach side.
    m.rotation.x = -Math.PI / 2; m.rotation.z = 0;
    m.name = 'PickZoneDecal';
    m.position.set(1.65, 0.0155, -2.72);      // EAST UNIT (v4): pick-zone decal (0.30 m west of the old mirror spot)
    m.renderOrder = 1;
    apt.add(m);
    // two small brass inlay pins at the target corners (reads well from the chase camera)
    for (const [dx, dz] of [[-0.285, 0.285], [0.285, 0.285]]) {
      kit.cyl(apt, 0.012, 0.014, 0.006, brass, 1.65 + dx, 0.012, -2.72 + dz, { seg: 16, cast: false });
    }
  }

  /* ---- 01 · an orange, the hero of the task ---- */
  {
    const g = new THREE.Group(); g.name = 'Orange';
    kit.sphere(g, 0.045, orangeMat, 0, 0, 0, { seg: 28, hseg: 20, sy: 0.95, cast: true });
    // dimpled top / stem
    kit.cyl(g, 0.004, 0.006, 0.02, new THREE.MeshStandardMaterial({ color: 0x5a4726, roughness: 0.8 }), 0.002, 0.045, 0, { seg: 8, cast: false });
    const leaf = kit.sphere(g, 0.016, leafMat, 0.026, 0.052, 0.006, { seg: 12, hseg: 8, sx: 1.5, sy: 0.22, sz: 0.75, cast: false });
    leaf.rotation.z = -0.38; leaf.rotation.y = 0.5;
    // tiny produce sticker
    kit.cyl(g, 0.013, 0.013, 0.002, new THREE.MeshStandardMaterial({ color: 0xe8d9a8, roughness: 0.8 }), -0.024, 0.03, 0.028, { rx: Math.PI / 2, rz: 0.5, seg: 12, cast: false });
    register(g, 'Orange / 01', { halfH: 0.045, radius: 0.048, gripW: 0.046 }, 1.65, -2.72, 0, 0.4, 0.06);
  }

  /* ---- 02 · a small kraft parcel ---- */
  {
    const g = new THREE.Group(); g.name = 'Parcel';
    kit.rbox(g, 0.132, 0.088, 0.108, 0.012, kraft, 0, 0, 0, { segments: 4, cast: true });
    kit.box(g, 0.136, 0.012, 0.044, tape, 0, 0.044, 0, { cast: false });
    kit.box(g, 0.044, 0.012, 0.11, tape, 0, 0.044, 0, { cast: false });
    kit.box(g, 0.016, 0.004, 0.112, new THREE.MeshStandardMaterial({ color: 0x8d352c, roughness: 0.7 }), 0, 0.0475, 0, { cast: false });
    const lab = new THREE.Mesh(new THREE.PlaneGeometry(0.07, 0.042), new THREE.MeshStandardMaterial({ map: labelTex({ title: 'HAB–02', sub: 'FRAGILE', w: 256, h: 160, titleSize: 54, bg: '#efe4cd', fg: '#3c342a', accent: '#9a5a3c' }), roughness: 0.82 }));
    lab.rotation.x = -Math.PI / 2; lab.rotation.z = -0.38; lab.position.set(0.02, 0.0455, 0.028);
    g.add(lab);
    register(g, 'Parcel / 02', { halfH: 0.044, radius: 0.085, gripW: 0.066 }, 0.80, -2.55, 0, 0.2, 0.06);
  }

  /* ---- 03 · a spare battery cell ---- */
  {
    const g = new THREE.Group(); g.name = 'SpareCell';
    kit.rbox(g, 0.10, 0.066, 0.074, 0.018, cream, 0, 0, 0, { segments: 4, cast: true });
    kit.rbox(g, 0.076, 0.008, 0.05, 0.004, dark, 0, 0.036, 0, { segments: 2, cast: false });
    kit.box(g, 0.07, 0.004, 0.014, tealMat, 0, 0.041, 0.014, { cast: false });
    for (const sz of [-0.02, 0.02]) kit.cyl(g, 0.011, 0.011, 0.012, brass, 0.0, 0.041, sz, { seg: 12, cast: false });
    kit.box(g, 0.02, 0.006, 0.008, ledTeal, 0.0, 0.037, 0.026, { cast: false });
    register(g, 'Spare cell / 03', { halfH: 0.033, radius: 0.07, gripW: 0.05 }, 1.25, -2.95, 0, -0.35, 0.06);
  }

  /* ---- 04 · brass canister waiting on the bar ---- */
  {
    const g = new THREE.Group(); g.name = 'BrassCanister';
    kit.cyl(g, 0.048, 0.053, 0.17, copper, 0, 0, 0, { seg: 28, cast: true });
    kit.cyl(g, 0.055, 0.055, 0.018, brass, 0, 0.076, 0, { seg: 28, cast: true });
    kit.cyl(g, 0.04, 0.048, 0.016, brass, 0, -0.079, 0, { seg: 28, cast: true });
    kit.cyl(g, 0.042, 0.042, 0.02, brass, 0, 0.094, 0, { seg: 24, cast: true });
    kit.cyl(g, 0.013, 0.013, 0.018, dark, 0, 0.108, 0, { seg: 14, cast: true });
    kit.cyl(g, 0.0495, 0.0495, 0.045, cream, 0, 0.01, 0, { seg: 28, cast: false });
    kit.cyl(g, 0.0502, 0.0502, 0.005, new THREE.MeshStandardMaterial({ color: 0x9c3f2a, roughness: 0.6 }), 0, 0.03, 0, { seg: 28, cast: false });
    register(g, 'Canister / 04', { halfH: 0.085, radius: 0.055, gripW: 0.046 }, 2.38, -0.35, 0.76, 0.3, 0.06);
  }

  /* ---- 05 · a sensor module waiting on the bar ---- */
  {
    const g = new THREE.Group(); g.name = 'SensorModule';
    kit.rbox(g, 0.112, 0.078, 0.092, 0.02, cream, 0, 0, 0, { segments: 4, cast: true });
    kit.rbox(g, 0.098, 0.018, 0.078, 0.008, dark, 0, 0.038, 0, { segments: 2, cast: false });
    kit.cyl(g, 0.024, 0.028, 0.014, brass, 0, 0.052, -0.012, { seg: 22, cast: true });
    kit.cyl(g, 0.015, 0.015, 0.008, lens, 0, 0.061, -0.012, { seg: 18, cast: false });
    for (const sx of [-0.032, 0.032]) kit.box(g, 0.012, 0.016, 0.008, brass, sx, -0.01, 0.048, { cast: false });
    kit.box(g, 0.055, 0.006, 0.018, ledAmber, 0, 0.036, 0.03, { cast: false });
    kit.cyl(g, 0.004, 0.004, 0.075, dark, 0.038, 0.06, -0.03, { seg: 8, cast: false });
    kit.sphere(g, 0.008, ledTeal, 0.038, 0.1, -0.03, { seg: 8, hseg: 6, cast: false });
    register(g, 'Sensor / 05', { halfH: 0.04, radius: 0.075, gripW: 0.052 }, 2.38, -0.72, 0.76, 0.25, 0.06);
  }

  /* ---- brass landing inlay on the marble island (target ring) ---- */
  {
    const ringMat = new THREE.MeshStandardMaterial({ color: 0xc9a063, roughness: 0.32, metalness: 0.85 });
    const ringMatD = new THREE.MeshStandardMaterial({ color: 0x7a5a2e, roughness: 0.42, metalness: 0.7 });
    const mkRing = (rIn, rOut, mat, y) => {
      const m = new THREE.Mesh(new THREE.RingGeometry(rIn, rOut, 56), mat);
      m.rotation.x = -Math.PI / 2; m.position.set(2.26, y, -1.08); m.receiveShadow = true; apt.add(m); return m;
    };
    mkRing(0.070, 0.080, ringMat, 0.7616);
    mkRing(0.050, 0.054, ringMatD, 0.7616);
    for (let i = 0; i < 4; i++) {
      const a = i * Math.PI / 2 + Math.PI / 4;
      const m = new THREE.Mesh(new THREE.PlaneGeometry(0.012, 0.03), ringMat);
      m.rotation.x = -Math.PI / 2; m.rotation.z = -a;
      m.position.set(2.26 + Math.cos(a) * 0.062, 0.7617, -1.08 + Math.sin(a) * 0.062);
      apt.add(m);
    }
  }

  /* ---- 06 · the kitchen's food-waste bag: carry it downstairs to the green bin ---- */
  {
    const g = new THREE.Group(); g.name = 'FoodWasteBag';
    const bagMat = new THREE.MeshStandardMaterial({ color: 0xb3ad80, roughness: 0.84, metalness: 0.0 });
    const bagMatD = new THREE.MeshStandardMaterial({ color: 0x8e8a62, roughness: 0.9 });
    const tieMat = new THREE.MeshStandardMaterial({ color: 0x4f7340, roughness: 0.78 });
    // plump compostable pouch with a flat weighted base
    kit.sphere(g, 0.125, bagMat, 0, -0.012, 0, { sx: 0.95, sy: 0.82, sz: 1.02, seg: 26, hseg: 18, cast: true });
    kit.rbox(g, 0.195, 0.046, 0.18, 0.03, bagMatD, 0, -0.084, 0, { segments: 4, cast: true });
    // gathered neck + jute tie with two tied ears
    kit.cyl(g, 0.072, 0.094, 0.052, bagMat, 0, 0.07, 0, { seg: 24, cast: true });
    kit.cyl(g, 0.032, 0.054, 0.062, bagMatD, 0, 0.115, 0, { seg: 22, cast: true });
    kit.cyl(g, 0.039, 0.039, 0.017, tieMat, 0, 0.123, 0, { seg: 22, cast: true });
    for (const s of [-1, 1]) {
      kit.sphere(g, 0.03, bagMatD, s * 0.03, 0.158, 0.004, { sx: 0.72, sy: 1.05, sz: 0.72, seg: 14, hseg: 10, cast: true });
    }
    // printed label — a cream sticker with the green food-waste mark
    const labelTex = makeCanvasTexture(256, 176, (c) => {
      c.fillStyle = '#f1ead2'; c.fillRect(0, 0, 256, 176);
      c.strokeStyle = '#3f6a3c'; c.lineWidth = 9; c.strokeRect(8, 8, 240, 160);
      c.fillStyle = '#2f5a35'; c.textAlign = 'center'; c.textBaseline = 'middle';
      c.font = '700 68px "Microsoft YaHei", "Segoe UI", Arial, sans-serif';
      c.fillText('厨余', 128, 62);
      c.font = '700 36px Bahnschrift, "Segoe UI", Arial, sans-serif';
      c.fillText('FOOD WASTE', 128, 130);
    });
    const lab = new THREE.Mesh(new THREE.PlaneGeometry(0.088, 0.0605), new THREE.MeshStandardMaterial({ map: labelTex, roughness: 0.82 }));
    lab.position.set(0, 0.012, 0.1265);
    g.add(lab);
    // a little green leaf tag knotted to the neck
    kit.box(g, 0.006, 0.058, 0.006, tieMat, 0.05, 0.155, 0.02, { cast: false, rz: -0.5 });
    kit.rbox(g, 0.04, 0.026, 0.004, 0.008, tieMat, 0.078, 0.178, 0.02, { cast: false, rz: -0.5 });
    register(g, 'Food waste bag / 06', { halfH: 0.115, radius: 0.125, gripW: 0.08 }, 5.05, -1.62, 0, 0.25, 0.085);
  }

  return list;
}

/* ====================================================================== *
 *  THE ROBOT
 * ====================================================================== */
export function createMobileManipulator({
  apt, T, M, kit, colliders = [], pickables = [], start = LENEO_START, onEvent = () => {},
  streetColliders = [], streetRoot = null, streetStart = STREET_START, leneo = null,
  extraGraspables = [],
}) {
  if (!leneo || !leneo.geos || !leneo.model) throw new Error('createMobileManipulator: leneo assets missing (await loadLeneoAssets() first)');
  const { model, geos, materials: mats } = leneo;

  const root = new THREE.Group(); root.name = 'LeneoL01';
  root.position.set(start.x, 0, start.z); root.rotation.y = start.yaw;
  apt.add(root);
  // Items the gripper may pick up in addition to the original task pickables
  // (the physics layer registers every loose household object here).
  const graspables = [...pickables, ...extraGraspables];

  /* URDF frame (X fwd, Y left, Z up) → robot-local three frame (x left, y up, z fwd):
   * local = (Y_urdf, Z_urdf, X_urdf).  matrix columns = images of the URDF basis axes. */
  const urdf = new THREE.Group(); urdf.name = 'Leneo_URDF';
  urdf.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(
    new THREE.Vector3(0, 0, 1), new THREE.Vector3(1, 0, 0), new THREE.Vector3(0, 1, 0)));
  root.add(urdf);

  const linkGroups = {};
  for (const ln of Object.keys(model.links)) { const g = new THREE.Group(); g.name = ln; linkGroups[ln] = g; }

  /* ---------------- visual meshes (official LeNeo STLs, simplified) ---------------- */
  let meshCount = 0;
  for (const [ln, vis] of Object.entries(model.links)) {
    const g = linkGroups[ln];
    for (const v of vis) {
      const geo = geos.get(v.mesh); if (!geo) continue;
      const mat = mats[geo.mat] || mats.satin;
      const mesh = new THREE.Mesh(geo.geometry, mat);
      mesh.name = ln + ':' + v.mesh;
      mesh.userData.leneo = { link: ln, mesh: v.mesh, material: geo.mat };
      if (geo.mat === 'pp') { mesh.userData.noBake = true; mesh.renderOrder = 2; }
      mesh.position.set(v.xyz[0], v.xyz[1], v.xyz[2]);
      mesh.quaternion.setFromEuler(new THREE.Euler(v.rpy[0], v.rpy[1], v.rpy[2], 'ZYX'));
      mesh.castShadow = false; mesh.receiveShadow = false;
      g.add(mesh); meshCount++;
    }
  }

  /* ---------------- URDF joint tree ---------------- */
  const jointNodes = {};
  const childLinks = new Set(model.joints.map((j) => j.child));
  const rootLink = Object.keys(model.links).find((ln) => !childLinks.has(ln)) || 'base_link';
  urdf.add(linkGroups[rootLink]);
  for (const j of model.joints) {
    const par = linkGroups[j.parent], ch = linkGroups[j.child];
    if (!par || !ch) continue;
    const jg = new THREE.Group(); jg.name = 'j:' + j.name;
    jg.position.set(j.xyz[0], j.xyz[1], j.xyz[2]);
    jg.quaternion.setFromEuler(new THREE.Euler(j.rpy[0], j.rpy[1], j.rpy[2], 'ZYX'));
    par.add(jg); jg.add(ch);
    jointNodes[j.name] = { node: jg, child: ch, joint: j, axis: new THREE.Vector3(j.axis[0], j.axis[1], j.axis[2]).normalize() };
  }
  const _q = new THREE.Quaternion();
  function setJoint(name, value) {
    const n = jointNodes[name]; if (!n) return;
    if (n.joint.type === 'revolute' || n.joint.type === 'continuous') {
      _q.setFromAxisAngle(n.axis, value); n.child.quaternion.copy(_q);
    } else if (n.joint.type === 'prismatic') {
      n.child.position.copy(n.axis).multiplyScalar(value);
    }
  }

  /* ---------------- single camera: relocate the URDF D435 visual ----------------
   * fpvPose() is now the practical rear-left observation rig above.  The stock URDF camera
   * chain stays in the model for provenance, but its on-mast D435 visual is hidden and a
   * clone is rigidly mounted on the lift carriage where the camera actually looks from.
   * The clone keeps the real D435 / bracket geometry and is pitched 17° up relative to the
   * old 45° mount (28° down total); a slim mast supports it from the carriage. */
  {
    const camFix = model.joints.find((j) => j.name === 'camera_fixed');
    const liftJoint = model.joints.find((j) => j.name === 'lift_joint');
    const camSrc = linkGroups['camera_mount_link'];
    const camCarriage = linkGroups['lift_carriage_link'];
    if (camFix && camSrc && camCarriage) {
      const D2R = Math.PI / 180;
      const rigHome = ROBOT.CAMERA_HOME;
      // Optical centre in lift-carriage URDF coordinates (X forward, Y left, Z up).
      const opt = new THREE.Vector3(
        rigHome[2],
        rigHome[0],
        rigHome[1] - (liftJoint ? liftJoint.xyz[2] : 0.3741487),
      );
      const p0 = new THREE.Vector3(camFix.xyz[0], camFix.xyz[1], camFix.xyz[2]);
      // camera_fixed pitches the lens 45° down; keep that geometry but rotate the whole
      // mount -17° about URDF Y so the optical axis is 28° down.
      const oldDownDeg = (camFix.rpy[1] * 180) / Math.PI;
      const rotY = (-ROBOT.CAMERA_PITCH - oldDownDeg) * D2R;
      const cr = Math.cos(rotY), sr = Math.sin(rotY);
      const off = new THREE.Vector3(p0.x * cr + p0.z * sr, p0.y, -p0.x * sr + p0.z * cr);

      camSrc.visible = false;
      if (linkGroups['camera_link']) linkGroups['camera_link'].visible = false;

      const camClone = camSrc.clone(true);
      camClone.name = 'camera_mount_observation_boom';
      camClone.visible = true;
      camClone.position.copy(opt).sub(off);
      camClone.rotation.set(0, rotY, 0);
      camCarriage.add(camClone);

      // Rear-left mast from the carriage up to the relocated D435 bracket.
      const foot = new THREE.Vector3(-0.18, 0.14, 0.18);
      const head = new THREE.Vector3(camClone.position.x, camClone.position.y, camClone.position.z + 0.015);
      const dir = new THREE.Vector3().subVectors(head, foot);
      const boom = new THREE.Mesh(
        new THREE.CylinderGeometry(0.012, 0.012, dir.length(), 10),
        mats.alu,
      );
      boom.name = 'camera_observation_mast';
      boom.position.copy(foot).addScaledVector(dir, 0.5);
      boom.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize());
      camCarriage.add(boom);
    }
  }

  /* ---------------- arms ---------------- */
  function makeArm(side) {
    const joints = {}, targets = {};
    for (const jn of ARM_JOINTS) {
      const def = model.joints.find((j) => j.name === side + '_' + jn);
      const hv = def && typeof def.home === 'number' ? def.home : ARM_HOME[jn];
      joints[jn] = hv; targets[jn] = hv;
    }
    const anchor = new THREE.Object3D(); anchor.name = side + '_gripAnchor';
    anchor.position.set(model.grip[0], model.grip[1], model.grip[2]);
    linkGroups[side + '_tool0'].add(anchor);
    return { side, joints, targets, anchor, holding: null, gripForce: GRIP_FORCE_DEFAULT, gripAttempted: false, gripResult: null };
  }
  /* single-arm build: ONE SO-101, mounted on the left of the shoulder beam */
  const arms = { left: makeArm('left') };
  const held = { left: null };

  const state = {
    x: start.x, z: start.z, yaw: start.yaw, yawRate: 0, speed: 0,
    lift: 0, liftTarget: 0, odometer: 0, impact: 0, brake: false,
    side: 'left', activeArm: 'left', selected: 0,
    level: 'apt', clock: 0, movingBlocked: false, locked: false,
    holding: null, inspect: false,
    gripForceN: GRIP_FORCE_DEFAULT, gripResult: '', gripBroken: null,
  };
  const wheel = { left: 0, right: 0, caster: 0, swivel: 0 };

  /* ---------------- helpers ---------------- */
  const clampLift = (v) => clamp(v, LIFT_MIN, LIFT_MAX);
  const clampJoint = (jn, v) => clamp(v, ARM_LIMITS[jn][0], ARM_LIMITS[jn][1]);

  function blocked(x, z) {
    const set = state.level === 'street' ? streetColliders : colliders;
    for (const c of set) {
      if (c.disabled) continue;
      const nx = clamp(x, c.x - c.hw, c.x + c.hw);
      const nz = clamp(z, c.z - c.hd, c.z + c.hd);
      const dx = x - nx, dz = z - nz;
      if (dx * dx + dz * dz < ROBOT.R_COLL * ROBOT.R_COLL) return true;
    }
    return false;
  }
  /* soft collision with floor-borne pickables: only blocks motion that closes in */
  function pickBlocked(nx, nz, ox, oz) {
    if (state.level !== 'apt') return false;
    for (const it of pickables) {
      if (it.heldBy || it.fall || it.disposed || it.level !== 'apt') continue;
      if (it.group.position.y > 0.25) continue;
      const lim = ROBOT.R_COLL + it.blockR;
      const p = it.group.position;
      const dn = Math.hypot(nx - p.x, nz - p.z);
      if (dn < lim) {
        const d0 = Math.hypot(ox - p.x, oz - p.z);
        if (dn < d0 - 0.0008) return true;
      }
    }
    return false;
  }

  function updateFalls(dt) {
    for (const it of pickables) {
      if (it.heldBy || !it.fall || it.disposed) continue;
      it.fall.vy -= 9.2 * dt;
      it.group.position.y += it.fall.vy * dt;
      if (it.group.position.y <= it.fall.restY) {
        it.group.position.y = it.fall.restY;
        it.fall = null;
      }
    }
  }

  /* ---------------- physical grasping (no snap, no radius assist) ----------------
   * The gripper can only take an item when it is really between the closing jaws:
   * the item centre must lie inside a small capture prism around the jaw centre
   * (in the gripper's own frame) AND the gripper must be closing.  The item is
   * re-parented WITHOUT moving it (`attach` preserves the world transform), so
   * nothing teleports into the gripper: if the jaws are off, the grasp simply
   * does not happen. */
  // Capture prism in the gripper's own frame (x = tool height axis, y = lateral between the
  // jaws, z = forward along the jaws).  The force-clamped gripper is deliberately coarse:
  // the open SO-101 jaws span about 10 cm and the finger pads extend several cm beyond the
  // tool0 anchor, so a pickable whose centre is within 7 cm vertically / 8.5 cm laterally /
  // 11 cm forward is treated as sitting between or against the closing pads.  Nothing is
  // teleported or snapped: attach() preserves the world transform and only fires on an
  // explicit clamp command or manual closing.  Force decides whether it holds or breaks.
  const GRASP_PRISM = { x: 0.070, y: 0.085, z: 0.110 };
  const GRASP_CLOSE_ANGLE = 0.78;
  // Physical force classes (fixed, hard-coded; the model picks one of the N levels by
  // looking at the object).  Fragile glass/ceramic breaks above 3 N; heavy items need 5 N
  // or 10 N; soft light things only need 1 N.  No force value changes the prism above.
  function gripSpecFor(it) {
    const label = [it.name, it.nameEn, it.kind, it.category].filter(Boolean).join(' ');
    const fragile = /红酒杯|酒杯|玻璃|glass|wine|瓷|ceramic|porcelain|花瓶|vase|碗|bowl|盘|plate|瓶|bottle/i.test(label);
    if (fragile) return { fragile: true, minN: 1, maxN: 3 };
    if (/餐巾|布|napkin|cloth|枕头|抱枕|cushion|pillow|纸|paper|袋|bag/i.test(label) && (Number(it.mass) || 0) < 1.8) {
      return { fragile: false, minN: 1, maxN: Infinity };
    }
    const mass = Number(it.mass) || 0.2;
    return { fragile: false, minN: mass >= 4.0 ? 10 : (mass >= 1.8 ? 5 : 2), maxN: Infinity };
  }
  function setGripResult(a, res) {
    a.gripResult = res;
    state.gripForceN = res.force;
    state.gripResult = res.ok ? `已用${res.force}N夹住 ${res.item}`
      : (res.reason === 'break' ? `${res.force}N 把 ${res.item} 夹碎了`
        : (res.reason === 'weak' ? `${res.force}N 夹不住 ${res.item}（至少需要 ${res.minN}N）`
          : `${res.force}N 夹空：两指之间没有物品`));
    if (res.reason === 'break') state.gripBroken = res.item;
    onEvent('grip', res);
  }
  function attachItem(side, it) {
    const a = arms[side];
    if (!a || a.holding || it.heldBy || it.disposed) return false;
    root.updateMatrixWorld(true);
    a.anchor.attach(it.group);
    it.heldBy = side; it.fall = null; it.binDrop = false;
    it.level = state.level; it.surface = 'held';
    if (it.blob) it.blob.visible = false;
    a.holding = it; held[side] = it; state.holding = it;
    const wp = it.group.getWorldPosition(new THREE.Vector3());
    onEvent('grab', { name: it.name, item: it, side, x: wp.x, y: wp.y, z: wp.z, level: state.level });
    return true;
  }

  /* called from update: fingers closing onto a pickable that sits between the jaws.
   * No 16 cm magnet, no target preference, no fetch hook: only real proximity
   * inside the closing jaws. */
  function tryAttach(side) {
    const a = arms[side];
    if (!a || a.holding) return false;
    if (a.joints.gripper > GRASP_CLOSE_ANGLE) return false;
    const force = a.gripForce || GRIP_FORCE_DEFAULT;
    root.updateMatrixWorld(true);
    let best = null, bestScore = Infinity;
    for (const it of graspables) {
      if (it.heldBy || it.fall || it.disposed) continue;
      if (it.level !== state.level) continue;
      const p = it.group.getWorldPosition(new THREE.Vector3());
      const l = a.anchor.worldToLocal(p.clone());
      if (Math.abs(l.x) > GRASP_PRISM.x || Math.abs(l.y) > GRASP_PRISM.y || Math.abs(l.z) > GRASP_PRISM.z) continue;
      const score = Math.hypot(l.x, l.y, l.z);
      if (score < bestScore) { bestScore = score; best = it; }
    }
    if (!best) { setGripResult(a, { force, ok: false, reason: 'empty' }); return false; }
    const spec = gripSpecFor(best);
    if (force < spec.minN) { setGripResult(a, { force, ok: false, reason: 'weak', item: best.name, minN: spec.minN }); return false; }
    if (spec.fragile && force > spec.maxN) {
      best.broken = true; best.disposed = true; best.heldBy = null; best.fall = null;
      if (best.group && best.group.parent) best.group.parent.remove(best.group);
      if (best.blob && best.blob.parent) best.blob.parent.remove(best.blob);
      setGripResult(a, { force, ok: false, reason: 'break', item: best.name });
      return false;
    }
    const ok = attachItem(side, best);
    if (ok) setGripResult(a, { force, ok: true, item: best.name, fragile: spec.fragile });
    return ok;
  }

  // Fixed-force clamp command.  The model names one of GRIP_FORCE_LEVELS; the gripper
  // closes and applies that force.  Whether it catches/holds/crushes is decided by the
  // real contact prism and the object's hard-coded force class, never by task memory.
  function clampGrip(forceN) {
    const f = Number(forceN);
    if (!GRIP_FORCE_LEVELS.includes(f)) return null;
    const a = arms.left;
    a.gripForce = f;
    a.gripAttempted = false;
    a.gripResult = null;
    a.targets.gripper = ARM_LIMITS.gripper[0];
    state.gripForceN = f;
    state.gripResult = '';
    onEvent('gripCmd', { force: f });
    return f;
  }
  function setGripForce(forceN) {
    const f = Number(forceN);
    if (!GRIP_FORCE_LEVELS.includes(f)) return null;
    arms.left.gripForce = f;
    state.gripForceN = f;
    return f;
  }

  function releaseHeld(side, opts = {}) {
    const it = held[side]; if (!it) return null;
    const a = arms[side];
    root.updateMatrixWorld(true);
    const wp = it.group.getWorldPosition(new THREE.Vector3());
    const wq = it.group.getWorldQuaternion(new THREE.Quaternion());
    const par = (state.level === 'street' && streetRoot) ? streetRoot : apt;
    par.attach(it.group);
    const p = par.worldToLocal(wp.clone());
    const eul = new THREE.Euler().setFromQuaternion(wq, 'YXZ');
    it.group.position.set(p.x, Math.max(0.02, p.y), p.z);
    it.group.quaternion.setFromEuler(new THREE.Euler(0, eul.y, 0));
    a.holding = null; held[side] = null; it.heldBy = null;
    if (state.holding === it) state.holding = held.left || null;
    const sup = supportYAt(p.x, p.z);
    const restY = sup.y + it.halfH;
    it.restY = restY; it.surface = sup.surface; it.level = state.level;
    if (it.group.position.y > restY + 0.003) it.fall = { vy: 0, restY };
    else { it.group.position.y = restY; it.fall = null; }
    if (it.blob) {
      it.blob.visible = sup.surface === 'floor' && state.level === 'apt';
      if (state.level === 'apt' && it.blob.parent !== apt) apt.add(it.blob);
      it.blob.position.x = p.x; it.blob.position.z = p.z;
    }
    if (!opts.silent) {
      onEvent('release', { name: it.name, item: it, side, surface: sup.surface, x: p.x, z: p.z, y: it.group.position.y, restY, level: state.level, rest: restY });
    }
    return { x: p.x, y: it.group.position.y, z: p.z, surface: sup.surface, restY, level: state.level };
  }

  /* ---------------- public commands ---------------- */
  function setSide(side) {
    // single-arm build: only the left SO-101 exists; 'right' is ignored (no switch, no event)
    if (side !== 'left') return state.side;
    state.side = 'left'; state.activeArm = 'left';
    onEvent('side', { side: 'left' });
    return 'left';
  }
  function selectJoint(i) {
    i = Math.round(Number(i));
    if (!Number.isFinite(i)) return state.selected;
    state.selected = ((i % ARM_JOINTS.length) + ARM_JOINTS.length) % ARM_JOINTS.length;
    onEvent('select', { index: state.selected, joint: ARM_JOINTS[state.selected] });
    return state.selected;
  }
  function nudgeLift(delta) {
    state.liftTarget = clampLift(state.liftTarget + delta);
    state.lift = state.liftTarget;          // R/F is a direct 10 mm actuator nudge (control.py)
    return state.lift;
  }
  function setLiftTarget(v) { state.liftTarget = clampLift(v); return state.liftTarget; }
  function setLift(v) { state.lift = state.liftTarget = clampLift(v); return state.lift; }
  function homePose() {
    for (const side of ['left']) {
      const a = arms[side];
      for (const jn of ARM_JOINTS) a.targets[jn] = ARM_HOME[jn];
      a.gripAttempted = false;
    }
    state.gripResult = '';
    state.liftTarget = 0;
    state.speed = 0; state.yawRate = 0; state.brake = true;
    onEvent('home', {});
  }
  function setInspect(open) {
    state.inspect = !!open;
    mats.pp.opacity = state.inspect ? 0.24 : 0.94;
    mats.pp.depthWrite = !state.inspect;
    mats.pp.needsUpdate = true;
    onEvent('inspect', { open: state.inspect, opacity: mats.pp.opacity });
    return state.inspect;
  }
  function setArmPose(side, values) {
    const a = arms[side]; if (!a) return false;
    if (Array.isArray(values)) {
      for (let i = 0; i < 6; i++) {
        if (values[i] === undefined) continue;
        const jn = ARM_JOINTS[i];
        const v = clampJoint(jn, Number(values[i]));
        a.joints[jn] = v; a.targets[jn] = v;
      }
    } else if (values && typeof values === 'object') {
      for (const jn of ARM_JOINTS) {
        if (values[jn] === undefined) continue;
        const v = clampJoint(jn, Number(values[jn]));
        a.joints[jn] = v; a.targets[jn] = v;
      }
    }
    return true;
  }
  function setPose(x, z, yaw) {
    if (typeof x === 'number') state.x = x;
    if (typeof z === 'number') state.z = z;
    if (typeof yaw === 'number') state.yaw = wrapAngle(yaw);
    state.speed = 0; state.yawRate = 0;
    root.position.set(state.x, 0, state.z); root.rotation.y = state.yaw;
  }
  function setLevel(level, parent) {
    const isStreet = level === 'street';
    const par = isStreet ? (parent || streetRoot || apt) : (parent || apt);
    const prev = state.level;
    state.level = isStreet ? 'street' : 'apt';
    if (par) par.add(root);
    root.position.set(state.x, 0, state.z);
    root.rotation.y = state.yaw;
    state.speed = 0; state.yawRate = 0; state.brake = true; state.impact = 0;
    for (const side of ['left']) {
      if (held[side]) { held[side].level = state.level; held[side].surface = 'held'; }
    }
    if (prev !== state.level) {
      for (const it of pickables) { if (it.heldBy && it.level !== state.level) it.level = state.level; }
    }
  }
  function reset() {
    for (const side of ['left']) if (held[side]) releaseHeld(side, { silent: true });
    const base = state.level === 'street' ? streetStart : start;
    state.x = base.x; state.z = base.z; state.yaw = base.yaw;
    state.speed = 0; state.yawRate = 0; state.impact = 0; state.odometer = 0; state.brake = true; state.movingBlocked = false;
    state.lift = 0; state.liftTarget = 0;
    state.side = 'left'; state.activeArm = 'left'; state.selected = 0;
    for (const side of ['left']) {
      const a = arms[side];
      for (const jn of ARM_JOINTS) { a.joints[jn] = ARM_HOME[jn]; a.targets[jn] = ARM_HOME[jn]; }
      a.gripForce = GRIP_FORCE_DEFAULT; a.gripAttempted = false; a.gripResult = null;
    }
    state.gripForceN = GRIP_FORCE_DEFAULT; state.gripResult = ''; state.gripBroken = null;
    wheel.left = 0; wheel.right = 0; wheel.caster = 0; wheel.swivel = 0;
    state.inspect = false; mats.pp.opacity = 0.94; mats.pp.depthWrite = true; mats.pp.needsUpdate = true;
    root.position.set(state.x, 0, state.z); root.rotation.y = state.yaw;
    applyAllJoints();
    root.updateMatrixWorld(true);
  }

  function applyArmJoints(side) {
    const a = arms[side];
    for (const jn of ARM_JOINTS) setJoint(side + '_' + jn, a.joints[jn]);
  }
  function applyAllJoints() {
    setJoint('lift_joint', state.lift);
    setJoint('left_wheel_joint', wheel.left); setJoint('right_wheel_joint', wheel.right);
    setJoint('left_caster_swivel_joint', wheel.swivel); setJoint('right_caster_swivel_joint', wheel.swivel);
    setJoint('left_caster_wheel_joint', -wheel.caster); setJoint('right_caster_wheel_joint', -wheel.caster);
    applyArmJoints('left');
  }

  /* ---------------- FK helpers ---------------- */
  function armTipLocal(side) {
    const a = arms[side];
    const w = a.anchor.getWorldPosition(new THREE.Vector3());
    return root.worldToLocal(w);
  }
  function armToolLocal(side) {
    const w = linkGroups[side + '_tool0'].getWorldPosition(new THREE.Vector3());
    return root.worldToLocal(w);
  }
  function armWorldTip(side) {
    return arms[side].anchor.getWorldPosition(new THREE.Vector3());
  }
  function fpvPose() {
    // The robot's ONLY camera: a D435 on a rear-left observation boom above the lift
    // carriage (practical modification; not the stock URDF camera_fixed position).  Rigid
    // body-mounted camera — follows the real lift joint (1.38 m above the floor at the top
    // of the 0.60 m stroke, 1.016 m at lift = 0), 0.28 m behind and 0.14 m left of the deck
    // origin.  Fixed 28° downward, vertical FOV 58° at 640×480; no gimbal, pan/tilt,
    // over-the-shoulder, rear or wrist camera in this build.
    return { x: ROBOT.CAMERA_HOME[0], y: ROBOT.CAMERA_HOME[1] + state.lift, z: ROBOT.CAMERA_HOME[2], pitchDeg: ROBOT.CAMERA_PITCH, vfov: ROBOT.CAMERA_VFOV, lookDistance: 2.0, width: 640, height: 480 };
  }

  /* ---------------- per-frame update ---------------- */
  const _input = { drive: null, lift: null, arm: null };
  function update(rawInput = {}, dt = 1 / 60) {
    dt = clamp(Number(dt) || 0, 0, 0.05);
    state.clock += dt;
    const drv = rawInput.drive || {};
    const liftIn = rawInput.lift || {};
    state.locked = !!rawInput.locked;
    if (rawInput.home) homePose();

    /* 1 · keyboard arm input (LeNeo control.py: selected arm, selected joint, 0.6 rad/s) */
    if (rawInput.arm) {
      const list = Array.isArray(rawInput.arm) ? rawInput.arm : [rawInput.arm];
      for (const ai of list) {
        if (!ai || !ai.side || ai.joint === undefined || ai.joint === null) continue;
        const a = arms[ai.side]; if (!a) continue;
        const jn = typeof ai.joint === 'number' ? ARM_JOINTS[ai.joint] : ai.joint;
        if (!jn || !(jn in a.targets)) continue;
        a.targets[jn] = clampJoint(jn, a.targets[jn] + (Number(ai.rate) || 0) * dt);
      }
    }

    /* 2 · lift: Q/E = 0.05 m/s, R/F nudge handled in nudgeLift(); autopilot passes an
     *     absolute target which the servo follows at LIFT_TRACK_RATE. */
    if (liftIn.target !== undefined) state.liftTarget = clampLift(Number(liftIn.target) || 0);
    else state.liftTarget = clampLift(state.liftTarget + (Number(liftIn.vel) || 0) * dt + (Number(liftIn.step) || 0));
    {
      const d = state.liftTarget - state.lift;
      state.lift += clamp(d, -LIFT_TRACK_RATE * dt, LIFT_TRACK_RATE * dt);
      if (Math.abs(state.liftTarget - state.lift) < 1e-5) state.lift = state.liftTarget;
    }

    /* 3 · joint servo tracking (targets ← current, max 2 rad/s) */
    for (const side of ['left']) {
      const a = arms[side];
      for (const jn of ARM_JOINTS) {
        a.targets[jn] = clampJoint(jn, a.targets[jn]);
        const d = a.targets[jn] - a.joints[jn];
        a.joints[jn] += clamp(d, -ARM_TRACK_RATE * dt, ARM_TRACK_RATE * dt);
      }
    }

    /* 4 · differential base — LeNeo direct velocity mapping: W/S 0.15 m/s, A/D 0.55 rad/s, stop on release */
    let lin = Number(drv.linear) || 0;
    let ang = Number(drv.angular) || 0;
    if (drv.brake || rawInput.locked) { lin = 0; ang = 0; }
    state.brake = !!drv.brake;
    state.speed = clamp(lin, -LINEAR, LINEAR);
    state.yawRate = clamp(ang, -ANGULAR, ANGULAR);
    let dsL = 0, dsR = 0;
    if (dt > 0) {
      state.yaw = wrapAngle(state.yaw + state.yawRate * dt);
      const ds = state.speed * dt;
      const ox = state.x, oz = state.z;
      let nx = state.x + Math.sin(state.yaw) * ds;
      let nz = state.z + Math.cos(state.yaw) * ds;
      let hit = false;
      if (blocked(nx, nz) || pickBlocked(nx, nz, ox, oz)) {
        const ax = state.x + Math.sin(state.yaw) * ds, az = state.z;
        const bx = state.x, bz = state.z + Math.cos(state.yaw) * ds;
        // Only accept a slide axis that actually moves the robot. A head-on
        // hit at yaw = 0/±π/2 gives an axis with ~zero displacement, which
        // used to fall through and silently stop without reporting `impact`.
        const canA = Math.abs(ax - ox) > 1e-6 && !blocked(ax, az) && !pickBlocked(ax, az, ox, oz);
        const canB = Math.abs(bz - oz) > 1e-6 && !blocked(bx, bz) && !pickBlocked(bx, bz, ox, oz);
        if (canA) { nx = ax; nz = az; }
        else if (canB) { nx = bx; nz = bz; }
        else { nx = ox; nz = oz; hit = true; }
      }
      state.x = nx; state.z = nz;
      state.movingBlocked = hit;
      if (hit) { state.impact = 1; state.speed = 0; }
      state.odometer += Math.abs(state.speed) * dt;
      dsL = (state.speed + state.yawRate * TRACK / 2) * dt;
      dsR = (state.speed - state.yawRate * TRACK / 2) * dt;
      wheel.left += dsL / WHEEL_R; wheel.right += dsR / WHEEL_R;
      wheel.caster += state.speed * dt / ROBOT.R_CASTER;
      const tgtSw = state.speed > 0.01 ? Math.PI : state.speed < -0.01 ? 0 : wheel.swivel;
      wheel.swivel += wrapAngle(tgtSw - wheel.swivel) * (1 - Math.exp(-12 * dt));
    }
    if (state.impact > 0) state.impact = Math.max(0, state.impact - dt * 2.6);
    root.position.x = state.x; root.position.z = state.z; root.rotation.y = state.yaw;

    /* 5 · apply joints, update matrices, then explicit gripper assist */
    applyAllJoints();
    root.updateMatrixWorld(true);
    for (const side of ['left']) {
      const a = arms[side];
      if (a.holding) {
        if (a.joints.gripper >= GRIP_RELEASE) releaseHeld(side);
      } else if (a.joints.gripper <= GRASP_CLOSE_ANGLE && !a.gripAttempted) {
        a.gripAttempted = true;
        tryAttach(side);
      }
      if (!a.holding && a.joints.gripper > 1.15) a.gripAttempted = false;
    }

    updateFalls(dt);
    state.holding = held.left || null;
  }

  /* ---------------- telemetry ---------------- */
  function armTelemetry(side) {
    const a = arms[side];
    const joints = {}, degrees = {};
    for (const jn of ARM_JOINTS) { joints[jn] = a.joints[jn]; degrees[jn] = a.joints[jn] / DEG; }
    const gripPct = clamp((GRIP_HOME - a.joints.gripper) / (GRIP_HOME - ARM_LIMITS.gripper[0]), 0, 1) * 100;
    const tip = armTipLocal(side);
    const tool = armToolLocal(side);
    const holding = a.holding ? a.holding.name : null;
    return {
      side, active: state.side === side,
      joints, targets: { ...a.targets }, jointsDeg: ARM_JOINTS.map((j) => degrees[j]), degrees,
      gripper: a.joints.gripper, gripperTarget: a.targets.gripper, gripPct: Math.round(gripPct * 10) / 10,
      closed: a.joints.gripper < 0.92, holding, heldBy: holding ? side : null,
      state: holding ? 'HOLDING' : (a.joints.gripper < 0.92 ? 'CLOSED' : (a.joints.gripper < 1.45 ? 'CLOSING' : 'OPEN')),
      tipLocal: { x: tip.x, y: tip.y, z: tip.z }, toolLocal: { x: tool.x, y: tool.y, z: tool.z },
    };
  }
  function telemetry() {
    root.updateMatrixWorld(true);
    const aL = armTelemetry('left');
    const act = aL;
    const liftPct = clamp((state.lift - LIFT_MIN) / LIFT_STROKE, 0, 1) * 100;
    return {
      x: state.x, z: state.z, yaw: state.yaw, speed: state.speed, yawRate: state.yawRate,
      side: state.side, activeArm: state.side, selected: state.selected, selectedJoint: ARM_JOINTS[state.selected],
      joints: { ...act.joints }, targets: { ...act.targets }, jointsDeg: [...act.jointsDeg],
      gripper: act.gripper, tipLocal: { ...act.tipLocal }, toolLocal: { ...act.toolLocal },
      arms: { left: aL },
      lift: state.lift, liftTarget: state.liftTarget, liftMin: LIFT_MIN, liftMax: LIFT_MAX,
      liftMm: Math.round(state.lift * 1000), liftPct: Math.round(liftPct * 10) / 10,
      liftRate: LIFT_RATE, liftStep: LIFT_STEP,
      holding: state.holding ? state.holding.name : null,
      heldBy: { left: held.left ? held.left.name : null },
      gripForceN: state.gripForceN, gripResult: state.gripResult, gripBroken: state.gripBroken,
      odometer: state.odometer, impact: state.impact, brake: state.brake, level: state.level,
      movingBlocked: state.movingBlocked, clock: state.clock, inspect: state.inspect, ppOpacity: mats.pp.opacity,
      linearRate: LINEAR, angularRate: ANGULAR, armRate: ARM_RATE,
    };
  }

  applyAllJoints();
  root.updateMatrixWorld(true);

  return {
    root, urdf, linkGroups, jointNodes, arms, state, model, geos, materials: mats, spec: ROBOT,
    singleArm: true, sides: ['left'],
    update, telemetry, updateFalls,
    /* commands */
    setSide, selectJoint, setArmPose, nudgeLift, setLiftTarget, setLift, homePose, setInspect,
    clampGrip, setGripForce,
    releaseHeld: (side) => releaseHeld(side || state.side),
    reset, setPose, setLevel, fpvPose, armTipLocal, armToolLocal, armWorldTip,
    /* physics-layer hooks */
    addGraspables: (list) => { for (const it of (list || [])) if (it && !graspables.includes(it)) graspables.push(it); return graspables.length; },
    get graspables() { return graspables; },
    applyJoints: applyAllJoints,
    /* read-only-ish */
    get holding() { return state.holding; },
    get tip() { root.updateMatrixWorld(true); return armTipLocal(state.side); },
    get ppOpacity() { return mats.pp.opacity; },
    blocked,
  };
}
