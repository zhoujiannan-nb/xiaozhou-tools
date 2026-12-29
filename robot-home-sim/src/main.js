import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { createTextures } from './textures.js';
import { buildWorld } from './world.js';
import {
  createMobileManipulator, createPickables, supportYAt, loadLeneoAssets,
  LIFT_MIN, LIFT_MAX, LIFT_STROKE, LIFT_RATE, LIFT_STEP, ARM_RATE, LINEAR, ANGULAR,
  TRACK, WHEEL_R, WHEEL_W,
  ARM_JOINTS, ARM_LIMITS, ARM_LIMITS_DEG, ARM_HOME, GRIP_CLOSE, GRIP_OPEN, GRIP_HOME, GRIP_RELEASE,
  ROBOT, LENEO_START, STREET_START, wrapAngle,
} from './robots.js';
import { TASK1 } from './leneo_demo.js';
import { installLightBake } from './lightbake.js';
import { createPhysics } from './physics.js';

// set once the CPU light bake has run (see init): frame() renders straight through it.
let perf = null;

const FLOOR = 9.0;
const STREET_Y = 0.0;
/* EAST UNIT (v4): the real home, un-mirrored from the v3 west-unit build after the user's
 * living/dining photo.  Every x below is in the east-unit plan space (x → −x, yaw → −yaw
 * of the old west literals); the static world root is an identity wrapper (no mirror). */
const FOOD_BIN = { x: -3.46, z: 7.50 };
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const nextFrame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

/* Chinese labels for the five graspable props (names are "Orange / 01" etc.) */
const CN_LABELS = {
  Orange: '橙子', Parcel: '牛皮纸包裹', 'Spare cell': '备用电池', Canister: '黄铜罐', Sensor: '传感器模块',
  'Food waste bag': '厨余垃圾袋',
};
const cleanName = (name) => (name || '').split(' / ')[0].trim();
const cnName = (name) => CN_LABELS[cleanName(name)] || cleanName(name);

/* ------------------------------------------------------------------ *
 *  DOM helpers
 * ------------------------------------------------------------------ */

const loaderBar = $('#loaderBar');
const loaderPct = $('#loaderPct');
const loaderStatus = $('#loaderStatus');
let progressShown = 0;
function setProgress(pct, text) {
  progressShown = Math.max(progressShown, pct);
  if (loaderBar) loaderBar.style.width = Math.round(progressShown) + '%';
  if (loaderPct) loaderPct.textContent = String(Math.round(progressShown)).padStart(2, '0');
  if (text && loaderStatus) loaderStatus.textContent = text;
}
function loaderError(err) {
  console.error('[HABITAT] init failed', err);
  const center = $('.loader-center');
  if (!center) return;
  const st = $('#loaderStatus'); if (st) st.textContent = '场景加载失败 · 请查看下方错误信息';
  const old = $('.loader-error'); if (old) old.remove();
  const pre = document.createElement('div');
  pre.className = 'loader-error';
  pre.textContent = (err && (err.stack || err.message)) || String(err);
  center.appendChild(pre);
}
let toastTimer = null;
function showToast(html, ms = 1900) {
  const el = $('#toast'); if (!el) return;
  el.innerHTML = html;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), ms);
}

/* ------------------------------------------------------------------ *
 *  Scene boot
 * ------------------------------------------------------------------ */

async function init() {
  setProgress(8, '正在唤醒渲染器 · WEBGL 2 …');
  await nextFrame();

  const app = $('#app');
  // Lightweight pipeline: the lighting is baked into vertex colours on the CPU (see
  // lightbake.js), so there are no shadow maps, no HDR post-processing chain and no
  // bloom — one direct renderer.render() per frame at pixelRatio 1.
  const renderer = new THREE.WebGLRenderer({
    antialias: true, powerPreference: 'high-performance', alpha: false, stencil: false,
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = false;
  renderer.domElement.tabIndex = 0;
  app.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, window.innerWidth / window.innerHeight, 0.05, 1800);

  // legacy names kept on window.__SIM__ for probing scripts; the post chain is gone
  const composer = null;
  const bloomPass = null;

  setProgress(20, '正在调色黄昏 · 材质与贴图 …');
  await nextFrame();
  const T = createTextures(renderer);

  setProgress(36, '正在布置四楼 · 115 m² 室内 …');
  await nextFrame();
  const world = buildWorld(scene, renderer, T);
  const { M, kit } = world;

  // The robot and its pickables live in these two "home" groups (4F at y = FLOOR, 1F at
  // street level) in the same east-unit coordinate space as the static world, colliders,
  // cameras and robot state (v4: no mirror anywhere).
  const homeApt = new THREE.Group(); homeApt.name = 'RobotHome_4F'; homeApt.position.y = FLOOR; scene.add(homeApt);
  const homeStreet = new THREE.Group(); homeStreet.name = 'RobotHome_1F'; scene.add(homeStreet);

  setProgress(74, '正在装配 LENEO L–01 · 单臂 SO-101 · 6-DOF …');
  await nextFrame();
  let leneo = null;
  try {
    leneo = await loadLeneoAssets((f, label) => setProgress(76 + f * 10, label || '正在装配 LENEO L–01 · 官方 URDF 网格 …'));
  } catch (err) {
    console.error('[LENEO] asset load failed', err);
    throw new Error('LeNeo 资产加载失败: ' + (err && err.message ? err.message : err));
  }
  const pickables = createPickables({ apt: homeApt, T, M, kit });
  world.grabProps = pickables;
  const orangeItem = pickables.find((it) => cleanName(it.name) === 'Orange') || null;
  const trashItem = pickables.find((it) => cleanName(it.name) === 'Food waste bag') || null;
  const lift = world.elevator;
  const outdoor = world.outdoor;
  const streetRoot = world.streetRoot;
  let physics = null;

  const robot = createMobileManipulator({
    apt: homeApt, T, M, kit,
    colliders: world.colliders,
    streetColliders: world.streetColliders,
    streetRoot: homeStreet,
    streetStart: STREET_START,
    pickables,
    extraGraspables: [],
    start: world.robotStart || LENEO_START,
    leneo,
    onEvent: (type, payload) => {
      if (!payload) return;
      const clean = cleanName(payload.name);
      const cn = cnName(payload.name);
      if (type === 'grab') {
        if (physics) physics.onGrab(payload);
        showToast(`辅助夹持完成 · 已抓住 <em>${cn}</em>`, 1700);
      } else if (type === 'release') {
        if (physics) physics.onRelease(payload);
        if (payload.item === trashItem && payload.level === 'street' && isOverFoodBin(payload.x, payload.z)) {
          startBinDrop(payload.item);
        } else if (payload.surface === 'bar') {
          if (clean === 'Orange') showToast('橙子已放上餐桌 · <em>任务完成 ✓</em>', 2800);
          else showToast(`已放在餐桌 · <em>${cn}</em>`, 1700);
        } else if (payload.item === trashItem) {
          showToast(payload.level === 'street'
            ? '已松开 · 把厨余垃圾袋带到 <em>绿色厨余桶</em> 前再松开夹爪投放'
            : '已松开 · <em>厨余垃圾袋</em> 落在地板上', 2300);
        } else {
          showToast(`已松开 · <em>${cn}</em> 落到地板上`, 1700);
        }
      }
    },
  });
  const arms = robot.arms;

  // ---- full-home physics + per-object collision -------------------------
  // Must run before the CPU light bake: loose items are wrapped into movable
  // own-roots, then lightbake merges each item's meshes while keeping the
  // wrapper transform free for cannon-es.
  setProgress(84, '正在为全屋家具与物品建立碰撞体 …');
  await nextFrame();
  physics = createPhysics({
    apt: world.apt, world, robot, scene,
    onLog: (msg) => console.log('[PHYS]', msg),
  });
  robot.addGraspables(physics.dynItems);
  window.__PHYS__ = physics;

  setProgress(86, '正在校准镜头与光照 …');
  await nextFrame();

  /* ----------------------------- cameras ----------------------------- */

  const V3 = (x, y, z) => new THREE.Vector3(x, y, z);
  const VIEWS = {
    // 4F cutaway — the whole 115 m² plan: living + dining, kitchen, study, two more
    // bedrooms, two baths, the L-shaped balcony and the private-lift entry hall.
    overview: {
      // near top-down "dollhouse" cutaway: the 2.82 m walls hide less than a metre of floor
      // behind them at this pitch, so every room of the 115 m² plan reads from one frame
      fov: 34, cutaway: true, orbit: true,
      pos: V3(2.9, 37.0, 11.6), target: V3(0.05, 9.15, 0.80),
      minDistance: 14, maxDistance: 55, minPolar: 0.22, maxPolar: 1.42, enablePan: true,
    },
    // The ONLY camera — D435 on the lift mast (URDF camera_link / camera_fixed): optical
    // centre follows lift, −45° downward, VFOV 58° at 640×480.  Default and only view.
    fpv: { fov: 58, cutaway: false, orbit: false },
    // reversing camera — same high wide mast rig facing backwards, for human-driven
    // reversing and for cross-checking what is behind/beside the robot
    rear: { fov: 70, cutaway: false, orbit: false },
    // 04 · 单臂相机 — v6.1: third-person work-station camera on the left SO-101 gripper.
    // Not in VIEW_ORDER (the top bar keeps its 3 buttons); use ?view=arm / setView('arm')
    // or the always-on PiP inset in the FPV feed (the same camera, rendered into the canvas).
    arm: { fov: 62, cutaway: false, orbit: false },
    // close-range overhead observation camera for autonomous inspection (not in VIEW_ORDER):
    // straight down over the robot, cutaway, north (-z) is up on screen. Observation only.
    top: { fov: 50, cutaway: true, orbit: false, pos: V3(0, 5.2, 0), target: V3(0, 0, 0) },
    // close-up observation camera riding with the gripper (observation only):
    // 0.55 m above and 0.85 m south of the tool centre looking north-down,
    // cutaway, north (-z) up, gripper at screen centre.
    zoomit: { fov: 58, cutaway: true, orbit: false, pos: V3(0, 1.55, 0), target: V3(0, 0, 0) },
    // near-nadir close-up observation camera riding with the gripper (observation only):
    // almost straight down over the tool centre so the metric grid is square on screen
    // (no foreshortening of the north-south axis), north (-z) up, gripper centred.
    zoomtop: { fov: 48, cutaway: true, orbit: false, pos: V3(0, 1.60, 0), target: V3(0, 0, 0) },
    // real left wrist camera from the URDF (left_wrist_camera_optical_frame):
    // rides rigidly with the gripper; optical +z is the view axis, optical +x is image up.
    wrist: { fov: 58, cutaway: true, orbit: false },
    bins: {
      fov: 44, cutaway: false, orbit: true,
      pos: V3(-5.20, 1.86, 11.85), target: V3(0.15, 1.55, 7.30),
      minDistance: 3.2, maxDistance: 12, minPolar: 0.72, maxPolar: 1.56, enablePan: false,
    },
  };
  const VIEW_ORDER = ['overview', 'fpv', 'bins'];
  // 第一视角 — the forward camera on the mast (URDF camera link, camera_fixed joint).
  // Robot-local metres (x=left, y=above deck, z=forward): optical centre 0.172 m forward of
  // the deck origin and 0.7075 m above the deck; it rides the lift carriage and is pitched
  // 45° down (URDF camera_fixed rpy 0, 0.7854, 0).  VFOV 58° / 640×480 is an ASSUMED profile
  // inferred from the aspect / framing of the archived LeNeo reference screenshots — it is
  // not a measured upstream value (see docs/leneo_parity.md §3 / README limitations).
  const FPV_RIG = { x: 0, z: 0.172, yBase: 0.7075, pitchDeg: -45, fov: 58, vfov: 58, lookDistance: 2.0, width: 640, height: 480 };
  const CAPTIONS = {
    overview: {
      kicker: 'SCENE 01 · CUTAWAY',
      title: 'A home above<br/>the avenue.',
      text: '虹缤之都 · 缤潮户型 · 东边套（按业主实景照片校核）— 115 m² on the fourth floor, 4室2厅2卫. Living and dining open to full-height glazing on the north façade, with the dining table and open kitchen on the right and the smoked-stone TV wall on the left; the study and two more bedrooms line the east side, while the master suite leads out to the L-shaped balcony on the west. A LENEO L–01 single-arm mobile manipulator — one 6-DOF LeNeo SO-101 on a 0.60 m lift mast — carries an orange from the PICK ZONE to the dining table, then takes the food-waste bag down the private lift to the sorting point.',
    },
    living: {
      kicker: 'SCENE 02 · EYE LEVEL',
      title: 'Daylight,<br/>calmed indoors.',
      text: 'Soft grey daylight falls across honed marble tiles, catching brass, oat leather and calacatta marble. The sofa backs onto the dining table and faces the smoked-stone TV wall; a full-width window bench runs under the glazing, and the linear brass pendant hangs over the oval dining table just inside the glass.',
    },
    bins: {
      kicker: 'SCENE 05 · STREET LEVEL',
      title: 'Sorted before<br/>the day is done.',
      text: 'Out of the private lift on the ground floor: four colour-coded bins line the pavement — food, recyclables, harmful waste and everything else. The LENEO drops the kitchen bag into the green food-waste bin and the lid closes by itself.',
    },
    sunset: {
      kicker: 'SCENE 06 · THE BALCONY',
      title: 'The city takes<br/>its time.',
      text: 'From the master bedroom, past the open sliding door and over the balcony balustrade, the bay catches the last of the light. Palms, rooftops and a slow skyline hold the horizon while the festival bulbs come on above.',
    },
  };

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.065;
  controls.rotateSpeed = 0.55;
  controls.zoomSpeed = 0.65;
  controls.panSpeed = 0.65;
  controls.screenSpacePanning = false;
  controls.enabled = false;

  /* ----------------------------- state ------------------------------- */

  let currentView = 'overview';
  let tween = null;
  let currentLook = new THREE.Vector3(0.6, 4.9, 2.6);
  const work = { pos: new THREE.Vector3(), look: new THREE.Vector3(), ready: false };
  const tmpPos = new THREE.Vector3();
  const tmpLook = new THREE.Vector3();
  const keys = new Set();
  // Excavator-style manual teleoperation: two analog virtual sticks + hold buttons.
  // joy.drive: x = turn (right positive), y = forward (up positive)
  // joy.arm:   x = shoulder pan (right positive), y = raise/lower (up positive)
  const teleop = {
    joy: { drive: { x: 0, y: 0 }, arm: { x: 0, y: 0 } },
    held: new Set(),
    openUntil: 0,
  };
  // v6 · steerable onboard camera gimbal (pan/tilt) on top of the fixed mast feed:
  // Z / X pan left / right (up to ±75°), T / G tilt up / down (−25°..+55° relative to
  // the camera_fixed −45° mount → world pitch −70°..+10°).  Rigid transform of the robot
  // state, exactly like the fixed FPV feed; camera input is decoupled from the base brake.
  const FPV_PAN_LIMIT = (75 * Math.PI) / 180;
  const FPV_TILT_MIN = (-25 * Math.PI) / 180;
  const FPV_TILT_MAX = (55 * Math.PI) / 180;
  const FPV_CAM_RATE = 1.6; // rad/s (≈ 92°/s)
  const fpvCam = { pan: 0, tilt: 0 };
  // Autonomous multi-direction observation override.  The harness sets this to
  // look front / left / right / rear with the same onboard camera; manual gimbal
  // keys still clamp to the physical ±75° travel.  It is observation only and
  // does not move the robot.
  let obsCam = null; // { pan, tilt } radians, or null
  let missionState = null;
  let missionAnnounced = false;
  let follow = false;      // V · keep the orbit camera locked on the robot
  let demo = null;         // autopilot (TASK 01 / TASK 02) — see startDemo()/stepDemo()

  // lift / street-level state shared by the HUD, simulate() and the public API
  const liftState = {
    phase: 'idle', t: 0, dir: null, level: 'apt', switched: false, cooldown: 0,
    open4: 0, open1: 0, needExit: false,
  };
  let lidFood = 0;
  let binDrop = null;
  let trashDone = false;

  // expose early for debugging / automated probes
  window.__SIM__ = {
    world, robot, arms, leftArm: arms.left, rightArm: null, singleArm: true, pickables, trashItem, orangeItem,
    renderer, scene, camera, composer, controls, bloomPass, keys, THREE, FLOOR,
    lift, liftState, outdoor, streetRoot: homeStreet, outdoorRoot: world.streetRoot,
    // EAST UNIT (v4): the static world root is an identity wrapper (mirrorRoot is kept as
    // the historical property name); robot + pickables live in the same east-unit space.
    homeApt, homeStreet, mirrorRoot: world.mirrorRoot,
    get arm() { return robot.arms[robot.state.side] || robot.arms.left; },
    get selectedArm() { return robot.state.side; },
  };
  if (physics) {
    window.__SIM__.physics = physics;
    window.__SIM__.items = (filter) => physics.catalog(filter);
    window.__SIM__.findItem = (q) => physics.findItem(q);
    window.__SIM__.searchItems = (q, opts) => physics.searchItems(q, opts);
    window.__SIM__.teleportItem = (q, x, y, z) => physics.teleportItem(q, x, y, z);
    window.__SIM__.handleItem = (q) => {
      const it = physics.findItem(q);
      return it ? { id: it.id, name: it.name, nameEn: it.nameEn, movable: it.movable, center: it.center, size: it.size } : null;
    };
  }

  /* ------------------------- camera helpers -------------------------- */

  function configureOrbit(cfg) {
    controls.minDistance = cfg.minDistance;
    controls.maxDistance = cfg.maxDistance;
    controls.minPolarAngle = cfg.minPolar;
    controls.maxPolarAngle = cfg.maxPolar;
    controls.enablePan = cfg.enablePan !== false;
  }

  function updateViewButtons() {
    $$('.view-btn').forEach((b) => b.classList.toggle('is-active', b.dataset.view === currentView));
  }

  function updateCaption() {
    // the editorial caption block was removed in the streamlined single-file build
  }

  // robot-local (x=left, y=above floor, z=forward) → world
  function localToWorldPoint(lx, ly, lz, out) {
    const st = robot.state;
    const c = Math.cos(st.yaw), s = Math.sin(st.yaw);
    return out.set(st.x + lx * c + lz * s, (st.level === 'street' ? STREET_Y : FLOOR) + ly, st.z - lx * s + lz * c);
  }

  // 4F · 虹缤之都 缤潮 115 m² (4室2厅2卫) — EAST UNIT (v4, real-home layout): the walkable /
  // camera volume is the union of the rooms (plus the two balconies) — X −7.30..7.20,
  // Z −3.50..4.20.  The south façade steps back to Z=3.40 west of the entry hall, so a
  // plain bounding box is not enough.  (Room boxes follow docs/layout_115.md §0–§6.)
  const CAM_ROOMS = [
    [-1.90, 4.20, -3.50, 1.40],   // living + dining
    [4.20, 6.40, -3.50, -1.00],   // kitchen
    [4.20, 7.20, -1.00, 1.40],    // study
    [4.20, 7.20, 1.40, 4.20],     // bedroom 2
    [2.40, 4.20, 1.40, 4.20],     // entry hall
    [-1.70, 0.50, 1.40, 3.40],    // master bath
    [0.50, 2.40, 1.40, 3.40],     // guest bath
    [-3.10, -1.90, 0.10, 1.40],   // corridor
    [-6.30, -1.70, 0.10, 3.40],   // master bedroom
    [-5.80, -1.90, -2.90, 0.10],  // bedroom 1
    [-7.30, -6.30, 0.10, 3.40],   // balcony A
    [-7.30, -5.80, -2.90, 0.10],  // balcony B
  ];
  function camInRooms(x, z, m) {
    for (const r of CAM_ROOMS) {
      if (x > r[0] + m && x < r[1] - m && z > r[2] + m && z < r[3] - m) return true;
    }
    return false;
  }
  // collider-only test (used for line-of-sight samples, which may pass through doorways)
  function camHit(x, z, m) {
    if (robot.state.level === 'street') {
      if (x > 2.52 - m && x < 4.48 + m && z < 6.10 + m) return true;
      for (const c of world.streetColliders) {
        if (x > c.x - c.hw - m && x < c.x + c.hw + m && z > c.z - c.hd - m && z < c.z + c.hd + m) return true;
      }
      return false;
    }
    for (const c of world.colliders) {
      if (x > c.x - c.hw - m && x < c.x + c.hw + m && z > c.z - c.hd - m && z < c.z + c.hd + m) return true;
    }
    return false;
  }
  // 2D clearance test for a camera position, with the camera's own margin
  function camClear(x, z, m = 0.10) {
    if (robot.state.level === 'street') {
      // ground floor: open sidewalk / road, stopping short of the facade and the lift tower
      if (x < -32 || x > 32 || z < 4.78 + m || z > 17.3) return false;
      return !camHit(x, z, m);
    }
    if (!camInRooms(x, z, m)) return false;
    return !camHit(x, z, m);
  }
  // line of sight in plan: every sample between the camera and the deck must be clear.
  // Walls / glazing are colliders, so a candidate behind a closed wall is rejected; open
  // doorways are simply not colliders and let the sight line through.
  function camVisible(ax, az, bx, bz, m = 0.085) {
    const n = Math.max(8, Math.ceil(Math.hypot(bx - ax, bz - az) / 0.085));
    for (let i = 1; i < n; i++) {
      const t = i / n;
      if (camHit(ax + (bx - ax) * t, az + (bz - az) * t, m)) return false;
    }
    return true;
  }

  // The dining table + chairs form a visually busy apron (the chairs are not solid
  // colliders), so a low work camera is not placed over that corner of the room.
  function inTableClutter(x, z) {
    return x > 1.95 && x < 3.45 && z > -2.25 && z < 0.45;
  }

  // Tight-room fallback for the chase rig: keep the same look-at, but swing the camera to
  // the closest clear azimuth around the deck (closest to "straight behind", then nearer).
  // This is what keeps the view *turning with the robot* in corridors and small rooms.
  function chaseAround(st, a0, outPos, floorY) {
    const angs = [0, 0.42, -0.42, 0.84, -0.84, 1.26, -1.26, 1.68, -1.68, 2.1, -2.1, 2.52, -2.52, 2.95, -2.95, 3.3];
    const ds = [3.25, 2.75, 2.3, 1.9, 1.5];
    for (const ph of angs) {
      for (const d of ds) {
        const a = a0 + ph;
        const px = st.x + Math.sin(a) * d, pz = st.z + Math.cos(a) * d;
        if (!camClear(px, pz, 0.10)) continue;
        if (!camVisible(px, pz, st.x, st.z, 0.075)) continue;
        outPos.set(px, floorY + 1.22 + 0.24 * d, pz);
        return true;
      }
    }
    return false;
  }

  // 03 · 第一视角.  Exact camera pose for the robot's forward depth camera: a rigid
  // transform of the robot state (no easing, no collision pull-back — this is the feed
  // the operator sees).  Also used by snapCamera() / setView('fpv') on the same frame.
  // 03 · 第一视角.  Exact camera pose for the robot's forward camera on the mast
  // (camera_fixed: robot-local optical centre = (0, 0.7075 + lift, 0.172) m, pitch −45°,
  // vertical FOV 58°).  Rigid transform of the robot state — no easing, no pull-back.
  function computeFpvTargets(outPos, outLook) {
    const st = robot.state;
    const rig = robot.fpvPose();
    localToWorldPoint(rig.x, rig.y, rig.z, outPos);
    // Single rigid body camera: no remote pan/tilt override, no observation-only aim.
    const p = (rig.pitchDeg * Math.PI) / 180;
    const cp = Math.cos(p), sp = Math.sin(p);
    const h = st.yaw;
    const fx = Math.sin(h), fz = Math.cos(h);
    outLook.set(
      outPos.x + fx * cp * rig.lookDistance,
      outPos.y + sp * rig.lookDistance,
      outPos.z + fz * cp * rig.lookDistance,
    );
  }

  // High rear-facing mast camera: same height/FOV/pitch as the forward driving camera,
  // yawed 180° relative to the robot.  Observation only; rigidly follows the base.
  function computeRearTargets(outPos, outLook) {
    const st = robot.state;
    localToWorldPoint(0, 1.42, -0.26, outPos);
    const p = (-20 * Math.PI) / 180;
    const cp = Math.cos(p), sp = Math.sin(p);
    const h = st.yaw + Math.PI;
    const fx = Math.sin(h), fz = Math.cos(h);
    outLook.set(
      outPos.x + fx * cp * 4.0,
      outPos.y + sp * 4.0,
      outPos.z + fz * cp * 4.0,
    );
  }

  function computeChaseTargets(outPos, outLook) {
    const st = robot.state;
    const fx = Math.sin(st.yaw), fz = Math.cos(st.yaw);
    const rx = -Math.cos(st.yaw), rz = Math.sin(st.yaw); // robot's right

    if (st.level === 'street') {
      // 1F · ground floor.  The deck keeps its heading down here, so the camera is a
      // yaw-following chase: 3.3 m behind the robot and a little over its left shoulder.
      // It orbits the deck as A/D turns it — the bug was that this branch used a fixed
      // south-west offset, so turning on the pavement never moved the camera.
      const EX = { x: 3.62, y: 1.98, z: 8.85 }, EL = { x: 3.47, y: 0.98, z: 5.15 };
      if (st.z <= 6.55) {
        // still inside the lift car / at its mouth: straight-on from the pavement looking
        // through the open doors at the lit car (there is no room behind the deck here)
        outPos.set(EX.x, EX.y, EX.z);
        outLook.set(EL.x, EL.y, EL.z);
        return;
      }
      const a0 = Math.atan2(-fx * 3.3 - rx * 0.38, -fz * 3.3 - rz * 0.38);
      const angs = [0, 0.36, -0.36, 0.72, -0.72, 1.08, -1.08, 1.44, -1.44, 1.8, -1.8, 2.2, -2.2, 2.6, -2.6, 3.0, -3.0];
      const ds = [3.3, 2.8, 2.35, 1.9, 1.55];
      let px = 0, py = 0, pz = 0, placed = false;
      for (const ph of angs) {
        for (const d of ds) {
          const a = a0 + ph;
          const qx = st.x + Math.sin(a) * d, qz = st.z + Math.cos(a) * d;
          if (!camClear(qx, qz, 0.12)) continue;
          if (!camVisible(qx, qz, st.x, st.z, 0.08)) continue;
          px = qx; pz = qz; py = 1.12 + 0.56 * d; placed = true; break;
        }
        if (placed) break;
      }
      if (!placed) { outPos.set(EX.x, EX.y, EX.z); outLook.set(EL.x, EL.y, EL.z); return; }
      const w = clamp((st.z - 6.55) / 1.45, 0, 1);
      const s = w * w * (3 - 2 * w);
      const lx = st.x + fx * 0.25, ly = 0.80, lz = st.z + fz * 0.25;
      outPos.set(EX.x + (px - EX.x) * s, EX.y + (py - EX.y) * s, EX.z + (pz - EX.z) * s);
      outLook.set(EL.x + (lx - EL.x) * s, EL.y + (ly - EL.y) * s, EL.z + (lz - EL.z) * s);
      return;
    }

    // 4F · apartment.  Follow 3.55 m behind the deck, a little over its left shoulder, at
    // shoulder height.  `best` is how far the straight-behind ray stays camera-clear.
    outLook.set(st.x + fx * 0.38, FLOOR + 0.86, st.z + fz * 0.38);
    const dx = st.x - fx * 3.55 - rx * 0.38;
    const dz = st.z - fz * 3.55 - rz * 0.38;
    const a0 = Math.atan2(dx - st.x, dz - st.z);
    let best = 0;
    for (let t = 0.03; t <= 1.0001; t += 0.028) {
      const px = st.x + (dx - st.x) * t, pz = st.z + (dz - st.z) * t;
      if (camClear(px, pz, 0.10)) best = t; else break;
    }
    // Backing out of the dead-end entry hall (facing north toward the living room): there
    // is no room behind the deck, so keep the camera in the room ahead of it — it looks
    // back at the deck while it drives out, then hands over to the normal chase.
    const inHall = st.x > 2.32 && st.x < 4.26 && st.z > 1.55;
    if (inHall && fz < -0.2) {
      if (chaseAround(st, a0, outPos, FLOOR)) return;
    }
    if (best * 3.55 >= 1.45) {
      outPos.set(
        st.x + (dx - st.x) * best,
        FLOOR + 1.92 - 0.42 * (1 - best),
        st.z + (dz - st.z) * best,
      );
      return;
    }
    if (chaseAround(st, a0, outPos, FLOOR)) return;
    // last resort (boxed in on every side): a high, close over-the-shoulder view
    const q = Math.max(best, 0.3);
    outPos.set(st.x + (dx - st.x) * q, FLOOR + 2.35, st.z + (dz - st.z) * q);
  }

  // Work-camera candidate pool for the "单臂工位" view: robot-local [left, height, forward, quality].
  // The arm view is a moving work-station camera.  A ring of vantage points around the deck is
  // scored: the left-side / left-front three-quarter views are preferred because the single
  // left-mounted SO-101 and its gripper read clearly from there; front and rear views are
  // fallbacks.  A candidate is only usable when it is inside the walkable camera volume, clear
  // of the 2-D colliders, not in the table clutter box, and has an unobstructed line of sight to
  // the robot.  The left (south / window) side of the robot scores a little higher than the
  // right (north / chair) side: from the right the tall dining chairs hide the mast at the
  // table.  A small continuity bonus keeps the camera on the same side while that side is
  // still valid (no fluttering), and only hops to a better side when the current one closes.
  const WORK_CAM_POOL = [
    [1.871, 1.75, 0.33, 1.00],    // left side (+80°), close
    [-1.871, 1.75, 0.33, 0.85],   // right side (-80°), close
    [2.167, 1.75, 0.382, 0.96],   // left side, further
    [-2.167, 1.75, 0.382, 0.82],  // right side, further
    [1.556, 1.75, 1.09, 0.94],    // left-front three-quarter
    [-1.556, 1.75, 1.09, 0.80],   // right-front three-quarter
    [1.802, 1.75, 1.262, 0.90],   // left-front, further
    [-1.802, 1.75, 1.262, 0.77],  // right-front, further
    [1.835, 1.75, -0.492, 0.92],  // left rear-side
    [-1.835, 1.75, -0.492, 0.78], // right rear-side
    [2.125, 1.75, -0.569, 0.88],  // left rear-side, further
    [-2.125, 1.75, -0.569, 0.75], // right rear-side, further
    [-0.95, 1.75, 1.645, 0.90],   // front, slightly right (default start pose)
    [-1.1, 1.75, 1.905, 0.86],    // front-right, further
    [0.95, 1.75, 1.645, 0.86],    // front, slightly left
    [1.1, 1.75, 1.905, 0.82],     // front-left, further
    [0.0, 1.75, 1.9, 0.82],       // straight front
    [0.0, 1.75, 2.2, 0.78],       // straight front, further
    [1.556, 1.75, -1.09, 0.72],   // over-the-shoulder, left
    [-1.556, 1.75, -1.09, 0.61],  // over-the-shoulder, right
    [1.802, 1.75, -1.262, 0.68],
    [-1.802, 1.75, -1.262, 0.58],
    [1.1, 1.8, -1.905, 0.50],
    [-1.1, 1.8, -1.905, 0.50],
    [0.0, 1.9, -2.2, 0.45],       // straight behind (last resort: the mast hides the arms)
    [0.0, 1.9, -2.5, 0.42],
    [0.0, 1.75, -1.9, 0.40],
    [1.871, 1.45, 0.33, 0.98],    // lower side angles
    [-1.871, 1.45, 0.33, 0.83],
    [-0.95, 1.45, 1.645, 0.85],
    [0.0, 1.45, 1.9, 0.78],
  ];
  let workCamPick = -1;
  function computeWorkTargets(outPos, outLook) {
    const st = robot.state;
    // single-arm work-station view: look at the carriage / the left SO-101 gripper.
    localToWorldPoint(0.0, 0.60 + 0.46 * st.lift, 0.38, outLook);
    let best = -1, bestScore = -Infinity;
    for (let i = 0; i < WORK_CAM_POOL.length; i++) {
      const c = WORK_CAM_POOL[i];
      localToWorldPoint(c[0], c[1], c[2], outPos);
      if (!(camClear(outPos.x, outPos.z, 0.08) && !inTableClutter(outPos.x, outPos.z)
        && camVisible(outPos.x, outPos.z, st.x, st.z, 0.075))) continue;
      const score = c[3] + (i === workCamPick ? 0.08 : 0);
      if (score > bestScore) { bestScore = score; best = i; }
    }
    if (best >= 0) {
      workCamPick = best;
      const c = WORK_CAM_POOL[best];
      localToWorldPoint(c[0], c[1], c[2], outPos);
      return;
    }
    workCamPick = -1;
    // legacy fixed spots and, failing those, the chase camera
    const tries = [
      [-1.35, 1.46, 1.55],
      [-1.85, 1.34, 0.55],
      [-1.00, 1.70, -1.60],
      [ 1.00, 1.70, -1.60],
      [ 1.35, 1.46, 1.55],
      [ 1.85, 1.34, 0.55],
      [ 0.00, 1.78, 2.15],
    ];
    let found = false;
    for (const t of tries) {
      localToWorldPoint(t[0], t[1], t[2], outPos);
      if (camClear(outPos.x, outPos.z, 0.08) && !inTableClutter(outPos.x, outPos.z)
        && camVisible(outPos.x, outPos.z, st.x, st.z, 0.075)) { found = true; break; }
    }
    if (!found) computeChaseTargets(outPos, outLook);
  }

  /* ---------------- v6.1 · arm work camera + FPV picture-in-picture ----------------
   * The FPV feed is the robot's forward depth camera; the SO-101 lives below and to the
   * left of it, so the gripper is out of frame most of the time and a human (or a policy)
   * cannot see what the arm is doing.  v6.1 adds a second, third-person camera that rides
   * with the arm — a close work-station view that keeps the gripper jaws, the wrist and
   * the payload in frame — and renders it as a picture-in-picture inset in the bottom-right
   * of the FPV canvas (a second scissored render pass, so it is part of the WebGL canvas and
   * shows up in every screenshot/frame, not just as DOM chrome).  The same camera is also
   * available as the full-screen `?view=arm` / `sim.setView('arm')` view.  `?pip=off` or
   * `sim.setPip('off')` hides the inset.  The inset rect is laid out against the live DOM
   * panels (telemetry / dock / top bar / bottom rail / FPV badges) so it never covers a
   * control or a readout, at any window size.  */
  const armPos = new THREE.Vector3();
  const armLook = new THREE.Vector3();
  const armTmpTip = new THREE.Vector3();
  const armTmpTool = new THREE.Vector3();
  const armCam = new THREE.PerspectiveCamera(62, 4 / 3, 0.03, 40);
  // Single-camera build: no picture-in-picture / third-person arm view.
  const ARM_PIP = { mode: 'off', rect: null, visible: false, lastLayout: 0, pick: -1 };
  // robot-local [left, height above floor, forward, quality] vantage points around the gripper:
  // the first ones stand on the left side (where the single SO-101 is mounted) and look back
  // at the arm; the rest wrap around the deck so there is always a clear spot in small rooms.
  const ARM_CAM_POOL = [
    [0.95, 1.15, 0.75, 1.00],
    [1.25, 1.05, 0.25, 0.94],
    [0.45, 1.05, 1.15, 0.90],
    [0.55, 1.45, 0.45, 0.88],
    [-0.75, 1.15, 1.05, 0.84],
    [0.00, 1.35, 1.45, 0.80],
    [-1.20, 1.05, 0.35, 0.76],
    [0.75, 1.05, -0.45, 0.70],
    [0.00, 1.45, -0.95, 0.60],
  ];
  function computeArmCamTargets(outPos, outLook) {
    // Stable operator work camera: a crane-like third-person view mounted above the robot's
    // own shoulder line, looking slightly down at the arm workspace in front of the base.
    // It never jumps between viewpoints and never sits in the dining-table clutter; the arm,
    // gripper and whatever is on the table/floor in front stay in one consistent frame.
    localToWorldPoint(0, 1.72, -0.25, outPos);
    localToWorldPoint(0, 0.80, 0.55, outLook);
  }
  // Largest free rectangle on screen for the inset: obstacle rects come from the live DOM
  // (top bar, views, env chip, dock, telemetry, FPV badges, bottom rail, visible toast),
  // expanded by a small gap.  The free space is decomposed exactly on the obstacle edges
  // and the best 4:3 box (right half preferred, 160–360 px wide) is picked.
  function computeArmPipRect() {
    const vw = window.innerWidth, vh = window.innerHeight;
    const safe = 10, gap = 8;
    const obs = [];
    const add = (el) => {
      if (!el) return;
      const cs = window.getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return;
      const r = el.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) return;
      obs.push({ l: r.left - gap, t: r.top - gap, r: r.right + gap, b: r.bottom + gap });
    };
    add($('.topbar')); add($('.env-mini')); add($('.views')); add($('.dock')); add($('.telemetry'));
    add($('.bottombar')); add($('#fpvHud .fpv-top')); add($('#fpvHud .fpv-foot'));
    const toastEl = $('#toast'); if (toastEl && toastEl.classList.contains('show')) add(toastEl);
    const xs = new Set([safe, vw - safe]), ys = new Set([safe, vh - safe]);
    for (const o of obs) {
      if (o.r <= safe || o.l >= vw - safe || o.b <= safe || o.t >= vh - safe) continue;
      xs.add(Math.max(safe, Math.min(vw - safe, o.l))); xs.add(Math.max(safe, Math.min(vw - safe, o.r)));
      ys.add(Math.max(safe, Math.min(vh - safe, o.t))); ys.add(Math.max(safe, Math.min(vh - safe, o.b)));
    }
    const X = [...xs].sort((a, b) => a - b), Y = [...ys].sort((a, b) => a - b);
    const hits = (x0, y0, x1, y1) => {
      for (const o of obs) {
        if (x0 < o.r - 0.01 && x1 > o.l + 0.01 && y0 < o.b - 0.01 && y1 > o.t + 0.01) return true;
      }
      return false;
    };
    let best = null, bestLeft = null;
    for (let i = 0; i < X.length - 1; i++) {
      for (let j = i + 1; j < X.length; j++) {
        const x0 = X[i], x1 = X[j], rw = x1 - x0;
        if (rw < 160) continue;
        for (let k = 0; k < Y.length - 1; k++) {
          for (let m = k + 1; m < Y.length; m++) {
            const y0 = Y[k], y1 = Y[m], rh = y1 - y0;
            if (rh < 120) continue;
            const w = Math.min(rw, (rh * 4) / 3, 360);
            if (w < 160) continue;
            const h = w * 0.75;
            if (hits(x0, y0, x1, y1)) continue;
            // the largest box that fits: right-aligned in the free rect, vertically centred
            const cand = [x1 - w, y0 + (rh - h) / 2, w, h];
            if (!best || w > best[2] + 0.5) best = cand;
            if (x0 >= vw * 0.5 && (!bestLeft || w > bestLeft[2] + 0.5)) bestLeft = cand;
          }
        }
      }
    }
    const pick = bestLeft || best;
    if (!pick) return null;
    return [Math.round(pick[0]), Math.round(pick[1]), Math.round(pick[2]), Math.round(pick[3])];
  }
  function layoutArmPip(force = false) {
    const el = $('#armPip');
    const show = currentView === 'fpv' && ARM_PIP.mode !== 'off';
    if (!el) return;
    if (!show) {
      if (ARM_PIP.visible || el.classList.contains('is-on')) {
        el.classList.remove('is-on'); el.setAttribute('aria-hidden', 'true');
      }
      ARM_PIP.visible = false; ARM_PIP.rect = null;
      return;
    }
    const now = performance.now();
    if (!force && ARM_PIP.rect && now - ARM_PIP.lastLayout < 500) {
      el.classList.add('is-on'); ARM_PIP.visible = true;
      return;
    }
    ARM_PIP.lastLayout = now;
    const rc = computeArmPipRect();
    ARM_PIP.rect = rc;
    if (!rc) { el.classList.remove('is-on'); el.setAttribute('aria-hidden', 'true'); ARM_PIP.visible = false; return; }
    el.style.left = rc[0] + 'px'; el.style.top = rc[1] + 'px';
    el.style.width = rc[2] + 'px'; el.style.height = rc[3] + 'px';
    el.classList.add('is-on'); el.setAttribute('aria-hidden', 'false');
    ARM_PIP.visible = true;
  }
  function renderArmPip() {
    if (currentView !== 'fpv' || ARM_PIP.mode === 'off') return;
    layoutArmPip(false);
    const rc = ARM_PIP.rect;
    if (!rc) return;
    const cv = renderer.domElement;
    const cw = cv.clientWidth || window.innerWidth, ch = cv.clientHeight || window.innerHeight;
    const w = rc[2], h = rc[3];
    if (w < 40 || h < 30) return;
    computeArmCamTargets(armPos, armLook);
    armCam.position.copy(armPos); armCam.lookAt(armLook);
    armCam.aspect = w / h; armCam.updateProjectionMatrix();
    const prevAuto = renderer.autoClear;
    const prevColor = renderer.getClearColor(new THREE.Color());
    const prevAlpha = renderer.getClearAlpha();
    const gx = rc[0], gy = ch - rc[1] - h;
    try {
      renderer.autoClear = false;
      renderer.setScissorTest(true);
      renderer.setViewport(gx, gy, w, h);
      renderer.setScissor(gx, gy, w, h);
      renderer.setClearColor(0x0b0b0a, 1);
      renderer.clear(true, true, true);
      renderer.render(scene, armCam);
    } finally {
      renderer.setScissorTest(false);
      renderer.setViewport(0, 0, cw, ch);
      renderer.setScissor(0, 0, cw, ch);
      renderer.setClearColor(prevColor, prevAlpha);
      renderer.autoClear = prevAuto;
    }
  }

  function snapCamera() {
    if (currentView === 'fpv') {
      computeFpvTargets(tmpPos, tmpLook);
      camera.position.copy(tmpPos); currentLook.copy(tmpLook); camera.lookAt(tmpLook);
      return;
    }
    if (currentView === 'rear') {
      computeRearTargets(tmpPos, tmpLook);
      camera.position.copy(tmpPos); currentLook.copy(tmpLook); camera.lookAt(tmpLook);
      return;
    }
    if (currentView !== 'arm') return;
    computeArmCamTargets(tmpPos, tmpLook);
    work.pos.copy(tmpPos); work.look.copy(tmpLook); work.ready = true;
    camera.position.copy(tmpPos); currentLook.copy(tmpLook); camera.lookAt(tmpLook);
  }

  function beginView(name) {
    const cfg = VIEWS[name];
    if (!cfg) return;
    currentView = name;
    camera.up.set(0, 1, 0);
    updateViewButtons();
    updateCaption();
    world.setCutaway(!!cfg.cutaway);
    // SCENE 06 swaps the day sky dome for the art-directed dusk backdrop.
    if (world.sky) world.sky.visible = name !== 'sunset';
    if (world.outdoor?.dusk) world.outdoor.dusk.visible = name === 'sunset';
    camera.fov = cfg.fov;
    camera.near = name === 'wrist' ? 0.02 : 0.05;
    camera.updateProjectionMatrix();
    if (cfg.orbit) configureOrbit(cfg);
    // 03 · 第一视角 viewfinder chrome — only on the onboard camera feed
    const fpvOn = name === 'fpv';
    const fpvHud = $('#fpvHud');
    if (fpvHud) {
      fpvHud.classList.toggle('is-on', fpvOn);
      fpvHud.setAttribute('aria-hidden', fpvOn ? 'false' : 'true');
    }
    document.body.classList.toggle('is-fpv', fpvOn);
    layoutArmPip(true);
  }

  function setView(name, opts = {}) {
    // Single-camera build: every view request resolves to the one on-body camera.  The
    // rear / arm / overview / chase views are no longer reachable from the UI or the API.
    name = 'fpv';
    if (!VIEWS[name]) return;
    if (!opts.keepFollow && follow) setFollow(false, { silent: true });
    const cfg = VIEWS[name];
    const same = currentView === name;
    if (same && !opts.force && !opts.instant) return;
    beginView(name);

    if (name === 'fpv') {
      // rigid onboard camera: always snap straight to the exact robot pose (never a tween)
      tween = null;
      controls.enabled = false;
      computeFpvTargets(tmpPos, tmpLook);
      camera.position.copy(tmpPos); currentLook.copy(tmpLook); camera.lookAt(tmpLook);
      layoutArmPip(true);
      return;
    }
    if (name === 'rear') {
      // rigid high rear-facing reversing camera (same mast rig as the driving camera)
      tween = null;
      controls.enabled = false;
      computeRearTargets(tmpPos, tmpLook);
      camera.position.copy(tmpPos); currentLook.copy(tmpLook); camera.lookAt(tmpLook);
      return;
    }
    if (name === 'arm') {
      // v6.1 · full-screen arm work camera (same rig as the FPV inset)
      tween = null;
      controls.enabled = false;
      layoutArmPip(true);
      computeArmCamTargets(tmpPos, tmpLook);
      camera.position.copy(tmpPos); currentLook.copy(tmpLook); camera.lookAt(tmpLook);
      return;
    }
    if (name === 'top') {
      tween = null;
      controls.enabled = false;
      camera.up.set(0, 0, -1);
      controls.target.copy(cfg.target);
      updateCamera(0);
      return;
    }
    if (name === 'zoomit') {
      tween = null;
      controls.enabled = false;
      camera.up.set(0, 0, -1);
      updateCamera(0);
      return;
    }
    if (name === 'zoomtop') {
      tween = null;
      controls.enabled = false;
      camera.up.set(0, 0, -1);
      updateCamera(0);
      return;
    }
    if (name === 'wrist') {
      tween = null;
      controls.enabled = false;
      updateCamera(0);
      return;
    }

    if (opts.instant) {
      tween = null;
      camera.position.copy(cfg.pos);
      currentLook.copy(cfg.target);
      camera.lookAt(currentLook);
      if (cfg.orbit) {
        configureOrbit(cfg);
        controls.target.copy(cfg.target);
        controls.enabled = true;
        controls.update();
      } else { controls.target.copy(cfg.target); controls.enabled = false; }
      return;
    }

    tween = {
      t: 0, dur: opts.dur ?? 1.0,
      fromPos: camera.position.clone(), fromLook: currentLook.clone(),
      toPos: cfg.pos.clone(), toLook: cfg.target.clone(),
      orbitAfter: !!cfg.orbit, cfg,
    };
    controls.enabled = false;
  }

  function toggleView(dir = 1) {
    const i = VIEW_ORDER.indexOf(currentView);
    setView(VIEW_ORDER[(i + dir + VIEW_ORDER.length) % VIEW_ORDER.length]);
  }

  /* ------------------ arm / follow / transparent helpers -------------- */

  function refreshArmTabs() {
    const side = 'left';
    $$('.arm-tab').forEach((b) => {
      const on = b.dataset.side === side;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    if (hud.armNote) {
      hud.armNote.innerHTML = '<span class="dot"></span><span>当前操控 <em>SO-101 单臂（左装）</em> <i>·</i> <kbd>1</kbd>–<kbd>6</kbd> 选关节，<kbd>J</kbd>/<kbd>K</kbd> 转动 <i>·</i> <kbd>H</kbd> 单臂回 HOME</span>';
    }
  }
  function refreshJointRows() {
    for (let i = 0; i < 6; i++) {
      const row = hud.jrows[i];
      if (row && row.row) row.row.classList.toggle('is-sel', i === robot.state.selected);
    }
    if (hud.selJoint) hud.selJoint.textContent = `J${robot.state.selected + 1} · ${JOINT_LABELS[robot.state.selected]}`;
  }
  function setSide(side, opts = {}) {
    // v3 single-arm: the only SO-101 is on the left.  'right' is a no-op (no switch, no toast);
    // a click on the lone arm tab ({ toast: true }) confirms the single-arm configuration.
    if (side !== 'left') return false;
    const changed = robot.state.side !== 'left';
    robot.setSide('left');
    refreshArmTabs(); refreshJointRows();
    if (opts.toast === true) showToast('当前操控 · <em>SO-101 单臂（左装）</em>', 1200);
    updateHUD(0, true);
    return changed;
  }
  function selectJoint(i) {
    robot.selectJoint(i);
    refreshJointRows();
    return robot.state.selected;
  }
  function setFollow(v, opts = {}) {
    const on = !!v;
    if (on && !['overview', 'bins'].includes(currentView)) {
      setView('overview', { instant: true, force: true, keepFollow: true });
    }
    follow = on;
    if (!opts.silent) showToast(on ? '跟随相机 <em>ON</em> · 鼠标拖拽可取消' : '跟随相机 <em>OFF</em>', on ? 1500 : 1100);
    updateHUD(0, true);
    return follow;
  }
  function toggleFollow() { return setFollow(!follow); }
  function toggleTransparent() {
    const on = !robot.state.inspect;
    robot.setInspect(on);
    showToast(on ? 'PP 保护罩 <em>透明</em>' : 'PP 保护罩 <em>恢复</em>', 1300);
    updateHUD(0, true);
    return on;
  }
  // legacy shims for old probes: the single arm is always live.  'right' / 'rightArm' are
  // accepted as names but ignored — they never switch the arm, so they return false.
  function setMode(name, opts = {}) { return setSide('left', opts); }
  function setDevice(name, opts = {}) { return setSide('left', opts); }
  function cycleMode() { setSide('left'); return 'left'; }

  /* ---------------------------- mission ------------------------------ */

  function computeMission() {
    if (!orangeItem) return 'todo';
    if (orangeItem.heldBy) return 'carry';
    const p = orangeItem.group.position;
    const sup = supportYAt(p.x, p.z);
    if (sup.surface === 'bar' && !orangeItem.fall && Math.abs(p.y - orangeItem.restY) < 0.02) return 'done';
    return 'todo';
  }

  function refreshMission() {
    const ms = computeMission();
    if (ms === missionState) return;
    missionState = ms;
    const el = hud.missionState, wrap = hud.mission;
    if (!el) return;
    el.textContent = ms === 'done' ? '完成 ✓ · DONE' : ms === 'carry' ? '搬运中 · IN TRANSIT' : '待取 · TO PICK';
    el.classList.toggle('is-carry', ms === 'carry');
    el.classList.toggle('is-done', ms === 'done');
    if (wrap) wrap.classList.toggle('is-done', ms === 'done');
    if (ms === 'done') missionAnnounced = true;
  }

  /* ------------------------- task 02 · food waste --------------------- */

  function isOverFoodBin(x, z) {
    return Math.abs(x - FOOD_BIN.x) < 0.55 && z > 7.32 && z < 8.32;
  }

  function startBinDrop(item) {
    item.fall = null;
    item.blob.visible = false;
    const p = item.group.position;
    binDrop = { item, t: 0, dur: 0.66, x0: p.x, y0: p.y, z0: p.z, x1: FOOD_BIN.x, y1: 0.99, z1: FOOD_BIN.z };
    item.binDrop = true;
    showToast('松手 · <em>厨余垃圾袋</em> 正落入绿色厨余桶 …', 1100);
  }

  function updateBinDrop(dt) {
    if (!binDrop) return;
    const d = binDrop;
    d.t += dt;
    const u = Math.min(1, d.t / d.dur);
    const e = u * u * (3 - 2 * u);
    const p = d.item.group.position;
    p.x = d.x0 + (d.x1 - d.x0) * e;
    p.z = d.z0 + (d.z1 - d.z0) * e;
    p.y = d.y0 + (d.y1 - d.y0) * (u * u * (3 - 2 * u));
    d.item.group.rotation.x = -0.42 * u;
    d.item.group.rotation.z = 0.16 * u;
    if (u >= 1) {
      d.item.group.visible = false;
      d.item.binned = true;
      d.item.disposed = true;
      d.item.binDrop = false;
      d.item.heldBy = null;
      d.item.fall = null;
      trashDone = true;
      binDrop = null;
      showToast('厨余垃圾已投入 <em>绿色厨余桶</em> · <em>任务完成 ✓</em>', 3200);
    }
  }

  function computeTrash() {
    if (!trashItem || trashItem.binned) return trashItem ? 'done' : 'todo';
    // still "in transit" while the bag is falling into the bin (0.66 s drop animation)
    if (trashItem.heldBy || trashItem.binDrop || binDrop) return 'carry';
    return 'todo';
  }
  let trashState = null;   // filled on the first refreshTrash() so the HUD text matches the state
  function refreshTrash() {
    const ts = computeTrash();
    if (ts === trashState) return;
    trashState = ts;
    const el = hud.trashState, wrap = hud.trash;
    if (!el) return;
    el.textContent = ts === 'done' ? '完成 ✓ · DONE' : ts === 'carry' ? '搬运中 · IN TRANSIT' : '待取 · TO PICK';
    el.classList.toggle('is-carry', ts === 'carry');
    el.classList.toggle('is-done', ts === 'done');
    if (wrap) wrap.classList.toggle('is-done', ts === 'done');
  }

  /* ------------------------------ HUD -------------------------------- */

  const R2D = 180 / Math.PI;
  const JOINT_LABELS = ['肩部回转', '肩部俯仰', '肘部弯曲', '腕部俯仰', '腕部旋转', '夹爪 GRIPPER'];
  const HOLD_LABELS = { Orange: '橙子 ORANGE', 'Food waste bag': '厨余垃圾袋', Parcel: '牛皮纸包裹', Canister: '黄铜罐', Sensor: '传感器模块', 'Spare cell': '备用电池' };
  const hud = {
    carSpeed: $('#car-speed'), gear: $('#car-gear'), heading: $('#car-heading'), compass: $('#car-compass'),
    motion: $('#car-motion'), odo: $('#car-odo'), speedbar: $('#car-speedbar'), clear: $('#car-clear'),
    liftMm: $('#lift-mm'), liftPct: $('#lift-pct'), liftBar: $('#lift-bar'),
    armSideLabel: $('#arm-side-label'), armState: $('#arm-state'), gripPct: $('#grip-pct'),
    selJoint: $('#sel-joint'), armTip: $('#arm-tip'), armGrip: $('#arm-grip'), armHolding: $('#arm-holding'), armLift: $('#arm-lift'),
    jrows: [1, 2, 3, 4, 5, 6].map((i) => ({ row: $(`#j${i}-row`), fill: $(`#j${i}-fill`), val: $(`#j${i}-val`) })),
    clock: $('#bb-clock'), mission: $('#mission'), missionState: $('#mission-state'),
    trash: $('#mission-trash'), trashState: $('#mission-trash-state'),
    floor: $('#env-floor'), bbFloor: $('#bb-floor'), fps: $('#bb-fps'),
    fpvHeading: $('#fpv-heading'), fpvSpeed: $('#fpv-speed'),
    pipInfo: $('#armPipInfo'),
    armNote: $('#armNote'), demo1: $('#demo-task1'), demo2: $('#demo-task2'),
    tpLift: $('#tp-lift'), tpCamH: $('#tp-camh'), tpSpeed: $('#tp-speed'),
    tpGrip: $('#tp-grip'), tpHold: $('#tp-hold'), tpResult: $('#tp-result'),
  };
  // smoothed render frame rate (shown in the bottom rail, exposed as __SIM__.state().fps)
  const fpsMeter = { ema: 0, samples: 0, acc: 0, n: 0, last: 0 };
  function noteFrame(now) {
    const dt = now - fpsMeter.last;
    fpsMeter.last = now;
    if (dt > 0 && dt < 500) {
      const inst = 1000 / dt;
      fpsMeter.ema = fpsMeter.ema ? fpsMeter.ema + (inst - fpsMeter.ema) * 0.08 : inst;
      fpsMeter.acc += dt; fpsMeter.n += 1;
      if (fpsMeter.acc >= 1000) {
        fpsMeter.samples = Math.round((fpsMeter.n * 1000) / fpsMeter.acc);
        fpsMeter.acc = 0; fpsMeter.n = 0;
      }
    }
  }
  const pctOf = (v, min, max) => Math.max(0, Math.min(100, ((v - min) / (max - min)) * 100));
  const fmtMm = (v) => `${v >= 0 ? '+' : ''}${Math.round(v * 1000)} mm`;
  const fmtDeg1 = (v) => { const r = Math.round(v); return `${r < 0 ? '\u2212' : ''}${Math.abs(r)}°`; };
  const fmt2 = (v) => `${v < 0 ? '-' : ''}${Math.abs(v).toFixed(2)}`;
  const headingOf = (yaw) => { let d = (yaw * R2D) % 360; if (d < 0) d += 360; return d; };
  const compassOf = (h) => ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][Math.round(h / 45) % 8];
  let hudAcc = 0;
  const bootTime = performance.now();

  function updateHUD(dt = 0, force = false) {
    hudAcc += dt;
    if (!force && hudAcc < 0.085) return;
    hudAcc = 0;
    refreshMission();
    refreshTrash();
    const rt = robot.telemetry();
    const h = headingOf(rt.yaw);
    if (hud.floor) hud.floor.textContent = rt.level === 'street' ? '1F' : '4F';
    if (hud.bbFloor) hud.bbFloor.textContent = rt.level === 'street' ? 'STREET LEVEL · SORTING POINT' : 'FOURTH FLOOR · 115 M² · 4室2厅2卫';
    if (hud.fps) hud.fps.textContent = fpsMeter.ema ? `${Math.round(fpsMeter.ema)} FPS` : '— FPS';

    /* ---- base ---- */
    const spd = Math.abs(rt.speed);
    if (hud.carSpeed) hud.carSpeed.textContent = spd.toFixed(2);
    const gear = rt.speed > 0.004 ? 'D' : rt.speed < -0.004 ? 'R' : 'N';
    if (hud.gear) { hud.gear.textContent = gear; hud.gear.classList.toggle('is-reverse', gear === 'R'); }
    if (hud.heading) hud.heading.textContent = String(Math.round(h) % 360).padStart(3, '0');
    if (hud.compass) hud.compass.textContent = compassOf(h);
    const contact = rt.movingBlocked || rt.impact > 0.18;
    const motion = contact ? 'CONTACT' : rt.brake ? 'BRAKE' : gear === 'D' ? 'FORWARD' : gear === 'R' ? 'REVERSE' : 'STOP';
    if (hud.motion) hud.motion.textContent = motion;
    if (hud.odo) hud.odo.textContent = rt.odometer.toFixed(2);
    if (hud.speedbar) hud.speedbar.style.width = Math.min(100, (spd / LINEAR) * 100).toFixed(1) + '%';
    if (hud.clear) { hud.clear.textContent = contact ? 'CONTACT' : 'CLEAR'; hud.clear.style.color = contact ? '#ffc28a' : ''; }

    /* ---- lift mast ---- */
    if (hud.liftMm) hud.liftMm.textContent = fmtMm(rt.lift);
    if (hud.liftPct) hud.liftPct.textContent = String(Math.round(rt.liftPct));
    if (hud.liftBar) hud.liftBar.style.width = rt.liftPct.toFixed(1) + '%';
    if (hud.armLift) hud.armLift.textContent = fmtMm(rt.lift);

    /* ---- the single left-mounted SO-101 (the one the joint keys drive) ---- */
    const at = rt.arms.left;
    if (hud.armSideLabel) hud.armSideLabel.textContent = 'SO-101 · 单臂';
    const holding = at.holding || null;
    let armState = 'OPEN · READY';
    if (holding) armState = 'HOLDING · LOCKED';
    else if (at.gripper < 0.92) armState = 'CLOSED · EMPTY';
    else if (at.gripper < 1.45) armState = 'CLOSING · GRIP';
    if (hud.armState) hud.armState.textContent = armState;
    if (hud.gripPct) hud.gripPct.textContent = String(Math.round(at.gripPct));
    if (hud.armGrip) {
      const closed = at.gripper < 0.92;
      hud.armGrip.textContent = closed ? 'CLOSED' : 'OPEN';
      hud.armGrip.classList.toggle('closed', closed); hud.armGrip.classList.toggle('open', !closed);
    }
    if (hud.armHolding) {
      const raw = holding ? holding.split(' / ')[0].trim() : '';
      hud.armHolding.textContent = holding ? (HOLD_LABELS[raw] || cnName(holding)) : '—';
      hud.armHolding.classList.toggle('is-holding', !!holding);
    }
    if (hud.armTip) hud.armTip.textContent = `前 ${fmt2(at.tipLocal.z)} · 左 ${fmt2(at.tipLocal.x)} · 高 ${fmt2(at.tipLocal.y)} M`;
    for (let i = 0; i < 6; i++) {
      const jn = ARM_JOINTS[i];
      const jr = hud.jrows[i]; if (!jr) continue;
      const deg = at.joints[jn] * R2D;
      const lim = ARM_LIMITS_DEG[jn];
      if (jr.val) jr.val.textContent = fmtDeg1(deg);
      if (jr.fill) jr.fill.style.width = pctOf(deg, lim[0], lim[1]).toFixed(1) + '%';
      if (jr.row) jr.row.classList.toggle('is-sel', i === rt.selected);
    }
    if (hud.selJoint) hud.selJoint.textContent = `J${rt.selected + 1} · ${JOINT_LABELS[rt.selected]}`;

    /* ---- first-person viewfinder ---- */
    if (hud.fpvHeading) hud.fpvHeading.textContent = `${String(Math.round(h) % 360).padStart(3, '0')}°`;
    if (hud.fpvSpeed) hud.fpvSpeed.textContent = `${(spd * 3.6).toFixed(1)} km/h`;
    // v6.1 · arm inset readout — joint angles + gripper + payload, so the operator can see
    // what the 1–6 / J / K keys are doing without leaving the FPV feed.
    if (hud.pipInfo) {
      const d = at.degrees || {};
      const dg = (k) => Math.round(d[k] !== undefined ? d[k] : at.joints[k] * R2D);
      const grip = at.gripper < 0.92 ? '合' : at.gripper < 1.45 ? '半合' : '开';
      hud.pipInfo.textContent = `J1 ${dg('shoulder_pan')} J2 ${dg('shoulder_lift')} J3 ${dg('elbow_flex')} J4 ${dg('wrist_flex')} · 夹爪${grip}${Math.round(at.gripPct)}%${holding ? '·持物' : ''}`;
    }

    /* ---- manual teleop HUD (single camera build) ---- */
    if (hud.tpLift) hud.tpLift.textContent = `${rt.liftMm >= 0 ? '+' : ''}${rt.liftMm} mm`;
    if (hud.tpCamH) hud.tpCamH.textContent = `${(0.7075 + rt.lift).toFixed(2)} m`;
    if (hud.tpSpeed) hud.tpSpeed.textContent = `${rt.speed.toFixed(2)} m/s`;
    const tpGripTxt = holding ? '夹持中' : at.gripper < 0.92 ? '闭合' : at.gripper < 1.45 ? '正在夹…' : '张开';
    if (hud.tpGrip) hud.tpGrip.textContent = tpGripTxt;
    if (hud.tpHold) hud.tpHold.textContent = holding ? (HOLD_LABELS[holding.split(' / ')[0].trim()] || holding) : '—';
    if (hud.tpResult) {
      if (halted) hud.tpResult.textContent = '已急停 · 再动任一摇杆或按钮恢复';
      else if (rt.gripResult) hud.tpResult.textContent = `夹持反馈：${rt.gripResult}${rt.gripForceN ? ` · 档位 ${rt.gripForceN}N` : ''}`;
      else hud.tpResult.textContent = `夹持反馈：— · 当前档位 ${rt.gripForceN}N`;
    }
    document.querySelectorAll('[data-grip]').forEach((b) => {
      b.classList.toggle('is-sel', Number(b.dataset.grip) === rt.gripForceN);
    });
    const estopBtn = document.querySelector('.tp-estop');
    if (estopBtn) estopBtn.classList.toggle('is-on', halted);
    document.body.classList.toggle('is-halted', halted);

    /* ---- auto-demo buttons ---- */
    const on1 = !!(demo && demo.active && demo.task === 1);
    if (hud.demo1) {
      hud.demo1.classList.toggle('is-running', on1); hud.demo1.classList.toggle('is-on', on1);
      hud.demo1.textContent = on1 ? '■ 停止演示' : '▶ 自动演示';
      hud.demo1.setAttribute('aria-pressed', on1 ? 'true' : 'false');
    }
    if (hud.demo2) {
      // TASK 02 has no autopilot.  Its button is a hint entry only: clicking it toasts the manual
      // steps (startDemo(2) returns false and never changes state), so it is never "running".
      hud.demo2.classList.remove('is-running', 'is-on');
      hud.demo2.textContent = '手动任务';
      hud.demo2.setAttribute('aria-pressed', 'false');
    }

    const total = 18 * 3600 + 42 * 60 + 7 + Math.floor((performance.now() - bootTime) / 1000);
    const hh = String(Math.floor(total / 3600) % 24).padStart(2, '0');
    const mm = String(Math.floor((total % 3600) / 60)).padStart(2, '0');
    const ss = String(total % 60).padStart(2, '0');
    if (hud.clock) hud.clock.textContent = `${hh}:${mm}:${ss}`;
  }

  /* ------------------------------ controls ---------------------------- */

  // LeNeo key map (HANDOFF §1.1) — every binding is on e.code, no text inputs exist:
  //   W/S · ↑/↓  linear ±0.15 m/s        A/D · ←/→  angular ±0.55 rad/s (A = left = +yaw)
  //   Space      brake                    Q/R +  E/F −  lift ±0.05 m/s (R/F also nudge ±0.01 m)
  //   Tab        single-arm build → explanatory toast, no switch
  //   1–6 select joint    J/K  joint ±0.6 rad/s
  //   H          the SO-101 → HOME, lift → 0, base stop      V follow view
  //   C          PP cover transparent     Esc  stop everything, back to overview
  const SPEED_KEYS = new Set(['KeyW', 'KeyS', 'ArrowUp', 'ArrowDown']);
  const TURN_KEYS = new Set(['KeyA', 'KeyD', 'ArrowLeft', 'ArrowRight']);
  const LIFT_KEYS = new Set(['KeyQ', 'KeyE', 'KeyR', 'KeyF']);
  const ARM_KEYS = new Set(['KeyJ', 'KeyK']);
  const HOLD_KEYS = new Set([...SPEED_KEYS, ...TURN_KEYS, 'Space', ...LIFT_KEYS, ...ARM_KEYS]);
  // fixed force clamp keys: 7→1N, 8→2N, 9→5N, 0→10N
  const FORCE_KEYS = { Digit7: 1, Digit8: 2, Digit9: 5, Digit0: 10 };
  // No camera keys and no transparent/follow keys: one fixed on-body camera only.
  const ALL_KEYS = new Set([...HOLD_KEYS, 'KeyH', 'Escape', 'Digit1', 'Digit2', 'Digit3', 'Digit4', 'Digit5', 'Digit6', 'Digit7', 'Digit8', 'Digit9', 'Digit0']);
  let halted = false;
  // Rendering can be paused by an external observer while still stepping physics at full
  // rate (rAF). This keeps real-time key-hold timing on busy machines; the harness flips it
  // back on right before it captures the multi-camera frames.
  let renderEnabled = true;
  // v3 single-arm: Tab used to switch arms; with one arm it only explains why nothing switches.
  const SINGLE_ARM_TOAST = '单臂配置 · 只有 <em>1</em> 只 SO-101 机械臂（左装），无需切换';
  function remindSingleArm() { showToast(SINGLE_ARM_TOAST, 1700); }

  function blurButton() {
    const ae = document.activeElement;
    if (ae && ae.tagName === 'BUTTON') ae.blur();
  }
  function homeAll() {
    halted = false;
    teleopReset();
    // Manual-teleop "收臂回位": fold the arm and stop the base, but KEEP the mast where the
    // operator left it.  Lowering the mast while the home gripper sits at the table edge
    // collides with the dining table at ≈ +169 mm (the physics guard rightly stops it), so
    // silently commanding liftTarget = 0 here made the button look broken and contradicted
    // its toast.  Mast height stays under the operator's explicit 升/降 buttons.
    const keepLift = robot.state.lift;
    robot.homePose();
    robot.state.liftTarget = keepLift;
    showToast(`单臂回 <em>HOME</em> · 升降保持 <em>+${Math.round(robot.state.lift * 1000)} mm</em> · 底盘停止`, 1700);
    updateHUD(0, true);
  }
  function emergencyStop() {
    keys.clear();
    halted = true;
    teleopReset();
    const a = robot.arms.left;
    for (const jn of ARM_JOINTS) a.targets[jn] = a.joints[jn];
    robot.state.liftTarget = robot.state.lift;
    robot.state.speed = 0; robot.state.yawRate = 0; robot.state.brake = true;
    if (demo && demo.active) stopDemo('estop');
    setView('fpv', { instant: true, force: true });
    showToast('已急停 · 全部运动停止 · 再操作任一摇杆或按钮恢复', 2000);
    updateHUD(0, true);
  }

  window.addEventListener('keydown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const code = e.code;
    if (!ALL_KEYS.has(code)) return;
    e.preventDefault();
    if (code === 'Escape') { emergencyStop(); return; }
    if (e.repeat) return;
    // single-arm build: Tab never switches (and must not interrupt a running demo) — explain instead.
    if (code === 'Tab') { remindSingleArm(); return; }

    // any real operator key takes the robot back from an auto demo
    halted = false;
    if (demo && demo.active) stopDemo('manual');

    if (/^Digit[1-6]$/.test(code)) { selectJoint(Number(code.slice(5)) - 1); return; }
    if (FORCE_KEYS[code] !== undefined) {
      robot.clampGrip(FORCE_KEYS[code]);
      showToast(`夹爪闭合 · <em>${FORCE_KEYS[code]} N</em>`, 1300);
      updateHUD(0, true);
      return;
    }
    if (code === 'KeyH') { homeAll(); return; }
    if (code === 'KeyR') { robot.nudgeLift(+LIFT_STEP); keys.add(code); updateHUD(0, true); return; }
    if (code === 'KeyF') { robot.nudgeLift(-LIFT_STEP); keys.add(code); updateHUD(0, true); return; }
    keys.add(code);
  });
  window.addEventListener('keyup', (e) => { keys.delete(e.code); });
  window.addEventListener('blur', () => { keys.clear(); });
  document.addEventListener('visibilitychange', () => { if (document.hidden) keys.clear(); });

  // UI click wiring
  $$('.view-btn').forEach((b) => b.addEventListener('click', () => {
    blurButton();
    setView(b.dataset.view);
  }));
  $$('.arm-tab').forEach((b) => b.addEventListener('click', () => {
    blurButton();
    if (demo && demo.active) stopDemo('manual');
    halted = false;
    setSide(b.dataset.side, { toast: true });
  }));
  if (hud.demo1) hud.demo1.addEventListener('click', () => {
    blurButton();
    if (demo && demo.active && demo.task === 1) stopDemo('button'); else startDemo(1);
  });
  if (hud.demo2) hud.demo2.addEventListener('click', () => {
    blurButton();
    if (demo && demo.active && demo.task === 2) stopDemo('button'); else startDemo(2);
  });
  renderer.domElement.addEventListener('pointerdown', () => {
    blurButton();
    renderer.domElement.focus({ preventScroll: true });
  });
  controls.addEventListener('start', () => { if (follow) setFollow(false, { silent: true }); });

  /* ------------------- excavator-style manual teleop ------------------- */

  const JOY_DEADZONE = 0.12;
  const holdPtrs = new Map(); // pointerId -> { token, btn } for multi-touch hold buttons

  function teleopTakeControl() {
    if (demo && demo.active) stopDemo('manual');
    halted = false;
  }
  // Called by emergencyStop()/homeAll() and on window blur: drops every virtual stick and
  // hold button back to neutral so nothing keeps moving without a deliberate new press.
  function teleopReset() {
    teleop.joy.drive = { x: 0, y: 0 };
    teleop.joy.arm = { x: 0, y: 0 };
    teleop.held.clear();
    teleop.openUntil = 0;
    holdPtrs.clear();
    document.querySelectorAll('.tjoy').forEach((el) => {
      el.classList.remove('is-active');
      const knob = el.querySelector('.tjoy-knob');
      if (knob) knob.style.transform = '';
    });
    document.querySelectorAll('.tp-ui .is-held').forEach((b) => b.classList.remove('is-held'));
  }
  function syncHeldUI() {
    const active = new Set([...holdPtrs.values()].map((r) => r.token));
    document.querySelectorAll('[data-hold]').forEach((b) => {
      b.classList.toggle('is-held', active.has(b.dataset.hold));
    });
  }

  // Virtual sticks.  Mouse / pen / touch all go through Pointer Events; pointer capture keeps
  // the stick tracking even if the finger slides outside the base.  Spring-back centre = stop.
  function bindJoystick(el, key) {
    if (!el) return;
    const knob = el.querySelector('.tjoy-knob');
    let pid = null;
    const apply = (e) => {
      const r = el.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const R = r.width * 0.30;
      let dx = e.clientX - cx, dy = e.clientY - cy;
      if (halted) { dx = 0; dy = 0; }
      const len = Math.hypot(dx, dy);
      if (len > R) { dx *= R / len; dy *= R / len; }
      if (knob) knob.style.transform = `translate(calc(-50% + ${dx.toFixed(1)}px), calc(-50% + ${dy.toFixed(1)}px))`;
      let nx = dx / R, ny = -dy / R;
      const mag = Math.hypot(nx, ny);
      if (mag < JOY_DEADZONE) { nx = 0; ny = 0; }
      else {
        const eff = Math.min(1, (mag - JOY_DEADZONE) / (0.86 - JOY_DEADZONE));
        nx = (nx / mag) * eff; ny = (ny / mag) * eff;
      }
      teleop.joy[key].x = nx;
      teleop.joy[key].y = ny;
    };
    const release = (e) => {
      if (pid === null || (e && e.pointerId !== pid)) return;
      const p = pid; pid = null;
      teleop.joy[key].x = 0; teleop.joy[key].y = 0;
      if (knob) knob.style.transform = '';
      el.classList.remove('is-active');
      try { if (el.hasPointerCapture(p)) el.releasePointerCapture(p); } catch (_) { /* noop */ }
    };
    el.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      if (pid !== null) return;
      e.preventDefault();
      e.stopPropagation();
      blurButton();
      teleopTakeControl();
      pid = e.pointerId;
      try { el.setPointerCapture(pid); } catch (_) { /* noop */ }
      el.classList.add('is-active');
      apply(e);
    });
    el.addEventListener('pointermove', (e) => {
      if (pid === null || e.pointerId !== pid) return;
      e.preventDefault();
      apply(e);
    });
    el.addEventListener('pointerup', release);
    el.addEventListener('pointercancel', release);
    el.addEventListener('lostpointercapture', (e) => { if (e.pointerId === pid) release(e); });
    el.addEventListener('contextmenu', (e) => e.preventDefault());
  }
  bindJoystick($('#joy-drive'), 'drive');
  bindJoystick($('#joy-arm'), 'arm');

  // Hold-to-jog buttons: one press = one continuous joint rate; lifting the finger stops it.
  $$('[data-hold]').forEach((btn) => {
    const token = btn.dataset.hold;
    const end = (e) => {
      const rec = holdPtrs.get(e.pointerId);
      if (!rec || rec.token !== token) return;
      holdPtrs.delete(e.pointerId);
      if (![...holdPtrs.values()].some((r) => r.token === token)) teleop.held.delete(token);
      syncHeldUI();
      try { if (btn.hasPointerCapture(e.pointerId)) btn.releasePointerCapture(e.pointerId); } catch (_) { /* noop */ }
    };
    btn.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      blurButton();
      teleopTakeControl();
      try { btn.setPointerCapture(e.pointerId); } catch (_) { /* noop */ }
      holdPtrs.set(e.pointerId, { token, btn });
      teleop.held.add(token);
      syncHeldUI();
      updateHUD(0, true);
    });
    btn.addEventListener('pointerup', end);
    btn.addEventListener('pointercancel', end);
    btn.addEventListener('lostpointercapture', end);
    btn.addEventListener('contextmenu', (e) => e.preventDefault());
  });

  // Fixed-force clamp buttons: one tap sets the force level and drives the jaws closed.
  $$('[data-grip]').forEach((btn) => {
    btn.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      blurButton();
      teleopTakeControl();
      const f = Number(btn.dataset.grip);
      robot.clampGrip(f);
      showToast(`夹爪闭合 · 定力 <em>${f} N</em>`, 1300);
      updateHUD(0, true);
    });
    btn.addEventListener('contextmenu', (e) => e.preventDefault());
  });

  // Open: one tap runs the jaws open for ~1.1 s (old closed target -> release threshold is
  // ~0.65 s), then closes the pulse.  It is stopped immediately by 急停 / 收臂回位.
  const openBtn = $('[data-action="open"]');
  if (openBtn) {
    let openTimer = 0;
    openBtn.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      blurButton();
      teleopTakeControl();
      teleop.openUntil = performance.now() + 1100;
      // Clear any previous clamp verdict now: the jaws are opening / releasing, so an old
      // "夹空" or "已夹住" line would be stale.  The next clamp button re-populates it.
      robot.state.gripResult = '';
      robot.state.gripBroken = null;
      openBtn.classList.add('is-held');
      clearTimeout(openTimer);
      openTimer = setTimeout(() => openBtn.classList.remove('is-held'), 1160);
      showToast('夹爪张开 · <em>松开</em>', 1200);
      updateHUD(0, true);
    });
    openBtn.addEventListener('contextmenu', (e) => e.preventDefault());
  }

  const homeBtn = $('[data-action="home"]');
  if (homeBtn) {
    homeBtn.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      blurButton();
      homeAll();
    });
    homeBtn.addEventListener('contextmenu', (e) => e.preventDefault());
  }
  const estopBtn = $('[data-action="estop"]');
  if (estopBtn) {
    estopBtn.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      blurButton();
      emergencyStop();
    });
    estopBtn.addEventListener('contextmenu', (e) => e.preventDefault());
  }

  // Losing focus / hiding the tab must never leave a virtual stick or button latched.
  window.addEventListener('blur', () => teleopReset());
  document.addEventListener('visibilitychange', () => { if (document.hidden) teleopReset(); });

  /* ---------------------------- update loop --------------------------- */

  let last = performance.now();

  const followTarget = new THREE.Vector3();
  const wristPos = new THREE.Vector3();
  const wristQuat = new THREE.Quaternion();
  const wristDir = new THREE.Vector3();
  const wristUp = new THREE.Vector3();
  const zoomPos = new THREE.Vector3();
  // Generic metric ruler for the zoomit view (observation only, no target detection):
  // a 10 cm grid with 5 cm minor lines on the horizontal plane through the gripper
  // centre.  It rides with the gripper and is visible only in the zoomit camera, so the
  // model can read how far a real object is east/west/north/south of the jaws.  The
  // cyan cross marks the tool centre; it is drawn without depth test so the arm/gripper
  // never hides it.
  const zoomGrid = (() => {
    const g = new THREE.Group();
    g.name = 'ZoomMetricGrid';
    const R = 0.5, STEP = 0.1, MINOR = 0.05;
    const segs = [], minorSegs = [];
    for (let i = -5; i <= 5; i++) {
      const v = i * STEP;
      segs.push(-R, 0, v, R, 0, v);
      segs.push(v, 0, -R, v, 0, R);
    }
    for (let i = -9; i <= 9; i += 2) {
      const v = i * MINOR;
      minorSegs.push(-R, 0, v, R, 0, v);
      minorSegs.push(v, 0, -R, v, 0, R);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(segs, 3));
    const mat = new THREE.LineBasicMaterial({ color: 0x2b2f36, transparent: true, opacity: 0.72, depthWrite: false });
    g.add(new THREE.LineSegments(geo, mat));
    const mgeo = new THREE.BufferGeometry();
    mgeo.setAttribute('position', new THREE.Float32BufferAttribute(minorSegs, 3));
    const mmat = new THREE.LineBasicMaterial({ color: 0x5b626b, transparent: true, opacity: 0.40, depthWrite: false });
    g.add(new THREE.LineSegments(mgeo, mmat));
    // flat cyan cross (thin quads) + small ring, always on top of meshes
    const cy = 0.004, ao = 0.10, hw = 0.0032;
    const cq = [
      -ao, cy, -hw, ao, cy, -hw, ao, cy, hw, -ao, cy, -hw, ao, cy, hw, -ao, cy, hw,
      -hw, cy, -ao, hw, cy, -ao, hw, cy, ao, -hw, cy, -ao, hw, cy, ao, -hw, cy, ao,
    ];
    const cgeo = new THREE.BufferGeometry();
    cgeo.setAttribute('position', new THREE.Float32BufferAttribute(cq, 3));
    const cmat = new THREE.MeshBasicMaterial({ color: 0x00b4e6, transparent: true, opacity: 0.98, depthTest: false, depthWrite: false, side: THREE.DoubleSide });
    const cross = new THREE.Mesh(cgeo, cmat);
    cross.renderOrder = 40;
    g.add(cross);
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.012, 0.019, 24), cmat);
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = cy + 0.0005;
    ring.renderOrder = 40;
    g.add(ring);
    g.visible = false;
    g.renderOrder = 20;
    return g;
  })();
  scene.add(zoomGrid);

  // Generic 1 m floor grid for the two far overhead views (observation only, no labels,
  // no targets): lines sit at integer world x / z on the floor plane, so a model can map
  // what it sees in overview/top to the same (x, z) metres as the telemetry.
  const floorGrid = (() => {
    const g = new THREE.Group();
    g.name = 'FloorMetricGrid';
    const segs = [];
    const X0 = -9, X1 = 9, Z0 = -6, Z1 = 7;
    for (let x = X0; x <= X1; x++) segs.push(x, 0, Z0, x, 0, Z1);
    for (let z = Z0; z <= Z1; z++) segs.push(X0, 0, z, X1, 0, z);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(segs, 3));
    const mat = new THREE.LineBasicMaterial({ color: 0x30506a, transparent: true, opacity: 0.55, depthWrite: false });
    g.add(new THREE.LineSegments(geo, mat));
    g.visible = false;
    g.renderOrder = 5;
    return g;
  })();
  scene.add(floorGrid);

  function updateCamera(dt) {
    zoomGrid.visible = false;
    floorGrid.visible = (currentView === 'top' || currentView === 'overview');
    if (floorGrid.visible) {
      const lv0 = robot.state.level === 'street' ? STREET_Y : FLOOR;
      floorGrid.position.set(0, lv0 + 0.006, 0);
    }
    if (tween) {
      tween.t += dt;
      const u = Math.min(1, tween.t / tween.dur);
      const e = u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
      camera.position.lerpVectors(tween.fromPos, tween.toPos, e);
      currentLook.lerpVectors(tween.fromLook, tween.toLook, e);
      camera.lookAt(currentLook);
      if (u >= 1) {
        const tw = tween; tween = null;
        camera.position.copy(tw.toPos);
        currentLook.copy(tw.toLook);
        camera.lookAt(currentLook);
        if (tw.orbitAfter) {
          configureOrbit(tw.cfg);
          controls.target.copy(tw.toLook);
          controls.enabled = true;
          controls.update();
        } else {
          controls.target.copy(tw.toLook);
          controls.enabled = false;
        }
      }
      return;
    }
    if (currentView === 'top') {
      // close-range overhead observation: robot at screen centre, north (-z) up, east (+x) right
      const st = robot.state;
      const fy = st.level === 'street' ? STREET_Y : FLOOR;
      camera.up.set(0, 0, -1);
      camera.position.set(st.x, fy + 5.2, st.z);
      currentLook.set(st.x, fy, st.z);
      camera.lookAt(currentLook);
      return;
    }
    if (currentView === 'zoomit') {
      // close-up observation riding with the gripper tool centre: from 0.55 m above and
      // 0.85 m south, looking north-down at the jaws. Oblique (not straight down) so
      // transparent glassware on the white table shows its silhouette; north (-z) up,
      // east (+x) right, gripper at screen centre. No object detection — purely a second
      // camera pose, the model reads the relative position itself.
      const anchor = robot.arms && robot.arms.left && robot.arms.left.anchor;
      if (anchor) {
        anchor.getWorldPosition(zoomPos);
        zoomGrid.position.copy(zoomPos);
        zoomGrid.visible = true;
        camera.up.set(0, 0, -1);
        camera.position.set(zoomPos.x, zoomPos.y + 0.70, zoomPos.z + 0.80);
        currentLook.set(zoomPos.x, zoomPos.y, zoomPos.z);
        camera.lookAt(currentLook);
      }
      return;
    }
    if (currentView === 'zoomtop') {
      // near-nadir close-up riding with the gripper tool centre: 0.95 m above and a hair
      // south, looking straight down; north (-z) up, east (+x) right, gripper centred.
      // The same 10 cm / 5 cm metric grid and cyan tool-centre cross are shown; because
      // the view is almost vertical, one 5 cm cell reads as 5 cm in every direction.
      const anchor = robot.arms && robot.arms.left && robot.arms.left.anchor;
      if (anchor) {
        anchor.getWorldPosition(zoomPos);
        zoomGrid.position.copy(zoomPos);
        zoomGrid.visible = true;
        camera.up.set(0, 0, -1);
        camera.position.set(zoomPos.x, zoomPos.y + 0.95, zoomPos.z + 0.04);
        currentLook.set(zoomPos.x, zoomPos.y, zoomPos.z);
        camera.lookAt(currentLook);
      }
      return;
    }
    if (currentView === 'wrist') {
      // rigid wrist camera: pose taken from the robot's real URDF optical frame
      const fg = robot.linkGroups && robot.linkGroups.left_wrist_camera_optical_frame;
      if (fg) {
        fg.updateWorldMatrix(true, false);
        fg.matrixWorld.decompose(wristPos, wristQuat, new THREE.Vector3());
        wristDir.set(0, 0, 1).applyQuaternion(wristQuat);
        wristUp.set(1, 0, 0).applyQuaternion(wristQuat);
        camera.up.copy(wristUp);
        camera.position.copy(wristPos);
        currentLook.copy(wristPos).addScaledVector(wristDir, 0.6);
        camera.lookAt(currentLook);
      }
      return;
    }
    if (currentView === 'fpv') {
      // the onboard camera is rigidly mounted: it sits exactly on the robot's camera every
      // frame, so the view turns and moves in lock-step with the deck (no chase lag).
      computeFpvTargets(tmpPos, tmpLook);
      camera.position.copy(tmpPos);
      currentLook.copy(tmpLook);
      camera.lookAt(tmpLook);
      return;
    }
    if (currentView === 'rear') {
      // high rear-facing reversing camera, rigidly mounted to the base
      computeRearTargets(tmpPos, tmpLook);
      camera.position.copy(tmpPos);
      currentLook.copy(tmpLook);
      camera.lookAt(tmpLook);
      return;
    }
    if (currentView === 'arm') {
      // v6.1 · arm work camera rides with the gripper (never a tween, no orbit controls)
      computeArmCamTargets(tmpPos, tmpLook);
      camera.position.copy(tmpPos);
      currentLook.copy(tmpLook);
      camera.lookAt(tmpLook);
      return;
    }
    if (controls.enabled) {
      controls.update();
      if (follow) {
        // V · follow view: keep the orbit camera's offset, but re-centre the target on the
        // robot 0.5 m above its deck origin every frame (mouse drag cancels it).
        const st = robot.state;
        followTarget.set(st.x, (st.level === 'street' ? STREET_Y : FLOOR) + 0.5, st.z);
        camera.position.x += followTarget.x - controls.target.x;
        camera.position.y += followTarget.y - controls.target.y;
        camera.position.z += followTarget.z - controls.target.z;
        controls.target.copy(followTarget);
        controls.update();
      }
      currentLook.copy(controls.target);
    }
  }

  /* ------------------------- private lift logic ----------------------- */

  function inLiftCar(st) {
    return st.x > 3.16 && st.x < 3.84 && st.z > 4.92 && st.z < 5.42;
  }
  function showLiftFade(dir) {
    const f = $('#liftFade'); if (!f) return;
    const fl = $('#liftFadeFloor'), tx = $('#liftFadeText');
    if (fl) fl.textContent = dir === 'down' ? '1F' : '4F';
    if (tx) tx.textContent = dir === 'down' ? '下行 · 街道层 · STREET LEVEL' : '上行 · 公寓层 · FOURTH FLOOR';
    f.classList.add('show');
  }
  function hideLiftFade() { const f = $('#liftFade'); if (f) f.classList.remove('show'); }

  function startRide(dir) {
    liftState.dir = dir; liftState.phase = 'closing'; liftState.t = 0; liftState.switched = false;
    keys.clear();
    robot.state.speed = 0; robot.state.yawRate = 0; robot.state.brake = true;
    showToast(dir === 'down' ? '电梯下行 · 前往 <em>1F 街道层</em> 垃圾分类点' : '电梯上行 · 回到 <em>4F 公寓层</em>', 1700);
  }
  function switchFloor() {
    const dest = liftState.dir === 'down' ? 'street' : 'apt';
    robot.setLevel(dest, dest === 'street' ? homeStreet : homeApt);
    robot.setPose(3.495, 5.08, dest === 'street' ? 0 : Math.PI);
    liftState.level = dest;
    liftState.switched = true;
    liftState.needExit = true;
    if (dest === 'street') setView('bins', { instant: true, force: true });
    else setView('fpv', { instant: true, force: true });
    updateHUD(0, true);
  }

  function updateLift(dt) {
    const st = robot.state;
    const L = liftState;
    if (L.cooldown > 0) L.cooldown = Math.max(0, L.cooldown - dt);
    let t4 = 0, t1 = 0;
    switch (L.phase) {
      case 'idle': {
        // after a ride the robot must first leave the car before another call can be placed
        if (L.needExit && !inLiftCar(st)) L.needExit = false;
        if (st.level === 'apt') {
          t4 = (st.x > 2.10 && st.z > 2.55) ? 1 : 0;
          t1 = 0;
          if (L.cooldown <= 0 && !L.needExit && inLiftCar(st)) startRide('down');
        } else {
          t1 = (st.x < 5.0 && st.x > 1.90 && st.z > 5.0 && st.z < 8.9) ? 1 : 0;
          t4 = 0;
          if (L.cooldown <= 0 && !L.needExit && inLiftCar(st)) startRide('up');
        }
        break;
      }
      case 'closing':
        L.t += dt;
        if (L.t >= 0.78) { L.phase = 'moving'; L.t = 0; showLiftFade(L.dir); }
        break;
      case 'moving':
        L.t += dt;
        if (!L.switched && L.t >= 1.12) { switchFloor(); }
        if (L.t >= 2.38) { L.phase = 'opening'; L.t = 0; hideLiftFade(); }
        break;
      case 'opening':
        L.t += dt;
        if (st.level === 'apt') t4 = 1; else t1 = 1;
        if (L.t >= 0.85) { L.phase = 'idle'; L.t = 0; L.cooldown = 0.85; L.dir = null; }
        break;
      default:
        break;
    }
    const k = 1 - Math.exp(-7.2 * dt);
    L.open4 += (t4 - L.open4) * k;
    L.open1 += (t1 - L.open1) * k;
    lift.setAptDoor(L.open4);
    lift.setGroundDoors(L.open1);
  }

  function updateBinLid(dt) {
    const st = robot.state;
    const want = (st.level === 'street' && liftState.phase === 'idle'
      && Math.hypot(st.x - FOOD_BIN.x, st.z - FOOD_BIN.z) < 2.05) ? 1 : 0;
    lidFood += (want - lidFood) * (1 - Math.exp(-5.2 * dt));
    if (outdoor && outdoor.setLid) outdoor.setLid('food', lidFood);
  }

  /* ----------------------- auto demo · TASK 01 ------------------------ */
  // Official LeNeo demo is `--demo-pick-orange`: pick the orange and place it.  Here the
  // same thing is played on the full-size home stage by a small phase machine that feeds
  // the exact same robot.update() input as the keyboard (drive velocity + lift target),
  // and sets the left arm's joint targets to the IK poses in leneo_demo.js.

  const PICK_HOME = pickables.map((it) => ({
    x: it.homeX, z: it.homeZ, y: it.restY, yaw: it.homeYaw || 0, surface: it.surface,
  }));
  const HOME5 = ARM_JOINTS.slice(0, 5).map((jn) => ARM_HOME[jn]);

  function driveTo(target, opts = {}) {
    const st = robot.state;
    const dx = target.x - st.x, dz = target.z - st.z;
    const dist = Math.hypot(dx, dz);
    const tol = opts.tol ?? 0.018;
    if (dist <= tol) return { done: true, drive: { linear: 0, angular: 0, brake: true } };
    const desired = Math.atan2(dx, dz);
    let err = wrapAngle(desired - st.yaw);
    let rev = false;
    if (Math.abs(err) > Math.PI / 2) { rev = true; err = wrapAngle(err + Math.PI); }
    const ang = clamp(err * 2.8, -ANGULAR, ANGULAR);
    let lin = 0;
    if (Math.abs(err) < 0.14) lin = (rev ? -1 : 1) * clamp(dist * 1.25, 0.035, LINEAR);
    return { done: false, drive: { linear: lin, angular: ang, brake: false } };
  }
  function turnTo(yawTarget, tol = 0.012) {
    const st = robot.state;
    const err = wrapAngle(yawTarget - st.yaw);
    if (Math.abs(err) <= tol) return { done: true, drive: { linear: 0, angular: 0, brake: true } };
    let ang = clamp(err * 3.0, -ANGULAR, ANGULAR);
    if (Math.abs(ang) < 0.08) ang = Math.sign(err) * 0.08;
    return { done: false, drive: { linear: 0, angular: ang, brake: false } };
  }

  function aimArm(side, q5, grip) {
    const a = robot.arms[side];
    for (let i = 0; i < 5; i++) {
      const jn = ARM_JOINTS[i];
      a.targets[jn] = clamp(q5[i], ARM_LIMITS[jn][0], ARM_LIMITS[jn][1]);
    }
    if (grip !== undefined && grip !== null) a.targets.gripper = clamp(grip, ARM_LIMITS.gripper[0], ARM_LIMITS.gripper[1]);
  }
  function poseReached(side, q5, tol) {
    const a = robot.arms[side];
    for (let i = 0; i < 5; i++) if (Math.abs(a.joints[ARM_JOINTS[i]] - q5[i]) > tol) return false;
    return true;
  }

  function gotoPhase(d, phase) { d.phase = phase; d.phaseT = 0; }
  function finishDemo(d, ok, message) {
    d.active = false; d.done = true; d.success = !!ok; d.message = message || (ok ? '橙子已放上餐桌 · TASK 01 完成' : '演示未完成');
    showToast(ok ? '<em>TASK 01 完成 ✓</em> · 橙子已放上餐桌' : `演示结束 · <em>${d.message}</em>`, ok ? 3000 : 2200);
    updateHUD(0, true);
  }
  function stopDemo(reason = 'button') {
    if (!demo) return;
    demo.active = false; demo.done = true; demo.success = false; demo.message = 'stopped:' + reason;
    showToast('演示已停止 · 可随时接管操控', 1400);
    updateHUD(0, true);
  }
  function cancelDemo(reason = 'cancel') { stopDemo(reason); }

  function stepTask1(d, dt) {
    d.t += dt; d.phaseT += dt;
    const st = robot.state;
    const a = robot.arms.left;
    const locked = liftState.phase !== 'idle' || halted;
    const input = { drive: { linear: 0, angular: 0, brake: true }, lift: { target: d.liftTarget }, arm: null, home: false, locked };
    if (d.t > 150 || d.phaseT > 40) {
      finishDemo(d, false, 'stuck at ' + d.phase);
      return input;
    }
    switch (d.phase) {
      case 'toPickStand': {
        const r = driveTo(TASK1.pickStand, { tol: 0.018 });
        input.drive = r.drive;
        if (r.done) gotoPhase(d, 'liftDown');
        break;
      }
      case 'liftDown': {
        d.liftTarget = TASK1.liftPick;
        aimArm('left', HOME5, TASK1.gripHome);
        if (Math.abs(st.lift - TASK1.liftPick) < 0.0015 && poseReached('left', HOME5, 0.02)) gotoPhase(d, 'pickAbove');
        break;
      }
      case 'pickAbove': {
        d.liftTarget = TASK1.liftPick;
        aimArm('left', TASK1.poses.pickAbove, TASK1.gripHome);
        if (poseReached('left', TASK1.poses.pickAbove, 0.012)) gotoPhase(d, 'pickDown');
        break;
      }
      case 'pickDown': {
        d.liftTarget = TASK1.liftPick;
        aimArm('left', TASK1.poses.pick, TASK1.gripHome);
        if (poseReached('left', TASK1.poses.pick, 0.008)) gotoPhase(d, 'closeGrip');
        break;
      }
      case 'closeGrip': {
        d.liftTarget = TASK1.liftPick;
        aimArm('left', TASK1.poses.pick, TASK1.gripClose);
        if (!a.holding && a.joints.gripper <= TASK1.gripClose + 0.06) robot.grasp('left');
        if (a.holding && Math.abs(a.joints.gripper - TASK1.gripClose) < 0.012) gotoPhase(d, 'liftUp');
        else if (!a.holding && a.joints.gripper <= TASK1.gripClose + 0.002) finishDemo(d, false, '未抓住橙子');
        break;
      }
      case 'liftUp': {
        d.liftTarget = TASK1.liftPick + 0.18;
        aimArm('left', TASK1.poses.pick, TASK1.gripClose);
        if (Math.abs(st.lift - d.liftTarget) < 0.002) gotoPhase(d, 'fold');
        break;
      }
      case 'fold': {
        aimArm('left', HOME5, TASK1.gripClose);
        if (poseReached('left', HOME5, 0.02)) gotoPhase(d, 'liftCarry');
        break;
      }
      case 'liftCarry': {
        d.liftTarget = TASK1.liftCarry;
        aimArm('left', HOME5, TASK1.gripClose);
        if (Math.abs(st.lift - TASK1.liftCarry) < 0.002) gotoPhase(d, 'backUp');
        break;
      }
      case 'backUp': {
        d.liftTarget = TASK1.liftCarry;
        aimArm('left', HOME5, TASK1.gripClose);
        const r = driveTo(TASK1.backStand, { tol: 0.018 });
        input.drive = r.drive;
        if (r.done) gotoPhase(d, 'turnPlace');
        break;
      }
      case 'turnPlace': {
        d.liftTarget = TASK1.liftCarry;
        aimArm('left', HOME5, TASK1.gripClose);
        const r = turnTo(TASK1.placeStand.yaw, 0.012);
        input.drive = r.drive;
        if (r.done) gotoPhase(d, 'liftPlace');
        break;
      }
      case 'liftPlace': {
        d.liftTarget = TASK1.liftPlace;
        aimArm('left', HOME5, TASK1.gripClose);
        if (Math.abs(st.lift - TASK1.liftPlace) < 0.002) gotoPhase(d, 'placeAbove');
        break;
      }
      case 'placeAbove': {
        d.liftTarget = TASK1.liftPlace;
        aimArm('left', TASK1.poses.placeAbove, TASK1.gripClose);
        if (poseReached('left', TASK1.poses.placeAbove, 0.012)) gotoPhase(d, 'placeDown');
        break;
      }
      case 'placeDown': {
        d.liftTarget = TASK1.liftPlace;
        aimArm('left', TASK1.poses.place, TASK1.gripClose);
        if (poseReached('left', TASK1.poses.place, 0.006)) gotoPhase(d, 'openGrip');
        break;
      }
      case 'openGrip': {
        d.liftTarget = TASK1.liftPlace;
        aimArm('left', TASK1.poses.place, TASK1.gripOpen);
        if (!a.holding && a.joints.gripper >= 1.36) gotoPhase(d, 'retract');
        break;
      }
      case 'retract': {
        d.liftTarget = TASK1.liftPlace;
        aimArm('left', TASK1.poses.retract, TASK1.gripOpen);
        if (poseReached('left', TASK1.poses.retract, 0.02)) gotoPhase(d, 'finish');
        break;
      }
      case 'finish': {
        d.liftTarget = 0;
        aimArm('left', HOME5, TASK1.gripHome);
        if (poseReached('left', HOME5, 0.02) && Math.abs(st.lift) < 0.003) {
          d.holdT = (d.holdT || 0) + dt;
          if (d.holdT > 1.2) {
            const ok = computeMission() === 'done';
            finishDemo(d, ok, ok ? '橙子已放上餐桌' : '橙子未落在餐桌上');
          }
        }
        break;
      }
      default: break;
    }
    return input;
  }

  function stepDemo(dt) {
    if (demo.task === 1) return stepTask1(demo, dt);
    demo.active = false; demo.done = true;
    return { drive: { linear: 0, angular: 0, brake: true }, lift: { target: 0 }, arm: null, locked: true };
  }

  function startDemo(task = 1) {
    task = task === 2 ? 2 : 1;
    if (demo && demo.active) stopDemo('switch');
    resetWorld({ silent: true });
    keys.clear(); halted = false;
    if (task === 2) {
      showToast('TASK 02 · 厨余垃圾袋 → 1F 绿色厨余桶 为<em>手动任务</em> · 先试 TASK 01 自动演示', 2800);
      return false;
    }
    robot.setSide('left');
    refreshArmTabs(); refreshJointRows();
    demo = {
      active: true, task, phase: 'toPickStand', phaseT: 0, t: 0, holdT: 0,
      done: false, success: false, message: '', liftTarget: 0, startedAt: performance.now(),
    };
    setView('fpv', { instant: true, force: true });
    showToast('自动演示 · <em>TASK 01</em> · 橙子 → 餐桌（左臂）', 2200);
    updateHUD(0, true);
    return true;
  }

  function resetWorld(opts = {}) {
    if (demo && demo.active) { demo.active = false; demo.done = true; demo.message = 'reset'; }
    if (robot.arms.left.holding) robot.releaseHeld('left');
    // lift back to 4F, doors shut, nothing pending
    liftState.phase = 'idle'; liftState.dir = null; liftState.t = 0; liftState.switched = false;
    liftState.cooldown = 0; liftState.needExit = false; liftState.level = 'apt';
    liftState.open4 = 0; liftState.open1 = 0;
    hideLiftFade();
    lidFood = 0; if (outdoor && outdoor.setLid) outdoor.setLid('food', 0);
    if (lift && lift.setAptDoor) lift.setAptDoor(0);
    if (lift && lift.setGroundDoors) lift.setGroundDoors(0);
    robot.setLevel('apt', homeApt);
    robot.reset();
    if (physics) physics.reset();
    pickables.forEach((it, i) => {
      const h = PICK_HOME[i];
      if (it.blob && it.blob.parent !== homeApt) homeApt.add(it.blob);
      it.group.visible = true;
      it.group.position.set(h.x, h.y, h.z);
      it.group.rotation.set(0, h.yaw, 0);
      it.restY = h.y; it.surface = h.surface; it.level = 'apt';
      it.fall = null; it.heldBy = null; it.disposed = false; it.binned = false; it.binDrop = false;
      if (it.blob) {
        it.blob.position.x = h.x; it.blob.position.z = h.z;
        it.blob.visible = h.surface === 'floor';
      }
    });
    binDrop = null; trashDone = false; trashState = null; missionState = null; missionAnnounced = false;
    keys.clear(); halted = false; follow = false;
    fpvCam.pan = 0; fpvCam.tilt = 0;
    demo = null;
    updateHUD(0, true);
    return window.__SIM__.state ? window.__SIM__.state() : null;
  }

  // All game logic in one place so the rAF loop and the deterministic
  // debug stepper (window.__SIM__.stepSim) exercise exactly the same path.
  function simulate(dt) {
    let input;
    if (demo && demo.active) {
      input = stepDemo(dt);
    } else {
      const locked = liftState.phase !== 'idle' || halted;
      const k = keys;
      const space = k.has('Space') || halted;
      const tp = teleop;
      const keyLin = LINEAR * ((k.has('KeyW') || k.has('ArrowUp') ? 1 : 0) - (k.has('KeyS') || k.has('ArrowDown') ? 1 : 0));
      const keyAng = ANGULAR * ((k.has('KeyA') || k.has('ArrowLeft') ? 1 : 0) - (k.has('KeyD') || k.has('ArrowRight') ? 1 : 0));
      // Two excavator-style sticks: left = travel + steering, right = shoulder pan + arm raise/lower.
      const lin = clamp(keyLin + LINEAR * tp.joy.drive.y, -LINEAR, LINEAR);
      const ang = clamp(keyAng - ANGULAR * tp.joy.drive.x, -ANGULAR, ANGULAR);
      const liftKey = (k.has('KeyQ') || k.has('KeyR') ? 1 : 0) - (k.has('KeyE') || k.has('KeyF') ? 1 : 0);
      const liftBtn = (tp.held.has('liftUp') ? 1 : 0) - (tp.held.has('liftDown') ? 1 : 0);
      const liftVel = LIFT_RATE * clamp(liftKey + liftBtn, -1, 1);
      const stop = locked || space;
      // Raw actuator rates for the arm: keyboard (selected joint), right stick, and the
      // hold-to-jog buttons all feed the same physical joint targets.  No IK, no auto-grasp.
      const armRates = {};
      const addRate = (joint, rate) => { if (rate) armRates[joint] = (armRates[joint] || 0) + rate; };
      if (!locked) {
        const keyArm = ARM_RATE * ((k.has('KeyJ') ? 1 : 0) - (k.has('KeyK') ? 1 : 0));
        if (keyArm) addRate(robot.state.selectedJoint, keyArm);
        if (tp.joy.arm.x) addRate('shoulder_pan', ARM_RATE * tp.joy.arm.x);
        // stick up = raise the boom from the folded home pose (shoulder_lift increases from
        // −90° toward the table; the home pose is the arm hanging/folded at the mast).
        if (tp.joy.arm.y) addRate('shoulder_lift', +ARM_RATE * tp.joy.arm.y);
        if (tp.held.has('elbowExt')) addRate('elbow_flex', -ARM_RATE);
        if (tp.held.has('elbowFold')) addRate('elbow_flex', +ARM_RATE);
        if (tp.held.has('wristUp')) addRate('wrist_flex', -ARM_RATE);
        if (tp.held.has('wristDown')) addRate('wrist_flex', +ARM_RATE);
        if (tp.held.has('rollCCW')) addRate('wrist_roll', +ARM_RATE);
        if (tp.held.has('rollCW')) addRate('wrist_roll', -ARM_RATE);
        if (performance.now() < tp.openUntil) addRate('gripper', +ARM_RATE);
      }
      const armList = Object.entries(armRates)
        .filter(([, rate]) => rate !== 0)
        .map(([joint, rate]) => ({ side: 'left', joint, rate }));
      // arm input is deliberately decoupled from the base brake/space: the arm keeps
      // moving while W/A/S/D drive the base (one operator can do both at once).
      input = {
        drive: { linear: stop ? 0 : lin, angular: stop ? 0 : ang, brake: !!stop },
        lift: { vel: stop ? 0 : liftVel },
        arm: (!locked && armList.length) ? armList : null,
        home: false,
        locked,
      };
    }
    const physSnap = physics ? physics.snapshotRobot() : null;
    robot.update(input, dt);
    if (physics) physics.afterRobot(physSnap, dt);
    // Single fixed body camera: nothing to aim.  It rides the lift carriage via robot.fpvPose().
    updateLift(dt);
    updateBinLid(dt);
    updateBinDrop(dt);
    world.update(dt);
    updateCamera(dt);
    updateHUD(dt);
  }

  function frame(now) {
    requestAnimationFrame(frame);
    noteFrame(now);
    const dt = Math.min(0.05, Math.max(0.0005, (now - last) / 1000));
    last = now;
    simulate(dt);
    if (renderEnabled) {
      if (perf && perf.render) perf.render(dt);
      else composer.render(dt);
      renderArmPip();
    }
  }

  /* ------------------------------- resize ----------------------------- */

  window.addEventListener('resize', () => {
    const w = window.innerWidth, h = window.innerHeight;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
    layoutArmPip(true);
  });

  /* ----------------------------- URL options -------------------------- */

  /* ----------------------------- URL options -------------------------- */

  const params = new URLSearchParams(location.search);
  // v3 single-arm build: ?arm=right / ?mode=rightArm / ?device=right are legacy links — there
  // is only the left-mounted SO-101, so every arm parameter resolves to 'left'.
  const armParam = params.get('arm') || params.get('mode') || params.get('device') || '';
  robot.setSide('left');
  refreshArmTabs(); refreshJointRows();
  // Single on-body camera build: `?view=` is ignored — the only view is the mast D435 feed.
  // `?pip=` is also ignored — there is no picture-in-picture / third-person inset any more.
  const firstView = 'fpv';
  ARM_PIP.mode = 'off';
  // Manual-teleop start: park the mast carriage at the top of its stroke (+364 mm,
  // camera optical centre 1.07 m above the floor, pitched 45° down as on the real URDF
  // camera_link).  At this height the single on-body camera sees the dining table and
  // glassware; lowering the mast tilts the view further down toward the chair/floor.
  // The camera follows lift exactly — 降 to 0 shows the real low, obstructed view.
  robot.setLift(0.364);
  robot.state.brake = true;
  // the loading fade is quick; set the chosen view immediately so the first frame is already composed
  setView(firstView, { instant: true, force: true, keepFollow: true });
  refreshMission();
  refreshTrash();
  if (outdoor && outdoor.setLid) outdoor.setLid('food', 0);
  lift.setAptDoor(0); lift.setGroundDoors(0);
  updateHUD(0, true);

  // ---- CPU light bake + static batching + lightweight pipeline -----------
  // Everything built so far (world, interior, robot, pickables, lift, bins) is lit on
  // the CPU once, merged into a handful of batches and swapped to unlit vertex-colour
  // materials.  Static surfaces become MeshBasicMaterial; robot / pickables / doors /
  // lids stay Lambert and keep the two remaining real lights.  Takes a few seconds and
  // is reported through __BAKE__ (ms, meshes merged, batches, triangles...).
  setProgress(86, '正在用 CPU 烘焙光影 …');
  await nextFrame();
  if (firstView === 'overview') world.setCutaway(true);
  const bakeReport = await installLightBake({
    scene, renderer, world, robot, pickables, camera,
    ownRoots: physics ? physics.ownRoots : [],
    pixelRatio: Math.min(window.devicePixelRatio || 1, 1),
    progress: (p, text) => setProgress(86 + p * 0.13, text),
  });
  window.__BAKE__ = bakeReport;
  // sunset view: hide the (now gradient) sky dome so the art-directed dusk backdrop shows
  if (world.sky) world.sky.visible = firstView !== 'sunset';
  perf = { render: () => renderer.render(scene, camera), report: bakeReport };
  window.__SIM__.perf = perf;

  // warm up shaders & render the first frame behind the loader
  setProgress(99, '正在点亮最后一盏灯 …');
  await nextFrame();
  renderer.render(scene, camera);
  await nextFrame();
  renderer.render(scene, camera);
  setProgress(100, '场景就绪 · 欢迎回家');
  await sleep(520);
  const loader = $('#loader');
  if (loader) loader.classList.add('done');
  setTimeout(() => { if (loader && loader.parentNode) loader.parentNode.removeChild(loader); }, 1400);

  /* ---------------------------- public API ---------------------------- */

  /* ---------------------------- public API ---------------------------- */

  const sim = window.__SIM__;
  const demoSummary = () => (demo ? {
    active: !!demo.active, task: demo.task, phase: demo.phase, done: !!demo.done,
    success: !!demo.success, message: demo.message || '', t: +(demo.t || 0).toFixed(2),
  } : { active: false, task: null, phase: '', done: false, success: false, message: '', t: 0 });
  const armSummary = (side) => {
    const a = robot.arms[side];
    return {
      side, joints: { ...a.joints }, targets: { ...a.targets },
      jointsDeg: ARM_JOINTS.map((j) => a.joints[j] * R2D),
      gripper: a.joints.gripper, gripperTarget: a.targets.gripper,
      holding: a.holding ? a.holding.name : null,
    };
  };

  sim.spec = {
    LIFT_MIN, LIFT_MAX, LIFT_STROKE, LIFT_RATE, LIFT_STEP, ARM_RATE, LINEAR, ANGULAR,
    TRACK, WHEEL_R, WHEEL_W, ARM_JOINTS: [...ARM_JOINTS],
    singleArm: true, sides: ['left'],
    ARM_LIMITS: JSON.parse(JSON.stringify(ARM_LIMITS)), ARM_LIMITS_DEG: JSON.parse(JSON.stringify(ARM_LIMITS_DEG)),
    ARM_HOME: { ...ARM_HOME },
    GRIP_CLOSE, GRIP_OPEN, GRIP_HOME, GRIP_RELEASE,
    start: { ...LENEO_START }, streetStart: { ...STREET_START }, FLOOR, FOOD_BIN: { ...FOOD_BIN },
    ROBOT: { ...ROBOT }, views: ['fpv'],
    // Single real on-body camera: the D435 on the lift mast/carriage (URDF camera_link).
    // Its optical centre rides the real lift joint: y = 0.7075 + lift, z = 0.172; the
    // URDF camera_fixed orientation and profile are 45° down, VFOV 58° at 640×480.
    fpv: { x: 0, yBase: 0.7075, z: 0.172, pitchDeg: -45, vfov: 58, width: 640, height: 480, lookDistance: 2.0,
      followLift: true, panLimitDeg: 0, tiltMinDeg: 0, tiltMaxDeg: 0, camRate: 0,
      note: 'only camera: D435 on lift mast; follows lift_joint; no gimbal/rear/third-person/wrist feed in UI' },
    scan: { rays: 72, fovDeg: 360, maxRange: 6.0 },
    armCam: { disabled: true, fov: 62, aspect: 4 / 3, insets: [], defaultInset: null, pool: [] },
    teleop: { sticks: ['left: drive + steer', 'right: shoulder pan + arm raise/lower'], forceN: [1, 2, 5, 10] },
    demo: { task1: 'automatic (left arm): orange -> dining table', task2: 'manual: food-waste bag -> lift -> 1F food bin' },
  };
  sim.model = leneo.model;
  sim.manifest = leneo.manifest;
  sim.assetsMeta = leneo.meta;
  sim.leneo = leneo;

  sim.setView = (name, opts) => { setView(name, opts || {}); return currentView; };
  sim.setMode = (name, opts) => setMode(name, opts || {});
  sim.setDevice = (name, opts) => setDevice(name, opts || {});
  sim.cycleMode = cycleMode;
  sim.setSide = (side, opts) => setSide(side, opts || {});
  sim.selectJoint = selectJoint;
  sim.setCutaway = (v) => world.setCutaway(!!v);
  sim.toggleView = toggleView;
  sim.updateHUD = () => updateHUD(0, true);
  sim.showToast = showToast;
  sim.snapCamera = snapCamera;
  sim.setFollow = (v) => setFollow(v, { silent: true });
  sim.toggleFollow = toggleFollow;
  sim.toggleTransparent = toggleTransparent;
  sim.setInspect = (open) => robot.setInspect(open);
  // Expose the virtual sticks / hold-button state for manual-teleop tests and debugging.
  sim.teleop = teleop;
  sim.resetTeleop = () => { teleopReset(); return true; };
  sim.fpvRig = () => {
    const rig = robot.fpvPose();
    // Rigid body camera: no pan/tilt gimbal, heading always equals the robot heading.
    return {
      ...rig, panDeg: 0, tiltDeg: 0, panLimitDeg: 0, tiltMinDeg: 0, tiltMaxDeg: 0,
      worldYawDeg: +((((((robot.state.yaw) * 180) / Math.PI) + 180) % 360 + 360) % 360 - 180).toFixed(2),
      worldPitchDeg: +rig.pitchDeg.toFixed(2),
    };
  };
  // Single-camera contract: the old gimbal / observe / PIP APIs are kept as inert no-ops so
  // external callers fail safe instead of moving or aiming anything that is not on the robot.
  sim.setFpvCam = () => sim.fpvRig();
  sim.observeDir = () => ({ panDeg: 0, tiltDeg: 0, active: false });
  sim.clearObserve = () => ({ active: false });
  sim.setPip = () => 'off';
  sim.setRenderEnabled = (v) => { renderEnabled = !!v; return renderEnabled; };
  sim.renderEnabled = () => renderEnabled;
  sim.pipInfo = () => sim.armCamInfo();
  sim.armCamInfo = () => {
    return {
      mode: 'off', visible: false, rect: null,
      aspect: +(armCam.aspect || 4 / 3).toFixed(3), fov: armCam.fov,
      pick: -1, pos: null, look: null,
    };
  };
  // v6 · 2-D onboard range scanner (lidar): n rays over [startDeg, startDeg + fovDeg] relative
  // to the robot heading (0 = forward, + = left, same convention as yaw), cast against the
  // same AABB colliders the base uses, plus floor-borne pickables on the apartment floor.
  sim.scan = (opts = {}) => {
    const st = robot.state;
    const n = Math.max(1, Math.min(360, Math.round(Number(opts.rays) || 72)));
    const fov = Math.max(5, Math.min(360, Number(opts.fovDeg) || 360));
    const maxRange = Math.max(0.1, Math.min(20, Number(opts.maxRange) || 6.0));
    const startDeg = Number.isFinite(Number(opts.startDeg)) ? Number(opts.startDeg) : -fov / 2;
    const baseYawDeg = Number(opts.yawDeg) || 0;
    const list = st.level === 'street' ? world.streetColliders : world.colliders;
    const boxes = [];
    for (const c of list) boxes.push({ x: c.x, z: c.z, hw: c.hw, hd: c.hd });
    if (st.level === 'apt') {
      for (const it of pickables) {
        if (it.disposed || it.heldBy || it.level !== 'apt' || it.fall) continue;
        const p = it.group.position;
        if (p.y > 0.3) continue;
        const r = Math.max(0.06, Number(it.blockR) || 0.12);
        boxes.push({ x: p.x, z: p.z, hw: r, hd: r });
      }
    }
    const ox = st.x, oz = st.z;
    const angles = [], ranges = [];
    for (let i = 0; i < n; i++) {
      const rel = n === 1 ? 0 : startDeg + (fov * i) / (n - 1);
      const yaw = st.yaw + ((baseYawDeg + rel) * Math.PI) / 180;
      const dx = Math.sin(yaw), dz = Math.cos(yaw);
      let best = maxRange;
      for (const b of boxes) {
        let t0 = 0.02, t1 = best;
        if (Math.abs(dx) < 1e-9) {
          if (ox < b.x - b.hw || ox > b.x + b.hw) continue;
        } else {
          let a = (b.x - b.hw - ox) / dx, c = (b.x + b.hw - ox) / dx;
          if (a > c) { const t = a; a = c; c = t; }
          if (a > t0) t0 = a; if (c < t1) t1 = c;
          if (t0 > t1) continue;
        }
        if (Math.abs(dz) < 1e-9) {
          if (oz < b.z - b.hd || oz > b.z + b.hd) continue;
        } else {
          let a = (b.z - b.hd - oz) / dz, c = (b.z + b.hd - oz) / dz;
          if (a > c) { const t = a; a = c; c = t; }
          if (a > t0) t0 = a; if (c < t1) t1 = c;
          if (t0 > t1) continue;
        }
        if (t0 > 0.02 && t0 < best) best = t0;
      }
      angles.push(+rel.toFixed(2));
      ranges.push(+best.toFixed(3));
    }
    return {
      level: st.level, x: +st.x.toFixed(3), z: +st.z.toFixed(3), yaw: +st.yaw.toFixed(4),
      fovDeg: fov, startDeg: +startDeg.toFixed(2), rays: n, maxRange: maxRange,
      angles, ranges,
    };
  };
  sim.supportYAt = supportYAt;
  sim.robotStart = { ...LENEO_START };
  sim.streetStart = { ...STREET_START };
  sim.foodBin = { ...FOOD_BIN };

  sim.trashInfo = () => ({
    state: trashState, done: trashDone, binned: !!(trashItem && trashItem.binned),
    held: !!(trashItem && trashItem.heldBy), x: trashItem ? +trashItem.group.position.x.toFixed(3) : null,
    y: trashItem ? +trashItem.group.position.y.toFixed(3) : null, z: trashItem ? +trashItem.group.position.z.toFixed(3) : null,
    level: trashItem ? trashItem.level : null, visible: trashItem ? trashItem.group.visible : false,
  });
  sim.liftInfo = () => ({
    phase: liftState.phase, dir: liftState.dir, level: liftState.level,
    open4: +liftState.open4.toFixed(3), open1: +liftState.open1.toFixed(3), cooldown: +liftState.cooldown.toFixed(2),
    fade: !!(document.getElementById('liftFade') && document.getElementById('liftFade').classList.contains('show')),
    car4: { x: 3.495, y: 9.0, z: 4.42 }, car1: { x: 3.495, y: 0, z: 4.42 },
  });
  // debug / staging helpers — jump the robot between floors and place it at will
  sim.setLevel = (level, x, z, yaw) => {
    const lv = level === 'street' ? 'street' : 'apt';
    liftState.phase = 'idle'; liftState.dir = null; liftState.t = 0; liftState.switched = false; liftState.cooldown = 0;
    liftState.needExit = false;
    robot.setLevel(lv, lv === 'street' ? homeStreet : homeApt);
    robot.setPose(x ?? 3.495, z ?? (lv === 'street' ? 6.7 : 5.08), yaw ?? (lv === 'street' ? 0 : Math.PI));
    liftState.level = lv;
    if (lv === 'street') { liftState.open4 = 0; liftState.open1 = 1; } else { liftState.open4 = 1; liftState.open1 = 0; }
    lift.setAptDoor(liftState.open4); lift.setGroundDoors(liftState.open1);
    // 第一视角 travels with the robot, so it needs no rescue when teleporting floors
    if (lv === 'street' && currentView === 'overview') setView('bins', { instant: true, force: true });
    if (lv === 'apt' && (currentView === 'bins')) setView('overview', { instant: true, force: true });
    updateHUD(0, true);
    return sim.state();
  };
  sim.setLid = (t) => { lidFood = t; if (outdoor && outdoor.setLid) outdoor.setLid('food', t); };

  sim.state = () => {
    refreshMission();
    refreshTrash();
    const rt = robot.telemetry();
    const st = robot.state;
    const aL = rt.arms.left;
    const at = aL;
    const holding = [];
    if (aL.holding) holding.push({ side: 'left', name: aL.holding });
    const toastEl = $('#toast');
    const fpvRig = sim.fpvRig();
    computeFpvTargets(tmpPos, tmpLook);
    const fpvWorld = { x: +tmpPos.x.toFixed(3), y: +tmpPos.y.toFixed(3), z: +tmpPos.z.toFixed(3) };
    const fpvLook = { x: +tmpLook.x.toFixed(3), y: +tmpLook.y.toFixed(3), z: +tmpLook.z.toFixed(3) };
    const tipW = robot.armWorldTip('left');
    return {
      view: currentView,
      mode: 'left', modeLabel: '单臂 · SINGLE ARM', device: 'left', singleArm: true,
      side: rt.side, activeArm: rt.side, selectedJoint: rt.selected, selectedJointName: rt.selectedJoint,
      selected: rt.selected, follow, inspect: rt.inspect, ppOpacity: rt.ppOpacity,
      mission: missionState, missionState: missionState,
      level: st.level, floor: st.level === 'street' ? '1F' : '4F',
      // NOTE: `lift` stays the private-lift state for legacy probes; the mast is `liftJoint`.
      lift: { phase: liftState.phase, dir: liftState.dir, open4: +liftState.open4.toFixed(3), open1: +liftState.open1.toFixed(3) },
      liftJoint: { pos: rt.lift, target: rt.liftTarget, min: LIFT_MIN, max: LIFT_MAX, mm: rt.liftMm, pct: rt.liftPct, rate: LIFT_RATE, step: LIFT_STEP },
      trash: trashState, trashDone, trashItem: sim.trashInfo(),
      robot: rt,
      arms: { left: aL },
      arm: at, armL: aL,
      joints: { ...rt.joints }, jointsDeg: [...rt.jointsDeg], targets: { ...rt.targets },
      tipLocal: { ...rt.tipLocal }, toolLocal: { ...rt.toolLocal }, gripper: rt.gripper,
      gripForceN: rt.gripForceN, gripResult: rt.gripResult, gripBroken: rt.gripBroken,
      tipWorld: { x: +tipW.x.toFixed(3), y: +tipW.y.toFixed(3), z: +tipW.z.toFixed(3) },
      holding: holding.map((h) => h.name),
      heldBy: { left: aL.holding },
      demo: demoSummary(),
      fpv: {
        ...fpvRig,
        world: fpvWorld, look: fpvLook,
        lookDistance: fpvRig.lookDistance, vfov: fpvRig.vfov, fov: fpvRig.vfov,
        heading: headingOf(st.yaw),
      },
      camera: {
        x: +camera.position.x.toFixed(3), y: +camera.position.y.toFixed(3), z: +camera.position.z.toFixed(3),
        fov: camera.fov,
        look: { x: +currentLook.x.toFixed(3), y: +currentLook.y.toFixed(3), z: +currentLook.z.toFixed(3) },
      },
      // v6.1 · arm camera inset (FPV picture-in-picture rendered into the canvas)
      pip: sim.armCamInfo(),
      render: { calls: renderer.info.render.calls, triangles: renderer.info.render.triangles },
      fps: fpsMeter.samples || Math.round(fpsMeter.ema || 0),
      memory: { geometries: renderer.info.memory.geometries, textures: renderer.info.memory.textures },
      keys: [...keys],
      toast: toastEl ? toastEl.textContent.trim() : '',
      toastVisible: toastEl ? toastEl.classList.contains('show') : false,
      loader: !!$('#loader'),
      cutaway: !!world.cutaway,
      tabs: $$('.arm-tab').filter((b) => b.classList.contains('is-active')).map((b) => b.dataset.side),
      captionVisible: !!$('#caption') && !$('#caption').classList.contains('is-hidden'),
      robotOnBar: (() => {
        if (!orangeItem || orangeItem.heldBy) return false;
        const p = orangeItem.group.position;
        return supportYAt(p.x, p.z).surface === 'bar' && !orangeItem.fall;
      })(),
    };
  };

  // Deterministic advance used by automated tests and for frame-rate-independent
  // debugging: runs the exact input/simulation/camera path without rendering.
  sim.stepSim = (seconds = 1, step = 1 / 60) => {
    const n = Math.max(1, Math.round(seconds / step));
    for (let i = 0; i < n; i++) simulate(step);
    updateHUD(0, true);
    return sim.state();
  };

  // virtual keyboard for tests: same effect as a real keydown/keyup
  sim.setKey = (code, down = true) => {
    if (down) {
      if (code === 'Escape') { emergencyStop(); return [...keys]; }
      if (code === 'Tab') { remindSingleArm(); return [...keys]; }
      halted = false;
      if (demo && demo.active) stopDemo('manual');
      if (/^Digit[1-6]$/.test(code)) { selectJoint(Number(code.slice(5)) - 1); return [...keys]; }
      if (FORCE_KEYS[code] !== undefined) {
        robot.clampGrip(FORCE_KEYS[code]);
        showToast(`夹爪闭合 · <em>${FORCE_KEYS[code]} N</em>`, 1300);
        updateHUD(0, true);
        return [...keys];
      }
      if (code === 'KeyH') { homeAll(); return [...keys]; }
      if (code === 'KeyV') { toggleFollow(); return [...keys]; }
      if (code === 'KeyC') { toggleTransparent(); return [...keys]; }
      if (code === 'KeyR') { robot.nudgeLift(+LIFT_STEP); keys.add(code); updateHUD(0, true); return [...keys]; }
      if (code === 'KeyF') { robot.nudgeLift(-LIFT_STEP); keys.add(code); updateHUD(0, true); return [...keys]; }
      keys.add(code);
    } else {
      keys.delete(code);
    }
    return [...keys];
  };
  sim.pressKey = (code) => sim.setKey(code, true);
  sim.releaseKey = (code) => sim.setKey(code, false);
  sim.clearKeys = () => { keys.clear(); return [...keys]; };

  // single-arm: values go to the left SO-101; an explicit 'right' is rejected (null, no change).
  sim.setArmPose = (side, values) => {
    const s = (side === undefined || side === null) ? robot.state.side : side;
    if (s !== 'left') return null;
    robot.setArmPose('left', values || {});
    return armSummary('left');
  };
  sim.teleport = (x, z, yaw) => { robot.setPose(x, z, yaw); updateHUD(0, true); return sim.state(); };
  sim.setPose = sim.teleport;
  sim.setLift = (v) => { robot.setLift(v); return robot.state.lift; };
  sim.setLiftTarget = (v) => { robot.setLiftTarget(v); return robot.state.liftTarget; };
  sim.release = (side) => robot.releaseHeld(side || robot.state.side);

  sim.toast = (html, ms) => showToast(html, ms);

  sim.startDemo = (task = 1) => startDemo(task);
  sim.stopDemo = (reason = 'api') => stopDemo(reason);
  sim.cancelDemo = (reason = 'api') => cancelDemo(reason);
  sim.resetWorld = resetWorld;
  sim.reset = resetWorld;
  Object.defineProperty(sim, 'demo', { get: demoSummary, configurable: true });

  // Synchronous fast-forward of the auto demo: runs the real simulate() loop (no render).
  sim.runTask = (task = 1) => {
    const ok = startDemo(task);
    if (!ok) {
      return { task, done: false, success: false, seconds: 0, phase: 'manual', message: 'TASK 02 is a manual task — auto demo only covers TASK 01', mission: sim.state().mission };
    }
    const step = 1 / 60;
    let t = 0;
    while (demo && demo.active && t < 180) { simulate(step); t += step; }
    updateHUD(0, true);
    const s = sim.state();
    return {
      task, done: !!(demo && demo.done), success: !!(demo && demo.success), seconds: +t.toFixed(2),
      phase: demo ? demo.phase : '', message: demo ? demo.message : '', mission: s.mission,
      heldBy: s.heldBy, orange: { x: +orangeItem.group.position.x.toFixed(3), y: +orangeItem.group.position.y.toFixed(3), z: +orangeItem.group.position.z.toFixed(3), surface: orangeItem.surface, restY: +orangeItem.restY.toFixed(3) },
    };
  };

  window.__SIM_READY__ = true;
  window.__SIM__.bootedAt = Date.now();
  window.dispatchEvent(new CustomEvent('sim-ready'));

  last = performance.now();
  requestAnimationFrame(frame);
  console.log('[HABITAT 04] ready', window.__SIM__.state().render);
}

/* ------------------------------------------------------------------ *
 *  Kick off after the loader paints once
 * ------------------------------------------------------------------ */

window.addEventListener('error', (e) => {
  if (!window.__SIM_READY__) loaderError(e.error || e.message);
});
window.addEventListener('unhandledrejection', (e) => {
  if (!window.__SIM_READY__) loaderError(e.reason);
});

requestAnimationFrame(() => {
  requestAnimationFrame(async () => {
    try {
      await init();
    } catch (err) {
      loaderError(err);
    }
  });
});
