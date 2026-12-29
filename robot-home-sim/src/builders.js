import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

export const FLOOR_Y = 9.0;      // fourth floor slab: three 3m storeys below
export const WALL_H = 2.82;
export const EYE_Y = 1.62;

/* ------------------------------------------------------------------ *
 *  Palette & materials
 * ------------------------------------------------------------------ */

export function makeMaterials(T) {
  const std = (color, roughness = 0.7, metalness = 0, extra = {}) =>
    new THREE.MeshStandardMaterial({ color, roughness, metalness, ...extra });
  const phys = (opts) => new THREE.MeshPhysicalMaterial(opts);

  const M = {};
  // calibrated albedos: walls are a warm-white (not cream), accents carry the colour
  M.wall = new THREE.MeshStandardMaterial({ map: T.plaster, color: 0xe8e0d2, roughness: 0.94 });
  M.wallWarm = new THREE.MeshStandardMaterial({ map: T.plaster, color: 0xe7e3dc, roughness: 0.94 });
  M.wallGreen = new THREE.MeshStandardMaterial({ map: T.plaster, color: 0x7c877e, roughness: 0.92 });
  M.ceiling = new THREE.MeshStandardMaterial({ color: 0xf6f1e8, roughness: 0.96 });
  M.trim = std(0x2b2a28, 0.46, 0.25);
  M.baseboard = std(0xe3e1dc, 0.7, 0.02);

  M.floorWood = new THREE.MeshPhysicalMaterial({
    map: T.woodFloor, color: 0xffffff, roughness: 0.33, metalness: 0.0,
    clearcoat: 0.38, clearcoatRoughness: 0.24, envMapIntensity: 1.0,
  });
  // v4 · real-home finishes: honed grey marble tile floor (living / dining),
  // smoked luxury-stone slab (TV wall), calacatta (tables), oat leather (sofa).
  M.floorMarble = new THREE.MeshPhysicalMaterial({
    map: T.marbleFloor, color: 0xb6b0a4, roughness: 0.32, metalness: 0.0,
    clearcoat: 0.38, clearcoatRoughness: 0.24, envMapIntensity: 1.0,
  });
  M.smokedSlab = new THREE.MeshPhysicalMaterial({
    map: T.smokedSlab, color: 0xffffff, roughness: 0.26, metalness: 0.0,
    clearcoat: 0.55, clearcoatRoughness: 0.16, envMapIntensity: 1.3,
  });
  M.calacatta = new THREE.MeshPhysicalMaterial({
    map: T.calacatta, color: 0xffffff, roughness: 0.18, metalness: 0.0,
    clearcoat: 0.70, clearcoatRoughness: 0.12, envMapIntensity: 1.25,
  });
  M.sofaLeather = new THREE.MeshStandardMaterial({ map: T.leatherOat, color: 0xdfd5c2, roughness: 0.52 });
  M.taupeFabric = new THREE.MeshStandardMaterial({ map: T.fabricCream, color: 0xc6bcac, roughness: 0.93 });
  M.sheepskin = new THREE.MeshStandardMaterial({ map: T.fabricCream, color: 0xf4efe6, roughness: 1.0 });
  M.flutedDark = new THREE.MeshStandardMaterial({ map: T.flutedWood, color: 0x8a837a, roughness: 0.48 });
  M.bronze = new THREE.MeshStandardMaterial({ color: 0x7a6a58, roughness: 0.36, metalness: 0.78, envMapIntensity: 1.1 });
  M.bronzeDark = new THREE.MeshStandardMaterial({ color: 0x4b4036, roughness: 0.40, metalness: 0.72, envMapIntensity: 1.0 });
  M.bronzeSoft = new THREE.MeshStandardMaterial({ color: 0x6e6152, roughness: 0.50, metalness: 0.55, envMapIntensity: 0.9 });
  M.drumBronze = new THREE.MeshStandardMaterial({ color: 0x5c4b3c, roughness: 0.46, metalness: 0.32 });
  M.counterDark = new THREE.MeshStandardMaterial({ color: 0x1d1c1b, roughness: 0.26, metalness: 0.12 });
  M.splashDark = new THREE.MeshStandardMaterial({ color: 0x1b1a19, roughness: 0.32, metalness: 0.18 });
  M.stone = new THREE.MeshStandardMaterial({ map: T.stoneTile, color: 0xfafaf8, roughness: 0.46 });
  M.bathStone = new THREE.MeshStandardMaterial({ map: T.bathTile, color: 0xfbfbfa, roughness: 0.40 });
  M.marble = new THREE.MeshPhysicalMaterial({
    map: T.marble, color: 0xffffff, roughness: 0.16, metalness: 0.0,
    clearcoat: 0.72, clearcoatRoughness: 0.10, envMapIntensity: 1.25,
  });
  M.marbleMatte = new THREE.MeshStandardMaterial({ map: T.marble, color: 0xf2f0ec, roughness: 0.48 });

  M.frame = std(0x17191b, 0.30, 0.75);
  M.steel = std(0xb9babc, 0.26, 0.90);
  M.chrome = std(0xe4e6e8, 0.10, 1.0);
  M.brass = new THREE.MeshStandardMaterial({ color: 0xc9a469, roughness: 0.26, metalness: 0.9, envMapIntensity: 1.3 });
  M.brassDark = new THREE.MeshStandardMaterial({ color: 0x9a7a48, roughness: 0.34, metalness: 0.86 });
  M.black = std(0x17181a, 0.42, 0.5);
  M.blackMatte = std(0x1c1d1f, 0.85, 0.05);

  M.walnut = new THREE.MeshPhysicalMaterial({
    map: T.woodDark, color: 0xffffff, roughness: 0.42, clearcoat: 0.24, clearcoatRoughness: 0.40, envMapIntensity: 0.7,
  });
  M.oak = new THREE.MeshPhysicalMaterial({
    map: T.woodOak, color: 0xffffff, roughness: 0.46, clearcoat: 0.16, clearcoatRoughness: 0.36, envMapIntensity: 0.65,
  });
  M.fluted = new THREE.MeshStandardMaterial({ map: T.flutedWood, color: 0xf5efe8, roughness: 0.5 });
  // v4 · kitchen is a deep coffee / charcoal-brown scheme (photo: dark lower cabinets,
  // black stone worktop + splash, pale warm-grey uppers)
  M.cabinet = std(0x3a312b, 0.52, 0.04);
  M.cabinetCream = std(0xd8d2c6, 0.62, 0.02);
  M.wardrobe = std(0xdcd8cf, 0.57, 0.02);
  M.cabinetEdge = std(0x28221d, 0.48, 0.06);

  M.sofa = new THREE.MeshStandardMaterial({ map: T.fabricCream, color: 0xffffff, roughness: 0.96 });
  M.sofaOlive = new THREE.MeshStandardMaterial({ map: T.fabricOlive, color: 0xffffff, roughness: 0.96 });
  M.fabricCharcoal = new THREE.MeshStandardMaterial({ map: T.fabricCharcoal, color: 0xffffff, roughness: 0.95 });
  M.fabricRust = new THREE.MeshStandardMaterial({ map: T.fabricRust, color: 0xffffff, roughness: 0.94 });
  M.linen = new THREE.MeshStandardMaterial({ map: T.fabricLinen, color: 0xfbfbfa, roughness: 0.96 });
  M.bedding = new THREE.MeshStandardMaterial({ map: T.fabricLinen, color: 0xfcfcfb, roughness: 0.98 });
  M.duvet = new THREE.MeshStandardMaterial({ color: 0xf1efeb, roughness: 0.98 });
  M.pillow = new THREE.MeshStandardMaterial({ map: T.fabricLinen, color: 0xffffff, roughness: 0.98 });
  M.leather = new THREE.MeshStandardMaterial({ map: T.leather, color: 0xe6d0bc, roughness: 0.50 });
  M.rugLiving = new THREE.MeshStandardMaterial({ map: T.rugLiving, color: 0xfdfcf9, roughness: 0.96 });
  M.rugBedroom = new THREE.MeshStandardMaterial({ map: T.rugBedroom, color: 0xfcfcfb, roughness: 0.98 });
  M.rugRunner = new THREE.MeshStandardMaterial({ map: T.rugRunner, color: 0xfbf8f3, roughness: 0.98 });
  M.carpet = new THREE.MeshStandardMaterial({ map: T.carpet, color: 0xcfcac0, roughness: 1 });

  M.glass = new THREE.MeshPhysicalMaterial({
    color: 0xd4e2e7, roughness: 0.03, metalness: 0.0, transparent: true, opacity: 0.15,
    clearcoat: 1.0, clearcoatRoughness: 0.03, envMapIntensity: 1.9,
    side: THREE.DoubleSide, depthWrite: false,
  });
  // Coloured (ruby) stemware for the dining-table wine glasses. The previous clear glass
  // was nearly invisible against the white table in camera frames; colour makes the real
  // target distinguishable from the brass candlesticks without any marker or highlighting.
  M.glassWine = new THREE.MeshPhysicalMaterial({
    color: 0x9c1c33, roughness: 0.10, metalness: 0.10, transparent: false,
    clearcoat: 1.0, clearcoatRoughness: 0.05, envMapIntensity: 1.7,
    side: THREE.DoubleSide,
  });
  M.glassDark = new THREE.MeshPhysicalMaterial({
    color: 0x26373e, roughness: 0.06, metalness: 0.35, transparent: true, opacity: 0.55,
    clearcoat: 1, clearcoatRoughness: 0.05, envMapIntensity: 1.7,
  });
  M.glassRail = new THREE.MeshPhysicalMaterial({
    color: 0xc8dde2, roughness: 0.02, metalness: 0.0, transparent: true, opacity: 0.2,
    clearcoat: 1, clearcoatRoughness: 0.02, envMapIntensity: 1.8, side: THREE.DoubleSide, depthWrite: false,
  });
  M.showerGlass = new THREE.MeshPhysicalMaterial({
    color: 0xdce8e5, roughness: 0.03, metalness: 0.0, transparent: true, opacity: 0.14,
    clearcoat: 1, clearcoatRoughness: 0.03, envMapIntensity: 1.2, side: THREE.DoubleSide, depthWrite: false,
  });
  M.mirror = new THREE.MeshStandardMaterial({ color: 0xdfe1e0, roughness: 0.03, metalness: 1.0, envMapIntensity: 1.4 });
  M.sheer = new THREE.MeshStandardMaterial({
    color: 0xf5f2ec, roughness: 1.0, transparent: true, opacity: 0.36, side: THREE.DoubleSide, depthWrite: false,
  });
  M.sheerRose = new THREE.MeshStandardMaterial({
    color: 0xe8d5c6, roughness: 1.0, transparent: true, opacity: 0.43, side: THREE.DoubleSide, depthWrite: false,
  });
  M.curtain = new THREE.MeshStandardMaterial({
    color: 0xc7bba6, roughness: 0.93, side: THREE.DoubleSide,
  });

  M.ceramic = std(0xecebe8, 0.34, 0.02);
  M.ceramicCream = std(0xf3f0ea, 0.45, 0.01);
  M.ceramicDark = std(0x3c4341, 0.4, 0.02);
  M.terracotta = std(0xa8694f, 0.86, 0.0);
  M.soil = std(0x2d2118, 1.0, 0.0);
  M.leaf = std(0x355b3e, 0.62, 0.02, { side: THREE.DoubleSide });
  M.leafLight = std(0x5e7d52, 0.67, 0.02, { side: THREE.DoubleSide });
  M.leafOlive = std(0x788265, 0.75, 0.02, { side: THREE.DoubleSide });
  M.stem = std(0x5c4b32, 0.82, 0.0);
  M.bark = std(0x6d5c4a, 0.95, 0.0);
  M.palmLeaf = std(0x48633d, 0.72, 0.02, { side: THREE.DoubleSide });
  M.grass = std(0x4d6444, 0.95, 0.0);

  M.lampShade = new THREE.MeshStandardMaterial({
    color: 0xfff0dc, emissive: 0xffb878, emissiveIntensity: 0.62, roughness: 0.82, side: THREE.DoubleSide,
  });
  M.lampGlass = new THREE.MeshPhysicalMaterial({
    color: 0xffe0c0, roughness: 0.08, metalness: 0, transparent: true, opacity: 0.34,
    emissive: 0xffb878, emissiveIntensity: 0.78, clearcoat: 1, clearcoatRoughness: 0.05,
  });
  M.bulb = new THREE.MeshBasicMaterial({ color: new THREE.Color(3.8, 2.55, 1.35), toneMapped: true });
  M.bulbSoft = new THREE.MeshBasicMaterial({ color: new THREE.Color(2.5, 1.65, 0.95), toneMapped: true });
  M.led = new THREE.MeshBasicMaterial({ color: new THREE.Color(2.7, 1.75, 1.0), toneMapped: true });
  M.amberGlow = new THREE.MeshBasicMaterial({ color: new THREE.Color(3.2, 1.35, 0.35), toneMapped: true });
  M.tealGlow = new THREE.MeshBasicMaterial({ color: new THREE.Color(0.45, 2.8, 3.1), toneMapped: true });

  M.tvFrame = std(0x111315, 0.28, 0.55);
  M.tv = new THREE.MeshStandardMaterial({
    map: T.tv, emissive: 0xffffff, emissiveMap: T.tv, emissiveIntensity: 0.72, roughness: 0.18, metalness: 0.0,
  });
  M.artFrame = M.walnut;
  M.artFrameGold = M.brassDark;

  // exterior
  M.stucco = new THREE.MeshStandardMaterial({ map: T.stucco, color: 0xe8e3da, roughness: 0.92 });
  M.concrete = new THREE.MeshStandardMaterial({ map: T.concrete, color: 0xd2cfc9, roughness: 0.88 });
  M.concreteDark = new THREE.MeshStandardMaterial({ color: 0x666666, roughness: 0.95 });
  M.asphalt = new THREE.MeshStandardMaterial({ map: T.asphalt, color: 0xffffff, roughness: 0.88 });
  M.sidewalk = new THREE.MeshStandardMaterial({ map: T.sidewalk, color: 0xffffff, roughness: 0.9 });
  M.roadLine = new THREE.MeshStandardMaterial({ color: 0xd8d4c8, roughness: 0.85, emissive: 0x33322f, emissiveIntensity: 0.2 });
  M.roadLineWhite = new THREE.MeshStandardMaterial({ color: 0xe2e0da, roughness: 0.85 });
  M.bark = std(0x584a3c, 0.95, 0.0);
  M.palmLeaf = std(0x3e5b3e, 0.7, 0.02, { side: THREE.DoubleSide });
  M.palmLeafLight = std(0x5d744c, 0.7, 0.02, { side: THREE.DoubleSide });
  M.planter = std(0x8c8880, 0.95, 0.0);
  M.cityGlass = new THREE.MeshBasicMaterial({ color: 0x4b5a66 });

  // waste-sorting bins
  M.binFood = std(0x3d7d54, 0.56, 0.15);
  M.binRecycle = std(0x32789a, 0.56, 0.15);
  M.binHazard = std(0xb24a3d, 0.56, 0.12);
  M.binOther = std(0x606567, 0.58, 0.12);
  M.binDark = std(0x23282a, 0.64, 0.22);
  M.binLid = std(0x1d2224, 0.58, 0.15);
  M.tyre = std(0x121315, 0.9, 0.02);
  M.rubber = std(0x141516, 0.86, 0.02);

  return M;
}

/* ------------------------------------------------------------------ *
 *  Geometry kit — every mesh stays in its parent local space.
 * ------------------------------------------------------------------ */

export function makeKit(T, M, colliders) {
  const shadowGeo = new THREE.PlaneGeometry(1, 1);

  function style(mesh, opts = {}) {
    mesh.castShadow = opts.cast !== false;
    mesh.receiveShadow = opts.receive !== false;
    if (opts.name) mesh.name = opts.name;
    if (opts.rotation) mesh.rotation.set(...opts.rotation);
    if (opts.ry) mesh.rotation.y = opts.ry;
    if (opts.rx) mesh.rotation.x = opts.rx;
    if (opts.rz) mesh.rotation.z = opts.rz;
    if (opts.renderOrder !== undefined) mesh.renderOrder = opts.renderOrder;
    return mesh;
  }

  const kit = {
    box(parent, w, h, d, mat, x, y, z, opts = {}) {
      const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
      m.position.set(x, y, z);
      style(m, opts);
      parent.add(m);
      if (opts.solid) kit.collider(x, z, w, d);
      return m;
    },
    rbox(parent, w, h, d, radius, mat, x, y, z, opts = {}) {
      const r = Math.min(radius, Math.min(w, h, d) * 0.48);
      const m = new THREE.Mesh(new RoundedBoxGeometry(w, h, d, opts.segments || 4, r), mat);
      m.position.set(x, y, z);
      style(m, opts);
      parent.add(m);
      if (opts.solid) kit.collider(x, z, w, d);
      return m;
    },
    cyl(parent, rt, rb, h, mat, x, y, z, opts = {}) {
      const m = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, opts.seg || 24, opts.hseg || 1, opts.open || false), mat);
      m.position.set(x, y, z);
      style(m, opts);
      parent.add(m);
      return m;
    },
    sphere(parent, r, mat, x, y, z, opts = {}) {
      const m = new THREE.Mesh(new THREE.SphereGeometry(r, opts.seg || 24, opts.hseg || 16), mat);
      m.position.set(x, y, z);
      m.scale.set(opts.sx || 1, opts.sy || 1, opts.sz || 1);
      style(m, opts);
      parent.add(m);
      return m;
    },
    plane(parent, w, h, mat, x, y, z, opts = {}) {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), mat);
      m.position.set(x, y, z);
      m.rotation.set(opts.rx !== undefined ? opts.rx : -Math.PI / 2, opts.ry || 0, opts.rz || 0, opts.order || 'XYZ');
      m.receiveShadow = opts.receive !== false;
      m.castShadow = !!opts.cast;
      if (opts.name) m.name = opts.name;
      if (opts.renderOrder !== undefined) m.renderOrder = opts.renderOrder;
      parent.add(m);
      return m;
    },
    disc(parent, r, mat, x, y, z, opts = {}) {
      const m = new THREE.Mesh(new THREE.CircleGeometry(r, opts.seg || 32), mat);
      m.position.set(x, y, z);
      m.rotation.set(opts.rx !== undefined ? opts.rx : -Math.PI / 2, opts.ry || 0, opts.rz || 0);
      parent.add(m);
      return m;
    },
    ring(parent, inner, outer, mat, x, y, z, opts = {}) {
      const m = new THREE.Mesh(new THREE.RingGeometry(inner, outer, opts.seg || 40), mat);
      m.position.set(x, y, z);
      m.rotation.set(opts.rx !== undefined ? opts.rx : -Math.PI / 2, opts.ry || 0, opts.rz || 0);
      parent.add(m);
      return m;
    },
    tube(parent, points, radius, mat, opts = {}) {
      const curve = new THREE.CatmullRomCurve3(points.map(p => new THREE.Vector3(...p)));
      const geo = new THREE.TubeGeometry(curve, opts.segments || 24, radius, opts.radialSegments || 8, false);
      const m = new THREE.Mesh(geo, mat);
      style(m, opts);
      parent.add(m);
      return m;
    },
    blob(parent, x, z, w, d, opacity = 0.5, rot = 0, y = 0.014) {
      const mat = new THREE.MeshBasicMaterial({
        map: T.shadow, transparent: true, opacity, depthWrite: false, toneMapped: false,
      });
      const m = new THREE.Mesh(shadowGeo, mat);
      m.position.set(x, y, z);
      m.rotation.set(-Math.PI / 2, 0, rot);
      m.scale.set(w, d, 1);
      m.renderOrder = 2;
      m.userData.physicsIgnore = true; // painted contact shadow, not a solid object
      parent.add(m);
      return m;
    },
    collider(cx, cz, w, d) {
      colliders.push({ x: cx, z: cz, hw: w / 2, hd: d / 2 });
    },
    point(parent, color, intensity, distance, x, y, z, opts = {}) {
      const p = new THREE.PointLight(color, intensity, distance, opts.decay ?? 2);
      p.position.set(x, y, z);
      parent.add(p);
      return p;
    },
    group(parent, x = 0, y = 0, z = 0, opts = {}) {
      const g = new THREE.Group();
      g.position.set(x, y, z);
      if (opts.ry) g.rotation.y = opts.ry;
      parent.add(g);
      return g;
    },
  };
  return kit;
}
