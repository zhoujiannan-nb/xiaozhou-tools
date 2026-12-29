/**
 * src/physics.js — full-apartment collision + rigid-body layer
 *
 * Before the CPU light bake runs, every loose object in the nine interior rooms
 * is extracted into a semantic item:
 *   · existing groups (dining chairs, beds, soft cushions, ...) stay atomic;
 *   · loose meshes are clustered by contact / attachment (handles, legs, doors);
 *   · light objects become independent cannon-es rigid bodies, fixed furniture
 *     stays fixed but still gets a real 3D compound collision body;
 *   · large floor-standing movable objects also block the robot base (so the
 *     chassis cannot drive through a dining chair), while light items can be
 *     pushed by the robot's kinematic base body.
 *
 * The wrappers of movable items are handed to lightbake as ownRoots, so each
 * item is merged into a handful of batches but keeps its own transform.
 */
import * as THREE from 'three';
import * as CANNON from 'cannon-es';
import { semanticLabel } from './naming.js';

export const ROOM_NAMES = [
  'Living', 'Dining', 'Kitchen', 'MasterBedroom', 'Bedroom1', 'Bedroom2',
  'Entry', 'MasterBath', 'GuestBath',
];

const ROOM_INFO = {
  Living: { zh: '客厅', en: 'living room', code: 'LIV' },
  Dining: { zh: '餐厅', en: 'dining room', code: 'DIN' },
  Kitchen: { zh: '厨房', en: 'kitchen', code: 'KIT' },
  MasterBedroom: { zh: '主卧', en: 'master bedroom', code: 'MBR' },
  Bedroom1: { zh: '次卧', en: 'bedroom 1', code: 'BR1' },
  Bedroom2: { zh: '客卧', en: 'bedroom 2', code: 'BR2' },
  Entry: { zh: '玄关', en: 'entry', code: 'ENT' },
  MasterBath: { zh: '主卫', en: 'master bath', code: 'MBA' },
  GuestBath: { zh: '客卫', en: 'guest bath', code: 'GBA' },
};

const GROUP_DYNAMIC = 1;
const GROUP_KINEMATIC = 2;
const GROUP_STATIC = 4;
const GROUP_CHAIR = 8;

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const f2 = (n) => Math.round(n * 100) / 100;

/* ------------------------------------------------------------------ */
/*  geometry helpers                                                    */
/* ------------------------------------------------------------------ */

function boxFromObject(obj, invApt) {
  const wb = new THREE.Box3().setFromObject(obj);
  if (!wb || wb.isEmpty()) return null;
  const b = wb.clone().applyMatrix4(invApt);
  if (!Number.isFinite(b.min.x) || !Number.isFinite(b.max.x)) return null;
  return b;
}
function boxSize(b) { return { x: b.max.x - b.min.x, y: b.max.y - b.min.y, z: b.max.z - b.min.z }; }
function boxVol(b) { const s = boxSize(b); return s.x * s.y * s.z; }
function footArea(b) { const s = boxSize(b); return s.x * s.z; }
function unionBox(list) {
  const b = new THREE.Box3();
  for (const o of list) b.expandByPoint(o.min).expandByPoint(o.max);
  return b;
}
function gapAxis(aMin, aMax, bMin, bMax) {
  if (aMax < bMin) return bMin - aMax;
  if (bMax < aMin) return aMin - bMax;
  return 0;
}
function overlapAxis(aMin, aMax, bMin, bMax) {
  return Math.max(0, Math.min(aMax, bMax) - Math.max(aMin, bMin));
}
function overlapBox(a, b) {
  const x = overlapAxis(a.min.x, a.max.x, b.min.x, b.max.x);
  const y = overlapAxis(a.min.y, a.max.y, b.min.y, b.max.y);
  const z = overlapAxis(a.min.z, a.max.z, b.min.z, b.max.z);
  return { x, y, z, volume: x * y * z };
}

/* ------------------------------------------------------------------ */
/*  clustering                                                          */
/* ------------------------------------------------------------------ */

function isDecal(box) {
  const s = boxSize(box);
  // painted rug / runner / contact shadow: a thin, large decal lying on the floor
  return s.y < 0.03 && Math.max(s.x, s.z) > 0.42 && box.min.y < 0.1;
}

function shouldMerge(a, b) {
  // super-loose early reject (handles are ~0.02-0.03 m off the door)
  const gx = gapAxis(a.box.min.x, a.box.max.x, b.box.min.x, b.box.max.x);
  const gy = gapAxis(a.box.min.y, a.box.max.y, b.box.min.y, b.box.max.y);
  const gz = gapAxis(a.box.min.z, a.box.max.z, b.box.min.z, b.box.max.z);
  if (gx > 0.04 || gy > 0.04 || gz > 0.04) return false;

  const va = a.volume, vb = b.volume;
  const small = va <= vb ? a : b;
  const large = va <= vb ? b : a;
  const ratio = large.volume / Math.max(small.volume, 1e-9);
  const sa = a.size, sb = b.size;
  const ox = overlapAxis(a.box.min.x, a.box.max.x, b.box.min.x, b.box.max.x);
  const oy = overlapAxis(a.box.min.y, a.box.max.y, b.box.min.y, b.box.max.y);
  const oz = overlapAxis(a.box.min.z, a.box.max.z, b.box.min.z, b.box.max.z);

  // --- vertical stack: one is on top of the other --------------------
  const aAboveB = a.box.min.y >= b.box.max.y - 0.015;
  const bAboveA = b.box.min.y >= a.box.max.y - 0.015;
  if (aAboveB || bAboveA) {
    const upper = aAboveB ? a : b;
    const lower = aAboveB ? b : a;
    // horizontal proximity required
    if (Math.max(gx, gz) > 0.035) return false;
    // a small loose object merely sitting on a big surface (cup on table,
    // book on console, cushion on sofa/bed) stays a separate item — except
    // when the lower piece is a thin little base / foot / lid, which is a
    // structural part of the upper object (e.g. a stemmed glass base).
    const lowerCx = (lower.box.min.x + lower.box.max.x) * 0.5;
    const lowerCz = (lower.box.min.z + lower.box.max.z) * 0.5;
    const baseUnderUpper = lowerCx > upper.box.min.x && lowerCx < upper.box.max.x &&
      lowerCz > upper.box.min.z && lowerCz < upper.box.max.z;
    const lowerIsSmallBase = lower.size.y < 0.03 && footArea(lower.box) < 0.012 && baseUnderUpper;
    if (lowerIsSmallBase) return true;
    // Two loose things resting on the same surface (bowl and charger plate
    // both sit at table height) are siblings, not a stack — even if their
    // AABBs interpenetrate slightly. Without this, a place setting can swallow
    // a nearby bowl.
    if (a.looseSupported && b.looseSupported && Math.abs(a.box.min.y - b.box.min.y) < 0.03) return false;
    // A wide, flat thing (charger plate, tray, table top) only "owns" parts
    // that actually sit over its middle; a glass bowl hovering over the edge
    // of a charger is a separate object, not a stack on it.
    if (lower.size.y < 0.04 && footArea(lower.box) > 0.01) {
      const ucx = (upper.box.min.x + upper.box.max.x) * 0.5;
      const ucz = (upper.box.min.z + upper.box.max.z) * 0.5;
      const overMiddle = ucx > lower.box.min.x && ucx < lower.box.max.x &&
        ucz > lower.box.min.z && ucz < lower.box.max.z;
      if (!overMiddle) return false;
    }
    if (!lowerIsSmallBase && footArea(upper.box) < 0.35 * footArea(lower.box) && upper.volume < 0.45 * lower.volume) return false;
    // otherwise it is a structural stack: table top + legs, lamp parts, lids
    return true;
  }

  // --- no vertical separation: same-level contact / attachment -------
  if (Math.max(gx, gz) > 0.035) return false;
  // A small object that is visibly resting on a much larger support (cup on
  // worktop, tray on table, book on console) is a loose item, not a handle
  // or structural bracket glued to the nearby wall/cabinet. Never merge it
  // sideways into that background structure.
  if (a.looseSupported || b.looseSupported) return false;

  // small side attachment (cabinet handle / knob / hinge / TV bezel)
  if (ratio >= 3.0 && oy > 0.35 * Math.min(sa.y, sb.y)) {
    const otherOverlap = gx > 0.004 ? oz : ox;
    const otherMin = gx > 0.004 ? Math.min(sa.z, sb.z) : Math.min(sa.x, sb.x);
    if (otherOverlap > 0.35 * otherMin) return true;
  }

  // deeply interpenetrating pieces (door inset into carcass, machine parts)
  const inter = overlapBox(a.box, b.box);
  const minVol = Math.min(va, vb);
  if (inter.volume > 0.22 * minVol) return true;

  // two similarly sized items merely touching (adjacent jars/cups/books)
  return false;
}

function buildAtom(obj, room, invApt, isGroup) {
  const meshes = [];
  obj.traverse((o) => {
    if (!o.isMesh) return;
    if (o.userData && o.userData.physicsIgnore) return;
    meshes.push(o);
  });
  if (!meshes.length) return null;
  const box = boxFromObject(obj, invApt);
  if (!box) return null;
  if (isDecal(box)) return null;
  const meshBoxes = [];
  for (const m of meshes) {
    const mb = boxFromObject(m, invApt);
    if (mb) meshBoxes.push(mb);
  }
  if (!meshBoxes.length) return null;
  const size = boxSize(box);
  return {
    obj, room, isGroup, box, meshBoxes, meshes, size, volume: size.x * size.y * size.z,
    kind: obj.userData && obj.userData.itemKind || null,
    name: obj.userData && obj.userData.itemName || null,
    nameEn: obj.userData && obj.userData.itemNameEn || null,
    aliases: (obj.userData && obj.userData.aliases) || [],
  };
}

/* ------------------------------------------------------------------ */
/*  semantic labels                                                     */
/* ------------------------------------------------------------------ */

function labelFromHint(cluster) {
  for (const a of cluster.atoms) {
    if (a.name) return { name: a.name, nameEn: a.nameEn || a.name, aliases: a.aliases || [] };
  }
  return null;
}

function heuristicLabel(cluster) {
  const room = cluster.room;
  const { x, y, z } = { x: cluster.size.x, y: cluster.size.y, z: cluster.size.z };
  const horizontal = Math.max(x, z);
  const vertical = y;
  const minY = cluster.box.min.y;
  const maxY = cluster.box.max.y;
  if (room === 'Dining' && cluster.isGroup && vertical > 0.78 && vertical < 1.0 && horizontal < 0.7) {
    return { name: '餐椅', nameEn: 'Dining chair', category: 'chair', aliases: ['餐椅', '椅子', '餐桌椅', 'chair', 'dining chair'] };
  }
  if (room === 'Dining' && minY > 0.68 && minY < 0.85 && maxY > 0.9) {
    return { name: '餐桌花瓶', nameEn: 'Table vase', category: 'vase', aliases: ['花瓶', '花', 'vase', 'flowers'] };
  }
  if (minY > 0.68 && minY < 0.9 && vertical > 0.28 && vertical < 0.75 && horizontal < 0.38) {
    return { name: '台灯', nameEn: 'Table lamp', category: 'lamp', aliases: ['台灯', '灯', 'lamp', 'light'] };
  }
  if (vertical < 0.11 && horizontal > 0.11 && vertical < 0.55 * horizontal) {
    return { name: '书本', nameEn: 'Book', category: 'book', aliases: ['书', '书本', '书籍', 'book', 'books'] };
  }
  if (room === 'Kitchen' && vertical > 0.2 && horizontal < 0.28) {
    return { name: '厨房瓶罐', nameEn: 'Kitchen bottle / jar', category: 'bottle', aliases: ['瓶', '瓶子', '罐', '罐子', '瓶罐', 'bottle', 'jar', 'canister'] };
  }
  if (vertical > 0.12 && vertical < 0.32 && horizontal < 0.16) {
    return { name: '瓶罐', nameEn: 'Bottle / jar', category: 'bottle', aliases: ['瓶', '瓶子', '罐', '罐子', '杯', '杯子', 'bottle', 'jar', 'cup', 'can'] };
  }
  if (vertical < 0.1 && horizontal < 0.2) {
    return { name: '小摆件', nameEn: 'Small ornament', category: 'small', aliases: ['摆件', '小物', '装饰', 'ornament', 'decor'] };
  }
  const cat = categoryForRoom(room, cluster);
  return { name: cat.name, nameEn: cat.en, category: cat.key, aliases: cat.aliases };
}

function categoryForRoom(room, cluster) {
  const minY = cluster.box.min.y;
  const maxY = cluster.box.max.y;
  const h = cluster.size.y;
  switch (room) {
    case 'Living':
      if (minY > 0.66) return { key: 'livingDecor', name: '客厅摆件', en: 'Living room ornament', aliases: ['摆件', '装饰', '客厅摆件', 'ornament', 'decor'] };
      if (maxY < 1.0) return { key: 'livingItem', name: '客厅小物', en: 'Living room item', aliases: ['客厅小物', '小物', 'item'] };
      return { key: 'livingItem', name: '客厅落地摆件', en: 'Living room floor item', aliases: ['落地摆件', '摆件', 'floor item', 'decor'] };
    case 'Dining':
      if (minY > 0.66) return { key: 'diningDecor', name: '餐桌摆件', en: 'Dining table item', aliases: ['摆件', '餐具', '餐桌摆件', 'tableware', 'decor'] };
      if (maxY < 1.0) return { key: 'diningItem', name: '餐厅小物', en: 'Dining item', aliases: ['小物', '餐厅小物', 'item'] };
      return { key: 'diningItem', name: '餐厅落地摆件', en: 'Dining floor item', aliases: ['摆件', '落地摆件', 'decor'] };
    case 'Kitchen':
      if (h > 0.3) return { key: 'kitchenTall', name: '厨房用具', en: 'Kitchen utensil', aliases: ['厨房用品', '厨具', '用具', 'utensil', 'kitchenware'] };
      return { key: 'kitchenSmall', name: '厨房小物', en: 'Kitchen item', aliases: ['厨房用品', '厨房小物', '厨具', 'kitchenware', 'utensil'] };
    case 'MasterBedroom':
    case 'Bedroom1':
    case 'Bedroom2':
      if (h > 0.28) return { key: 'bedroomLamp', name: '卧室灯具', en: 'Bedroom lamp', aliases: ['灯', '台灯', '落地灯', 'lamp'] };
      if (minY > 0.55) return { key: 'bedroomDecor', name: '卧室摆件', en: 'Bedroom ornament', aliases: ['摆件', '装饰', 'ornament', 'decor'] };
      return { key: 'bedroomItem', name: '卧室小物', en: 'Bedroom item', aliases: ['卧室小物', '小物', 'item'] };
    case 'Entry':
      return { key: 'entryItem', name: '玄关小物', en: 'Entry item', aliases: ['玄关小物', '小物', 'item'] };
    default:
      return { key: 'bathItem', name: '浴室用品', en: 'Bathroom item', aliases: ['浴室用品', '洗漱用品', 'bathroom item'] };
  }
}

function uniqueName(base, used) {
  const cur = used.get(base) || 0;
  used.set(base, cur + 1);
  if (cur === 0) return base;
  const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
  return base + ' ' + (letters[cur] || ('#' + (cur + 1)));
}

/* ------------------------------------------------------------------ */
/*  main factory                                                        */
/* ------------------------------------------------------------------ */

export function createPhysics({ apt, world, robot, scene, onLog = () => {} }) {
  const FLOOR = apt.position.y || 9;
  apt.updateMatrixWorld(true);
  const invApt = new THREE.Matrix4().copy(apt.matrixWorld).invert();

  const interior = apt.getObjectByName('Interior');
  const shell = apt.getObjectByName('Shell');
  if (!interior) throw new Error('createPhysics: Interior group not found');

  /* ---------------- 1. extract atoms per room ---------------- */
  const atomsByRoom = {};
  for (const room of ROOM_NAMES) {
    const rg = interior.getObjectByName(room);
    if (!rg) continue;
    const atoms = [];
    for (const obj of rg.children) {
      if (obj.isLight) continue;
      if (obj.userData && obj.userData.physicsIgnore) continue;
      const isGroup = !!obj.isGroup;
      const a = buildAtom(obj, room, invApt, isGroup);
      if (a) atoms.push(a);
    }
    atomsByRoom[room] = atoms;
  }

  /* Shell walls / window frames / sills are not items, but they do provide
   * support surfaces (window sills, ledges, door frames). */
  const shellBoxes = [];
  if (shell) {
    for (const m of shell.children) {
      if (!m.isMesh) continue;
      const b = boxFromObject(m, invApt);
      if (b) shellBoxes.push(b);
    }
  }

  // Mark small atoms that rest on a much bigger surface in the same room.
  for (const room of ROOM_NAMES) {
    const atoms = atomsByRoom[room] || [];
    for (const a of atoms) {
      a.looseSupported = false;
      if (a.box.min.y < 0.07) continue;
      const area = footArea(a.box);
      const bottom = a.box.min.y;
      const testBoxes = (boxes) => {
        for (const sb of boxes) {
          if (sb.max.y < bottom - 0.025 || sb.max.y > bottom + 0.03) continue;
          const ox = overlapAxis(a.box.min.x, a.box.max.x, sb.min.x, sb.max.x);
          const oz = overlapAxis(a.box.min.z, a.box.max.z, sb.min.z, sb.max.z);
          if (ox <= 0 || oz <= 0) continue;
          const sbArea = (sb.max.x - sb.min.x) * (sb.max.z - sb.min.z);
          if (sbArea > 2.5 * Math.max(area, 1e-5) && ox * oz > 0.4 * area) { a.looseSupported = true; return; }
        }
      };
      testBoxes(shellBoxes);
      if (a.looseSupported) continue;
      for (const other of atoms) {
        if (other === a) continue;
        testBoxes(other.meshBoxes);
        if (a.looseSupported) break;
      }
    }
  }

  /* ---------------- 2. cluster atoms ---------------- */
  const clusters = [];
  const roomUsedNames = new Map();
  for (const room of ROOM_NAMES) {
    const atoms = atomsByRoom[room] || [];
    const n = atoms.length;
    const parent = Array.from({ length: n }, (_, i) => i);
    const find = (i) => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
    const union = (i, j) => { const a = find(i), b = find(j); if (a !== b) parent[b] = a; };
    for (let i = 0; i < n; i++) {
      if (atoms[i].isGroup) continue;
      for (let j = i + 1; j < n; j++) {
        if (atoms[j].isGroup) continue;
        if (shouldMerge(atoms[i], atoms[j])) union(i, j);
      }
    }
    const groups = new Map();
    for (let i = 0; i < n; i++) {
      const r = find(i);
      if (!groups.has(r)) groups.set(r, []);
      groups.get(r).push(atoms[i]);
    }
    const used = new Map();
    for (const [root, list] of groups) {
      const subBoxes = [];
      for (const a of list) for (const mb of a.meshBoxes) subBoxes.push(mb);
      const box = unionBox(subBoxes);
      const size = boxSize(box);
      const volume = size.x * size.y * size.z;
      const isGroup = list.some((a) => a.isGroup);
      const cluster = {
        room, atoms: list, subBoxes, box, size, volume, isGroup,
        kind: list.find((a) => a.kind) ? list.find((a) => a.kind).kind : null,
        hint: labelFromHint({ atoms: list }),
      };
      clusters.push(cluster);
    }
  }

  /* ---------------- 3. static / dynamic classification ---------------- */
  // support surfaces from Shell (sills, ledges, window frames) + every item's mesh boxes
  const allSubBoxes = [];
  for (const c of clusters) for (const b of c.subBoxes) allSubBoxes.push(b);
  function isSupported(c) {
    if (c.box.min.y < 0.07) return true;
    const bottom = c.box.min.y;
    const area = footArea(c.box);
    const tryList = (boxes) => {
      for (const sb of boxes) {
        if (sb.max.y < bottom - 0.05 || sb.max.y > bottom + 0.065) continue;
        const ox = overlapAxis(c.box.min.x, c.box.max.x, sb.min.x, sb.max.x);
        const oz = overlapAxis(c.box.min.z, c.box.max.z, sb.min.z, sb.max.z);
        if (ox <= 0 || oz <= 0) continue;
        const sbArea = (sb.max.x - sb.min.x) * (sb.max.z - sb.min.z);
        if (ox * oz > 0.18 * Math.max(0.0001, Math.min(area, sbArea))) return true;
      }
      return false;
    };
    // same-cluster meshes are part of the same object, so ignore them by index
    for (const other of clusters) {
      if (other === c) continue;
      if (tryList(other.subBoxes)) return true;
    }
    if (tryList(shellBoxes)) return true;
    return false;
  }

  for (const c of clusters) {
    let staticReason = null;
    // Built-in kitchen sink / tap: these are plumbing fixtures, not loose
    // tabletop items. Leaving the basin sheets and gooseneck tap as free
    // rigid bodies makes the sink fall apart when anything wakes it and lets
    // the arm "pick up" the sink.
    {
      const cx = (c.box.min.x + c.box.max.x) * 0.5;
      const cy = (c.box.min.y + c.box.max.y) * 0.5;
      const cz = (c.box.min.z + c.box.max.z) * 0.5;
      // Narrow box around the basin itself: the soap tray / sponges at x≈4.975
      // sit beside the sink and must stay loose washable items.
      const inSink = c.room === 'Kitchen' && cx > 4.25 && cx < 4.93 && cz > -3.36 && cz < -2.92;
      const sinkPart = inSink && cy > 0.86 && cy < 1.02 && c.size.y < 0.08;
      const tap = inSink && cx > 4.55 && cx < 4.9 && cz < -2.98 && cy > 1.0 && c.size.y > 0.18;
      if (sinkPart || tap) staticReason = 'built-in fixture';
    }
    if (!staticReason && c.volume > 0.23) staticReason = 'large furniture';
    else if ((c.room === 'MasterBath' || c.room === 'GuestBath') && c.isGroup && c.volume > 0.12) staticReason = 'bath fixture';
    else if (c.kind === 'diningChair') staticReason = null;
    else if (!isSupported(c)) staticReason = 'wall / ceiling mounted';
    // thin floor decals / rugs / wall panels, even if the source mesh is a large slab
    if (!staticReason && c.size.y < 0.055 && Math.max(c.size.x, c.size.z) > 0.5 && c.box.min.y < 0.12) staticReason = 'floor decal';
    if (!staticReason && Math.min(c.size.x, c.size.y, c.size.z) < 0.035 && Math.max(c.size.x, c.size.y, c.size.z) > 0.7) staticReason = 'panel / curtain';
    // items perched high above the robot's reach are kept fixed to avoid floating knobs/handles
    if (!staticReason && c.box.min.y > 1.55) staticReason = 'high shelving';
    // enormous wall-like clusters (curtains, full trim runs) are fixed
    if (Math.max(c.size.x, c.size.y, c.size.z) > 2.2) staticReason = 'structure';
    if (c.volume < 0.000002) staticReason = 'too small';
    c.static = !!staticReason;
    c.staticReason = staticReason;
  }

  /* ---------------- 4. labels ---------------- */
  // sort per room deterministically (by x, then z) before numbering
  const byRoom = new Map(ROOM_NAMES.map((r) => [r, []]));
  for (const c of clusters) byRoom.get(c.room).push(c);
  for (const room of ROOM_NAMES) {
    const list = byRoom.get(room).sort((a, b) => (a.box.min.x - b.box.min.x) || (a.box.min.z - b.box.min.z));
    let idx = 0;
    for (const c of list) {
      idx++;
      // Semantic naming (src/naming.js): matched by kind, then room anchor
      // (position + size + sub-box count), then tableware geometry, then a
      // room-aware fallback. The legacy heuristic is kept only as a last
      // resort if semanticLabel ever returns nothing.
      const sem = semanticLabel(c);
      let lab = sem && sem.name ? sem : (c.hint || heuristicLabel(c));
      if (c.kind === 'diningChair') lab = { ...lab, category: lab.category || 'chair' };
      const roomInfo = ROOM_INFO[room];
      const baseName = lab.name;
      c.name = uniqueName(baseName, roomUsedNames);
      c.nameEn = (lab.nameEn || lab.name) + (c.name !== baseName ? ' ' + c.name.slice(baseName.length).trim() : '');
      c.category = lab.category || lab.key || 'item';
      const extra = [];
      if (c.category === 'chair') extra.push('餐椅', '椅子', 'chair');
      if (c.category === 'lamp') extra.push('台灯', '灯', 'lamp');
      if (c.category === 'book') extra.push('书', '书本', 'book');
      if (c.category === 'vase') extra.push('花瓶', '花', 'vase', 'flowers');
      if (c.category === 'bottle') extra.push('瓶', '瓶子', '罐', '杯子', 'bottle', 'jar', 'cup');
      if (c.category === 'cushion') extra.push('抱枕', '靠垫', '枕头', 'cushion', 'pillow');
      c.aliases = [...new Set([c.name, c.nameEn, baseName, lab.nameEn, roomInfo.zh, roomInfo.en, ...(lab.aliases || []), ...(c.hint ? c.hint.aliases || [] : []), ...extra].filter(Boolean))];
      c.id = `${roomInfo.code}-${String(idx).padStart(2, '0')}`;
      c.movable = !c.static;
      c._roomIndex = idx;
    }
  }

  // stable global ordering: room order then room index
  const items = [];
  for (const room of ROOM_NAMES) items.push(...byRoom.get(room));
  const itemByObject = new Map();
  for (const c of clusters) for (const a of c.atoms) itemByObject.set(a.obj, c);

  /* ---------------- 5. create dynamic wrappers (before light bake) ---------------- */
  const ownRoots = [];
  const dynItems = [];
  const statItems = [];
  for (const c of clusters) {
    const center = c.box.getCenter(new THREE.Vector3());
    c.center = center;
    c.initialPos = { x: center.x, y: center.y, z: center.z };
    c.radius = clamp(0.5 * Math.max(c.size.x, c.size.z), 0.025, 0.5);
    c.halfH = c.size.y * 0.5;
    c.mass = clamp(c.volume * 35, 0.035, 30);
    c.graspable = c.movable && c.mass <= 9.0 && Math.max(c.size.x, c.size.y, c.size.z) <= 1.05 && Math.max(c.size.x, c.size.y, c.size.z) >= 0.035;
    c.pushable = c.movable && c.mass < 1.8;
    c.blob = null;
    c.heldBy = null;
    c.fall = null;
    c.disposed = false;
    c.level = 'apt';
    c.surface = 'floor';
    c.physicsItem = true;
    c.initialQuat = { x: 0, y: 0, z: 0, w: 1 };
    if (c.movable) {
      const wrapper = new THREE.Group();
      wrapper.name = `PhysItem_${c.id}`;
      wrapper.userData.physicsItemId = c.id;
      wrapper.position.copy(center);
      apt.add(wrapper);
      apt.updateMatrixWorld(true);
      for (const a of c.atoms) {
        wrapper.attach(a.obj);
      }
      wrapper.updateMatrixWorld(true);
      c.wrapper = wrapper;
      // Alias so the existing manipulator (attachItem / releaseHeld / telemetry)
      // can hold a physics item exactly like a classic pickable.
      c.group = wrapper;
      ownRoots.push(wrapper);
      dynItems.push(c);
    } else {
      c.wrapper = null;
      statItems.push(c);
    }
  }

  /* ---------------- 6. Cannon world ---------------- */
  const CWorld = new CANNON.World({ gravity: new CANNON.Vec3(0, -9.82, 0) });
  CWorld.allowSleep = true;
  CWorld.broadphase = new CANNON.SAPBroadphase(CWorld);
  CWorld.solver.iterations = 8;
  CWorld.solver.tolerance = 0.001;
  CWorld.defaultContactMaterial.friction = 0.55;
  CWorld.defaultContactMaterial.restitution = 0.02;
  CWorld.defaultContactMaterial.contactEquationStiffness = 1e7;
  CWorld.defaultContactMaterial.contactEquationRelaxation = 4;
  try { if (CWorld.solver && CWorld.solver.splitImpulse !== undefined) CWorld.solver.splitImpulse = false; } catch (e) { /* */ }

  function addBoxShapes(body, boxes, center, maxShapes = 0) {
    let list = boxes;
    if (maxShapes > 0 && list.length > maxShapes) {
      const u = unionBox(list);
      list = [u];
    }
    let added = 0;
    for (const b of list) {
      const sx = b.max.x - b.min.x, sy = b.max.y - b.min.y, sz = b.max.z - b.min.z;
      if (sx < 0.004 || sy < 0.004 || sz < 0.004) continue;
      const off = new CANNON.Vec3(
        (b.min.x + b.max.x) * 0.5 - center.x,
        (b.min.y + b.max.y) * 0.5 - center.y,
        (b.min.z + b.max.z) * 0.5 - center.z,
      );
      body.addShape(new CANNON.Box(new CANNON.Vec3(sx * 0.5, sy * 0.5, sz * 0.5)), off);
      added++;
    }
    return added;
  }

  function makeStaticBox(box, name, group = GROUP_STATIC) {
    const body = new CANNON.Body({ mass: 0, type: CANNON.Body.STATIC });
    body.userData = { kind: 'staticBox', name };
    const c = box.getCenter(new THREE.Vector3());
    body.position.set(c.x, c.y, c.z);
    body.addShape(new CANNON.Box(new CANNON.Vec3((box.max.x - box.min.x) / 2, (box.max.y - box.min.y) / 2, (box.max.z - box.min.z) / 2)));
    body.collisionFilterGroup = group;
    body.collisionFilterMask = GROUP_DYNAMIC | GROUP_CHAIR;
    CWorld.addBody(body);
    return body;
  }

  // floor
  {
    const body = new CANNON.Body({ mass: 0, type: CANNON.Body.STATIC });
    body.userData = { kind: 'floor' };
    body.position.set(0, -0.1, 0);
    body.addShape(new CANNON.Box(new CANNON.Vec3(18, 0.1, 18)));
    body.collisionFilterGroup = GROUP_STATIC;
    body.collisionFilterMask = GROUP_DYNAMIC | GROUP_CHAIR;
    CWorld.addBody(body);
  }
  // Shell walls / window frames / sills: one static body per mesh AABB
  for (let i = 0; i < shellBoxes.length; i++) makeStaticBox(shellBoxes[i], 'shell_' + i);
  // Static furniture / fixtures: accurate compound bodies from mesh AABBs
  for (const c of statItems) {
    // Flat floor decals / bath mats are visual only: giving them a collision
    // box makes anything resting on them (or picked up from them) pop upward.
    if (c.staticReason === 'floor decal') { c.body = null; continue; }
    const body = new CANNON.Body({ mass: 0, type: CANNON.Body.STATIC });
    body.userData = { kind: 'staticItem', id: c.id, name: c.name };
    body.position.set(c.center.x, c.center.y, c.center.z);
    // 160 is enough for the 95-piece kitchen run; collapsing a big static
    // cluster to one union box would turn the whole counter into a solid
    // block and make every cup on it explode when woken.
    addBoxShapes(body, c.subBoxes, c.center, 160);
    body.collisionFilterGroup = GROUP_STATIC;
    // The dining table body overlaps the tucked-in chairs by design; chairs
    // are in GROUP_CHAIR, so the table only collides with loose items.
    const isDiningTable = c.room === 'Dining' && c.size.x > 0.7 && c.size.z > 1.8;
    body.collisionFilterMask = isDiningTable ? GROUP_DYNAMIC : (GROUP_DYNAMIC | GROUP_CHAIR);
    CWorld.addBody(body);
    c.body = body;
  }
  /* Some chairs / props were modelled tucked under a table; their mesh AABBs
   * start inside the (round) pedestal or table top. Letting Cannon resolve
   * that huge initial penetration would launch the item out of the room.
   * Drop only the individual collision pieces that deeply penetrate fixed
   * furniture from the item's body; keep the rest (legs, backrest, ...).
   * Visuals are untouched. */
  const furnitureBoxes = [];
  for (const c of statItems) for (const sb of c.subBoxes) furnitureBoxes.push({ min: sb.min, max: sb.max, id: c.id });
  function trimStaticOverlaps(c) {
    if (!c.subBoxes || c.subBoxes.length < 2) return;
    const drop = new Set();
    let droppedVol = 0, totalVol = 0;
    for (let i = 0; i < c.subBoxes.length; i++) {
      const s = c.subBoxes[i];
      const v = Math.max(1e-9, (s.max.x - s.min.x) * (s.max.y - s.min.y) * (s.max.z - s.min.z));
      totalVol += v;
      for (const g of furnitureBoxes) {
        const ox = Math.min(s.max.x, g.max.x) - Math.max(s.min.x, g.min.x);
        const oy = Math.min(s.max.y, g.max.y) - Math.max(s.min.y, g.min.y);
        const oz = Math.min(s.max.z, g.max.z) - Math.max(s.min.z, g.min.z);
        if (ox > 0.012 && oy > 0.012 && oz > 0.012) {
          // Absolute overlap volume: small surface touches are harmless, while
          // a chair seat / backrest sunk into a table pedestal is not.
          if (ox * oy * oz > 0.0012) { drop.add(i); droppedVol += v; break; }
        }
      }
    }
    if (!drop.size || drop.size === c.subBoxes.length) return;
    if (droppedVol / Math.max(totalVol, 1e-9) > 0.92) return;
    c.bodyBoxes = c.subBoxes.filter((_, i) => !drop.has(i));
    c.trimmedShapes = [...drop];
  }
  for (const c of dynItems) trimStaticOverlaps(c);
  // Dynamic rigid bodies for loose items
  for (const c of dynItems) {
    const body = new CANNON.Body({
      mass: c.mass,
      type: CANNON.Body.DYNAMIC,
      linearDamping: 0.12,
      angularDamping: 0.38,
      allowSleep: true,
      sleepSpeedLimit: 0.1,
      sleepTimeLimit: 0.45,
    });
    body.userData = { kind: 'item', id: c.id, name: c.name };
    body.position.set(c.center.x, c.center.y, c.center.z);
    const nShapes = addBoxShapes(body, c.bodyBoxes || c.subBoxes, c.center, 24);
    if (!nShapes) addBoxShapes(body, [c.box], c.center, 0);
    // Dining chairs sit tucked under the table, so their modelled AABBs
    // overlap the pedestal/table top. Put chairs in their own collision group
    // and keep the table body from colliding with them: otherwise any tiny
    // wake-up lets Cannon resolve the modelled overlap and launches the chair
    // (and anything touching it). Chairs still collide with the floor, walls,
    // each other and every other loose item.
    const isChair = c.kind === 'diningChair';
    body.collisionFilterGroup = isChair ? GROUP_CHAIR : GROUP_DYNAMIC;
    body.collisionFilterMask = GROUP_DYNAMIC | GROUP_KINEMATIC | GROUP_STATIC | GROUP_CHAIR;
    // Tall potted plants are one compound group with a long, leafy top. A
    // free-rotating tall compound tips over from any tiny nudge; keep it
    // upright (still movable / pushable, just cannot topple) so it does not
    // fall across the floor when the robot brushes past.
    if (c.isGroup && c.size.y > 1.2) {
      body.fixedRotation = true;
      body.angularDamping = 0.9;
    }
    body.updateMassProperties();
    CWorld.addBody(body);
    c.body = body;
    body.sleep();
  }

  // Robot base kinematic body
  const baseBody = new CANNON.Body({ mass: 0, type: CANNON.Body.KINEMATIC });
  baseBody.userData = { kind: 'robotBase' };
  baseBody.addShape(new CANNON.Sphere(0.33), new CANNON.Vec3(0, 0, 0));
  baseBody.position.set(robot.state.x, 0.33, robot.state.z);
  baseBody.collisionFilterGroup = GROUP_KINEMATIC;
  // Chairs are in their own group (so they do not explode against the dining
  // table); the base still physically collides with them, which prevents the
  // chassis from passing through a chair that has been dragged away from its
  // 2-D nav collider.
  baseBody.collisionFilterMask = GROUP_DYNAMIC | GROUP_CHAIR;
  CWorld.addBody(baseBody);

  /* ---------------- 7. base blockers for heavy loose objects ---------------- */
  // Light objects are pushed by the kinematic base sphere. Bigger ones (dining
  // chairs, nightstands, floor lamps/plants) become 2D obstacles for blocked(),
  // so the chassis stops instead of clipping through them.
  for (const c of dynItems) {
    const floorish = c.box.min.y < 0.38 && c.size.y > 0.22;
    const heavy = c.mass >= 1.8;
    // Tall plants stay pushable by the kinematic base sphere instead of
    // becoming immovable blockers (they no longer topple, see above).
    const tallPlant = c.isGroup && c.size.y > 1.2;
    if (floorish && heavy && !tallPlant) {
      const col = {
        x: (c.box.min.x + c.box.max.x) / 2,
        z: (c.box.min.z + c.box.max.z) / 2,
        hw: c.size.x / 2 + 0.015,
        hd: c.size.z / 2 + 0.015,
        itemId: c.id,
      };
      world.colliders.push(col);
      c._blockerCol = col;
      c._blockerHome = { x: col.x, z: col.z };
      c.baseBlocker = true;
    }
  }
  // Static clusters get base footprints too, but a multi-part architectural
  // group (e.g. the whole kitchen cabinet run, 72 sub-boxes) must NEVER become
  // one fat AABB: that sealed the entire kitchen off. Add floor-level pieces
  // individually, and skip anything the scene's own colliders already cover
  // (interior.js already has accurate colliders for sofa/table/beds/cabinets).
  const coversFootprint = (x, z, hw, hd) => {
    const area = Math.max(1e-6, hw * hd * 4);
    for (const e of world.colliders) {
      const ox = Math.min(x + hw, e.x + e.hw) - Math.max(x - hw, e.x - e.hw);
      const oz = Math.min(z + hd, e.z + e.hd) - Math.max(z - hd, e.z - e.hd);
      if (ox > 0 && oz > 0 && (ox * oz) / area > 0.5) return true;
    }
    return false;
  };
  for (const c of statItems) {
    if (!(c.box.min.y < 0.75 && c.box.max.y > 0.12)) continue;
    if (c.size.x > 3.5 || c.size.z > 3.5) continue;
    // Wall-mounted shelves / mirrors / curtains / thin panels and floor mats
    // must never become 2D base obstacles: a thin panel across a doorway
    // (e.g. a bedroom rug modelled upright, or a wall shelf) would seal the
    // whole room off for the chassis. Only real floor-standing furniture
    // footprints are added here; interior.js already owns the main furniture
    // colliders.
    if (c.staticReason === 'panel / curtain' || c.staticReason === 'wall / ceiling mounted' ||
        c.staticReason === 'floor decal' || c.staticReason === 'high shelving') continue;
    if (Math.min(c.size.x, c.size.z) < 0.08) continue;
    const parts = [];
    if (c.subBoxes.length >= 4) {
      for (const sb of c.subBoxes) {
        if (!(sb.min.y < 0.75 && sb.max.y > 0.12)) continue;
        const sx = sb.max.x - sb.min.x, sz = sb.max.z - sb.min.z;
        if (sx < 0.05 || sz < 0.05) continue;
        parts.push({ x: (sb.min.x + sb.max.x) / 2, z: (sb.min.z + sb.max.z) / 2, hw: sx / 2 + 0.005, hd: sz / 2 + 0.005 });
      }
    }
    if (!parts.length) {
      parts.push({ x: (c.box.min.x + c.box.max.x) / 2, z: (c.box.min.z + c.box.max.z) / 2, hw: c.size.x / 2 + 0.01, hd: c.size.z / 2 + 0.01 });
    }
    for (const p of parts) {
      if (coversFootprint(p.x, p.z, p.hw, p.hd)) continue;
      world.colliders.push({ x: p.x, z: p.z, hw: p.hw, hd: p.hd, itemId: c.id });
    }
  }

  /* ---------------- 8. guard data ---------------- */
  // static boxes used to stop arm / carried-object penetration
  const guardBoxes = [];
  for (const b of shellBoxes) guardBoxes.push({ min: b.min, max: b.max, itemId: 'shell' });
  // Use each fixed item's individual mesh boxes rather than one fat cluster
  // AABB: a media console with a local TV-stand bump must not block the whole
  // room in front of it. This keeps the arm guard accurate when reaching.
  for (const c of statItems) {
    if (c.staticReason === 'floor decal') continue;
    const isDiningTable = c.room === 'Dining' && c.size.x > 0.7 && c.size.z > 1.8;
    for (const sb of c.subBoxes) guardBoxes.push({ min: sb.min, max: sb.max, itemId: c.id, isDiningTable });
  }
  // chunk for faster reject
  const armSegments = [
    // Slim proxy radii: the links are slender, and the gripper/tool must be
    // allowed to come down to a tabletop or floor to actually pick/place.
    ['left_shoulder_link', 'left_upper_arm_link', 0.062],
    ['left_upper_arm_link', 'left_lower_arm_link', 0.055],
    ['left_lower_arm_link', 'left_wrist_link', 0.048],
    ['left_wrist_link', 'left_gripper_link', 0.04],
    ['left_gripper_link', 'left_tool0', 0.028],
    ['left_tool0', 'left_gripper_frame_link', 0.022],
  ];
  const _wp = new THREE.Vector3();
  const _wp2 = new THREE.Vector3();
  const _mq = new THREE.Quaternion();
  const _m4 = new THREE.Matrix4();
  const _v3 = new THREE.Vector3();
  const _box = new THREE.Box3();

  function pointInGuardBox(x, y, z, r) {
    if (y < r * 0.75) return { x: 0, y: 1, z: 0 };
    for (let i = 0; i < guardBoxes.length; i++) {
      const b = guardBoxes[i];
      if (x > b.min.x - r && x < b.max.x + r &&
          y > b.min.y - r && y < b.max.y + r &&
          z > b.min.z - r && z < b.max.z + r) return { x: 0, y: 1, z: 0 };
    }
    return null;
  }

  function armCollides() {
    if (robot.state.level !== 'apt') return false;
    const root = robot.root;
    root.updateMatrixWorld(true);
    for (const [aName, bName, rad] of armSegments) {
      const a = robot.linkGroups[aName], b = robot.linkGroups[bName];
      if (!a || !b) continue;
      a.getWorldPosition(_wp); b.getWorldPosition(_wp2);
      for (const t of [0, 0.34, 0.67, 1]) {
        _v3.lerpVectors(_wp, _wp2, t);
        _v3.y -= FLOOR;
        if (pointInGuardBox(_v3.x, _v3.y, _v3.z, rad)) return true;
      }
    }
    return false;
  }

  function debugArmHit() {
    const root = robot.root;
    root.updateMatrixWorld(true);
    for (const [aName, bName, rad] of armSegments) {
      const a = robot.linkGroups[aName], b = robot.linkGroups[bName];
      if (!a || !b) continue;
      a.getWorldPosition(_wp); b.getWorldPosition(_wp2);
      for (const t of [0, 0.34, 0.67, 1]) {
        _v3.lerpVectors(_wp, _wp2, t);
        _v3.y -= FLOOR;
        for (let i = 0; i < guardBoxes.length; i++) {
          const g = guardBoxes[i];
          if (_v3.x > g.min.x - rad && _v3.x < g.max.x + rad &&
              _v3.y > g.min.y - rad && _v3.y < g.max.y + rad &&
              _v3.z > g.min.z - rad && _v3.z < g.max.z + rad) {
            return {
              seg: aName + '>' + bName, t, rad,
              pt: { x: +_v3.x.toFixed(3), y: +_v3.y.toFixed(3), z: +_v3.z.toFixed(3) },
              box: { min: g.min.toArray().map((v) => +v.toFixed(2)), max: g.max.toArray().map((v) => +v.toFixed(2)) },
              item: g.itemId || g.name || (g.item ? g.item.id : null) || 'shell',
            };
          }
        }
      }
    }
    return null;
  }

  function heldCollides() {
    if (robot.state.level !== 'apt') return false;
    const a = robot.arms.left;
    const it = a && a.holding;
    if (!it || !it.physicsItem || !it.wrapper) return false;
    const wrapper = it.wrapper;
    wrapper.updateWorldMatrix(true, false);
    // matrix from wrapper-local (initial apt-local frame) into current apt frame
    _m4.multiplyMatrices(invApt, wrapper.matrixWorld);
    _box.makeEmpty();
    for (const sb of it.subBoxes || []) {
      const cx = (sb.min.x + sb.max.x) * 0.5 - it.center.x;
      const cy = (sb.min.y + sb.max.y) * 0.5 - it.center.y;
      const cz = (sb.min.z + sb.max.z) * 0.5 - it.center.z;
      const hx = (sb.max.x - sb.min.x) * 0.5, hy = (sb.max.y - sb.min.y) * 0.5, hz = (sb.max.z - sb.min.z) * 0.5;
      for (const sx of [-1, 1]) for (const sy of [-1, 1]) for (const sz of [-1, 1]) {
        _v3.set(cx + sx * hx, cy + sy * hy, cz + sz * hz).applyMatrix4(_m4);
        _box.expandByPoint(_v3);
      }
    }
    if (_box.isEmpty()) return false;
    const aabb = { min: { x: fx3(_box.min.x), y: fx3(_box.min.y), z: fx3(_box.min.z) }, max: { x: fx3(_box.max.x), y: fx3(_box.max.y), z: fx3(_box.max.z) } };
    if (_box.min.y < -0.012) { lastHeldDetail = { item: it.name, why: 'belowFloor', aabb }; return true; }
    const b = _box;
    // A dining chair is modelled tucked under the table: its backrest overlaps
    // the tabletop box by design. Once the chair itself is picked up, ignore
    // the dining table in the carried-object guard so it can be lifted and
    // carried away; every other static surface still guards it.
    const skipTable = it.kind === 'diningChair';
    for (const g of guardBoxes) {
      if (skipTable && g.isDiningTable) continue;
      // 18 mm AABB tolerance: a rotated carried box's AABB over-estimates its
      // footprint (e.g. the 35 cm art book resting against the TV-wall trim
      // overlaps it by ~17 mm only in the conservative AABB). Anything deeper
      // than that is still rejected, so the gripper/hold cannot pass through
      // walls, table tops or shelves.
      if (b.max.x > g.min.x + 0.018 && b.min.x < g.max.x - 0.018 &&
          b.max.y > g.min.y + 0.012 && b.min.y < g.max.y - 0.012 &&
          b.max.z > g.min.z + 0.018 && b.min.z < g.max.z - 0.018) {
        lastHeldDetail = {
          item: it.name, hit: g.itemId, aabb,
          box: { min: { x: fx3(g.min.x), y: fx3(g.min.y), z: fx3(g.min.z) }, max: { x: fx3(g.max.x), y: fx3(g.max.y), z: fx3(g.max.z) } },
        };
        return true;
      }
    }
    return false;
  }

  /* ---------------- 9. robot snapshots / events ---------------- */
  let heldBody = null;
  let heldItem = null;
  let guardBlocks = 0;
  let guardEnabled = true;
  let lastBlockReason = '';
  let lastGuardDetail = null;
  let lastHeldDetail = null;
  const fx3 = (v) => +Number(v).toFixed(3);
  let stepCount = 0;
  let steppedTime = 0;
  const prevBase = { x: robot.state.x, z: robot.state.z, yaw: robot.state.yaw };

  function snapshotRobot() {
    const a = robot.arms.left;
    return {
      x: robot.state.x, z: robot.state.z, yaw: robot.state.yaw,
      speed: robot.state.speed, yawRate: robot.state.yawRate, brake: robot.state.brake,
      lift: robot.state.lift, liftTarget: robot.state.liftTarget,
      joints: { ...a.joints }, targets: { ...a.targets },
      holding: a.holding,
    };
  }
  function restoreRobot(snap) {
    robot.setPose(snap.x, snap.z, snap.yaw);
    robot.state.speed = snap.speed; robot.state.yawRate = snap.yawRate; robot.state.brake = snap.brake;
    robot.state.lift = snap.lift; robot.state.liftTarget = snap.liftTarget;
    const a = robot.arms.left;
    Object.assign(a.joints, snap.joints);
    Object.assign(a.targets, snap.targets);
    if (robot.applyJoints) robot.applyJoints();
    robot.root.updateMatrixWorld(true);
  }

  function holdKinematicBody(it) {
    if (heldBody) { try { CWorld.removeBody(heldBody); } catch (e) { /* */ } heldBody = null; }
    if (!it || !it.physicsItem || !it.wrapper) { heldItem = null; return; }
    const body = new CANNON.Body({ mass: 0, type: CANNON.Body.KINEMATIC });
    body.userData = { kind: 'heldItem', id: it.id, name: it.name };
    addBoxShapes(body, it.subBoxes, it.center, 24);
    body.collisionFilterGroup = GROUP_KINEMATIC;
    body.collisionFilterMask = GROUP_DYNAMIC | GROUP_CHAIR;
    body.position.set(it.wrapper.position.x, it.wrapper.position.y, it.wrapper.position.z);
    CWorld.addBody(body);
    heldBody = body;
    heldItem = it;
  }

  function onGrab(payload) {
    const it = payload && payload.item;
    if (!it || !it.physicsItem || !it.wrapper) return;
    if (payload.level && payload.level !== 'apt') return;
    if (it.body) {
      it.body.velocity.setZero(); it.body.angularVelocity.setZero();
      try { CWorld.removeBody(it.body); } catch (e) { /* */ }
    }
    it.heldBy = payload.side || 'left';
    it.fall = null;
    holdKinematicBody(it);
  }

  function onRelease(payload) {
    const it = payload && payload.item;
    if (!it || !it.physicsItem || !it.wrapper) return;
    if (heldItem === it) holdKinematicBody(null);
    it.heldBy = null;
    it.fall = null;
    it.surface = 'floor';
    if (payload.level && payload.level !== 'apt') return; // carrying to the street: handled by the robot scene
    // wrapper was re-attached to apt by releaseHeld(); take its current pose
    it.wrapper.updateMatrixWorld(true);
    const p = it.wrapper.position, q = it.wrapper.quaternion;
    if (!it.body) {
      // body was removed from world; reuse
    }
    it.body.position.set(p.x, Math.max(0.02, p.y), p.z);
    it.body.quaternion.set(q.x, q.y, q.z, q.w);
    it.body.velocity.setZero(); it.body.angularVelocity.setZero();
    try { CWorld.addBody(it.body); } catch (e) { /* already in world */ }
    it.body.wakeUp();
    it.initialQuat = { ...it.initialQuat };
  }

  function reset() {
    if (heldItem) holdKinematicBody(null);
    for (const c of dynItems) {
      if (c.wrapper.parent !== apt) apt.attach(c.wrapper);
      c.wrapper.position.set(c.initialPos.x, c.initialPos.y, c.initialPos.z);
      c.wrapper.quaternion.set(0, 0, 0, 1);
      c.heldBy = null; c.fall = null; c.disposed = false; c.surface = 'floor'; c.level = 'apt';
      if (c.body) {
        try { if (c.body.world) CWorld.removeBody(c.body); } catch (e) { /* */ }
        c.body.position.set(c.initialPos.x, c.initialPos.y, c.initialPos.z);
        c.body.quaternion.set(0, 0, 0, 1);
        c.body.velocity.setZero(); c.body.angularVelocity.setZero();
        CWorld.addBody(c.body);
        c.body.sleep();
      }
      c.wrapper.updateMatrixWorld(true);
    }
    prevBase.x = robot.state.x; prevBase.z = robot.state.z; prevBase.yaw = robot.state.yaw;
    for (const c of dynItems) {
      if (!c._blockerCol) continue;
      c._blockerCol.disabled = false;
      c._blockerCol.x = c._blockerHome.x;
      c._blockerCol.z = c._blockerHome.z;
    }
    if (robot.state.level === 'apt') {
      baseBody.type = CANNON.Body.KINEMATIC;
      baseBody.position.set(robot.state.x, 0.33, robot.state.z);
      baseBody.velocity.setZero();
    } else {
      baseBody.position.set(0, -100, 0);
    }
    guardBlocks = 0;
    lastBlockReason = '';
  }

  /* ---------------- 10. per-frame update ---------------- */
  function afterRobot(snap, dt, opts = {}) {
    const dtc = clamp(Number(dt) || 0.0166667, 0.0001, 0.05);
    const a = robot.arms.left;
    const heldChanged = snap && (a.holding !== snap.holding);
    // collision guard: arm links, or a carried object, against fixed world
    if (snap && !heldChanged && !opts.noGuard && guardEnabled) {
      let bad = false, reason = '';
      if (armCollides()) { bad = true; reason = 'arm'; }
      else if (heldCollides()) { bad = true; reason = 'held'; }
      if (bad) {
        lastGuardDetail = reason === 'arm' ? debugArmHit() : { kind: 'held', item: a.holding && a.holding.name, detail: lastHeldDetail };
        restoreRobot(snap);
        // Stop at contact instead of latching: discard the blocked motion's
        // targets (hold the current pose/collision boundary) so H, E, reverse
        // joint keys and base driving stay effective. Restoring the old targets
        // here kept the servo pushing into the table every frame, which froze
        // the whole robot (H, E and A/D were all undone by the guard).
        for (const jn of Object.keys(a.joints)) a.targets[jn] = a.joints[jn];
        robot.state.liftTarget = robot.state.lift;
        guardBlocks++;
        lastBlockReason = reason;
      }
    } else if (snap && heldChanged) {
      // re-establish snapshot's holding state? the robot already did the grab/release
    }

    const onApt = robot.state.level === 'apt';
    // base kinematic body follows the robot pose
    if (onApt) {
      const st = robot.state;
      const invDt = 1 / dtc;
      baseBody.position.set(st.x, 0.33, st.z);
      baseBody.velocity.set((st.x - prevBase.x) * invDt, 0, (st.z - prevBase.z) * invDt);
      let dyaw = st.yaw - prevBase.yaw;
      while (dyaw > Math.PI) dyaw -= Math.PI * 2;
      while (dyaw < -Math.PI) dyaw += Math.PI * 2;
      baseBody.angularVelocity.set(0, dyaw * invDt, 0);
      baseBody.quaternion.setFromAxisAngle(new CANNON.Vec3(0, 1, 0), st.yaw);
      prevBase.x = st.x; prevBase.z = st.z; prevBase.yaw = st.yaw;
    } else {
      baseBody.position.set(0, -100, 0);
      baseBody.velocity.setZero();
    }

    // held item kinematic body follows the gripper
    if (onApt) {
      const hit = a.holding && a.holding.physicsItem ? a.holding : null;
      if (hit && hit.wrapper) {
        if (!heldBody || heldItem !== hit) holdKinematicBody(hit);
        hit.wrapper.updateWorldMatrix(true, false);
        _m4.multiplyMatrices(invApt, hit.wrapper.matrixWorld);
        const p = new THREE.Vector3().setFromMatrixPosition(_m4);
        if (heldBody) {
          const dt2 = Math.max(1e-4, dtc);
          heldBody.velocity.set((p.x - heldBody.position.x) / dt2, (p.y - heldBody.position.y) / dt2, (p.z - heldBody.position.z) / dt2);
          heldBody.position.set(p.x, p.y, p.z);
          _mq.setFromRotationMatrix(_m4);
          heldBody.quaternion.set(_mq.x, _mq.y, _mq.z, _mq.w);
        }
      } else if (heldBody) {
        holdKinematicBody(null);
      }
    } else if (heldBody) {
      heldBody.position.set(0, -100, 0);
      heldBody.velocity.setZero();
    }

    // Cannon's kinematic base does not reliably wake a SLEEPING dynamic body
    // when its sphere overlaps it, so the chassis can glide straight through
    // a sleeping cushion / bottle. Wake any sleeping item that the moving base
    // sphere is about to touch, just before stepping the world. The distance
    // test uses the item's horizontal bounding radius and ignores items above
    // the base sphere (tabletops / shelves), so cushions on the sofa and the
    // carefully placed table setting stay asleep until actually reached.
    if (onApt) {
      const bvx = baseBody.velocity.x, bvz = baseBody.velocity.z;
      if (bvx * bvx + bvz * bvz > 0.0004) {
        const bx = baseBody.position.x, bz = baseBody.position.z;
        for (const c of dynItems) {
          const b = c.body;
          if (!b || b.sleepState !== CANNON.Body.SLEEPING || c.heldBy) continue;
          const bottom = b.position.y - c.halfH, top = b.position.y + c.halfH;
          if (bottom > 0.68 || top < 0.02) continue;
          const rr = 0.35 + c.radius;
          const dx = b.position.x - bx, dz = b.position.z - bz;
          if (dx * dx + dz * dz <= rr * rr) b.wakeUp();
        }
      }
    }

    CWorld.step(1 / 60, dtc, 4);
    stepCount++;
    steppedTime += dtc;

    // sync visuals from physics
    for (const c of dynItems) {
      if (c.heldBy || !c.body || !c.wrapper) continue;
      if (c.wrapper.parent !== apt) {
        // e.g. a body that returned from a kinematic hand — keep it in apt space
        if (c.wrapper.parent && c.wrapper.parent !== apt) apt.attach(c.wrapper);
      }
      const p = c.body.position, q = c.body.quaternion;
      if (!Number.isFinite(p.x) || p.y < -2 || Math.abs(p.x) > 20 || Math.abs(p.z) > 20) {
        // escaped the world (should never happen): restore
        c.body.position.set(c.initialPos.x, c.initialPos.y, c.initialPos.z);
        c.body.quaternion.set(0, 0, 0, 1);
        c.body.velocity.setZero(); c.body.angularVelocity.setZero();
        c.body.sleep();
      }
      c.wrapper.position.set(c.body.position.x, c.body.position.y, c.body.position.z);
      c.wrapper.quaternion.set(c.body.quaternion.x, c.body.quaternion.y, c.body.quaternion.z, c.body.quaternion.w);
      c.surface = 'physics';
    }
    // Keep movable base-blocker footprint colliders attached to their objects:
    // chairs / nightstands that get pushed, carried or dropped elsewhere must
    // not leave an invisible collider at the old place or be walked through at
    // the new one. While an item is held, its footprint collider is disabled.
    for (const c of dynItems) {
      const col = c._blockerCol;
      if (!col) continue;
      if (c.heldBy) { col.disabled = true; continue; }
      col.disabled = false;
      const p = c.body ? c.body.position : (c.wrapper ? c.wrapper.position : c.center);
      col.x = p.x; col.z = p.z;
    }
  }

  /* ---------------- 11. query / debug API ---------------- */
  const norm = (s) => String(s || '').toLowerCase().replace(/[\s_\-·,，。.!！?？]/g, '');
  function searchItems(query, opts = {}) {
    const q = norm(query);
    if (!q) return [];
    const includeStatic = opts.includeStatic !== false;
    const scored = [];
    for (const c of items) {
      if (!includeStatic && !c.movable) continue;
      let score = 0;
      const fields = [c.name, c.nameEn, ...c.aliases];
      for (const f of fields) {
        const nf = norm(f);
        if (!nf) continue;
        if (nf === q) score = Math.max(score, 100);
        else if (nf.includes(q)) score = Math.max(score, 75 + Math.min(15, q.length / Math.max(1, nf.length) * 15));
        else if (q.includes(nf) && nf.length >= 2) score = Math.max(score, 55 + nf.length);
      }
      if (score <= 0) continue;
      if (c.movable) score += 8;
      const roomInfo = ROOM_INFO[c.room];
      if (q.includes(norm(roomInfo.zh)) || q.includes(norm(roomInfo.en))) {
        if (c.name.includes(roomInfo.zh) || c.aliases.some((a) => norm(a) === norm(roomInfo.zh) || norm(a) === norm(roomInfo.en))) score += 12;
      }
      scored.push({ item: c, score });
    }
    scored.sort((a, b) => b.score - a.score || (a.item.movable === b.item.movable ? 0 : (a.item.movable ? -1 : 1)));
    return scored.map((s) => s.item);
  }
  function findItem(query) { const r = searchItems(query, { includeStatic: false }); return r[0] || searchItems(query, { includeStatic: true })[0] || null; }
  function nearestItem(x, z, opts = {}) {
    const filter = opts.filter || (() => true);
    let best = null, bestD = Infinity;
    for (const c of items) {
      if (!filter(c)) continue;
      const dx = c.center.x - x, dz = c.center.z - z;
      const d = dx * dx + dz * dz;
      if (d < bestD) { bestD = d; best = c; }
    }
    return best;
  }
  function catalog(filter) {
    return items.filter((c) => !filter || filter(c)).map((c) => ({
      id: c.id, name: c.name, nameEn: c.nameEn, room: c.room, roomZh: ROOM_INFO[c.room].zh,
      category: c.category, aliases: c.aliases, movable: c.movable, graspable: c.graspable,
      staticReason: c.staticReason, mass: f2(c.mass), size: { x: f2(c.size.x), y: f2(c.size.y), z: f2(c.size.z) },
      center: { x: f2(c.center.x), y: f2(c.center.y), z: f2(c.center.z) },
      baseBlocker: !!c.baseBlocker, heldBy: c.heldBy, meshCount: c.subBoxes.length,
      kind: c.kind || c.category,
    }));
  }
  function stats() {
    const rooms = {};
    for (const r of ROOM_NAMES) {
      rooms[r] = { movable: 0, fixed: 0, graspable: 0 };
      for (const c of items) if (c.room === r) { if (c.movable) rooms[r].movable++; else rooms[r].fixed++; if (c.graspable) rooms[r].graspable++; }
    }
    return {
      rooms,
      totalItems: items.length, movable: dynItems.length, fixed: statItems.length,
      graspable: items.filter((c) => c.graspable).length,
      cannonBodies: CWorld.bodies.length, guardBoxes: guardBoxes.length,
      guardBlocks, lastBlockReason, stepCount, steppedTime: f2(steppedTime),
      ownRoots: ownRoots.length, baseBlockers: items.filter((c) => c.baseBlocker).length,
    };
  }

  function teleportItem(itemOrName, x, y, z, quat) {
    const c = typeof itemOrName === 'string' ? findItem(itemOrName) : itemOrName;
    if (!c || !c.movable || !c.body) return null;
    if (c.heldBy) return null;
    c.body.position.set(x, y, z);
    if (quat) c.body.quaternion.set(quat.x, quat.y, quat.z, quat.w);
    else c.body.quaternion.set(0, 0, 0, 1);
    c.body.velocity.setZero(); c.body.angularVelocity.setZero();
    c.body.wakeUp();
    return { id: c.id, name: c.name };
  }

  // Dry-run an arm pose at a given robot stand without touching the live
  // simulation: returns the arm-guard hit (if any) and the resulting anchor
  // position. Used by the fetch engine to reject table-grazing poses before
  // driving there. State is restored exactly.
  function probePose(q5, lift, x, z, yaw) {
    const st = robot.state;
    const a = robot.arms.left;
    if (!a || !a.anchor) return null;
    const old = { x: st.x, z: st.z, yaw: st.yaw, lift: st.lift, liftTarget: st.liftTarget };
    const oldJ = { ...a.joints }, oldT = { ...a.targets };
    let hit = null, anchor = null;
    try {
      robot.setPose(x, z, yaw);
      robot.setLift(lift);
      robot.setArmPose('left', [...q5, 1.5]);
      robot.applyJoints();
      robot.root.updateMatrixWorld(true);
      hit = armCollides() ? debugArmHit() : null;
      const v = a.anchor.getWorldPosition(new THREE.Vector3());
      anchor = { x: fx3(v.x), y: fx3(v.y - FLOOR), z: fx3(v.z) };
    } finally {
      robot.setPose(old.x, old.z, old.yaw);
      robot.setLift(old.lift);
      robot.setLiftTarget(old.liftTarget);
      for (const jn of Object.keys(oldJ)) { a.joints[jn] = oldJ[jn]; a.targets[jn] = oldT[jn]; }
      robot.applyJoints();
      robot.root.updateMatrixWorld(true);
    }
    return { hit, anchor };
  }

  const physics = {
    CWorld, CANNON, THREE,
    items, dynItems, statItems, ownRoots,
    guardBoxes, shellBoxes,
    baseBody,
    onGrab, onRelease, snapshotRobot, afterRobot, reset,
    searchItems, findItem, nearestItem, catalog, stats, teleportItem,
    get heldItem() { return heldItem; },
    get guardBlocks() { return guardBlocks; },
    get lastBlockReason() { return lastBlockReason; },
    get lastGuardDetail() { return lastGuardDetail; },
    setGuardEnabled(v) { guardEnabled = !!v; return guardEnabled; },
    debugGuard() { return { arm: armCollides() ? debugArmHit() : null, held: heldCollides(), heldDetail: lastHeldDetail }; },
    probePose,
    robot,
    itemByObject,
    ROOM_INFO,
    get colliders() { return world.colliders; },
  };

  onLog(`physics: ${items.length} items (${dynItems.length} movable / ${statItems.length} fixed), ${items.filter((c) => c.graspable).length} graspable, ${shellBoxes.length} shell boxes, ${world.colliders.length} base colliders`);
  return physics;
}
