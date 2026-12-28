import * as THREE from 'three';

/**
 * 虹缤之都 · 缤潮户型 115 m² — private glass-and-bronze lift tower (4F ↔ 1F).
 *
 * The tower sits against the south facade (x 2.69..4.30, z 4.22..5.90) and
 * links the apartment's entry hall on the 4th floor with the street-level
 * sorting point on the ground floor.  Two static car interiors are built (one
 * in apt-local space at y=0 -> world 9.0, one at street level y=0); the ride
 * between them is driven by main.js (doors, fade, robot level switch), so
 * this module only exposes the moving parts and the collision boxes.
 */

export const LIFT = {
  // doorway in the apartment's south wall / in the ground-floor facade
  X0: 2.85, X1: 4.14, DOOR_H: 2.36,
  // inner shaft
  IX0: 2.83, IX1: 4.16, IZ0: 4.42, IZ1: 5.76,
  // outer tower envelope
  OX0: 2.69, OX1: 4.30, OZ0: 4.22, OZ1: 5.90,
  TOP: 12.52,
  SLIDE: 1.335,        // 4F pocket door travel (slides left, into the wall)
  GROUND_SLIDE: 0.645, // each ground leaf
  DOOR_Z4: 4.20,       // apt-local z of the 4F pocket door
};

/* v4: the static world is no longer mirrored (world root = original east-unit drawing
 * space), so sign / indicator canvases are painted as authored and read correctly. */
function canvasTex(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

function indicatorTex(floorLabel) {
  return canvasTex(512, 176, (g, w, h) => {
    g.fillStyle = '#090b0c';
    g.fillRect(0, 0, w, h);
    const gr = g.createLinearGradient(0, 0, w, h);
    gr.addColorStop(0, 'rgba(255,176,88,.10)');
    gr.addColorStop(0.45, 'rgba(255,176,88,0)');
    gr.addColorStop(1, 'rgba(255,176,88,.05)');
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
    g.strokeStyle = '#a37a45'; g.lineWidth = 4;
    g.strokeRect(8, 8, w - 16, h - 16);
    // big floor numeral
    g.textBaseline = 'middle';
    g.shadowColor = 'rgba(255,170,70,.9)'; g.shadowBlur = 26;
    g.fillStyle = '#ffc06a';
    g.font = '600 122px Bahnschrift, "Segoe UI", Arial, sans-serif';
    g.textAlign = 'center';
    g.fillText(floorLabel, 116, h * 0.53);
    g.shadowBlur = 0;
    // right block: chevrons + floor word
    g.strokeStyle = '#d6a765'; g.lineWidth = 5;
    for (const [cy, dir] of [[56, -1], [120, 1]]) {
      g.beginPath();
      g.moveTo(214, cy + dir * 9); g.lineTo(236, cy - dir * 9); g.lineTo(258, cy + dir * 9);
      g.stroke();
    }
    g.fillStyle = '#d9b37c';
    g.font = '500 30px Bahnschrift, "Segoe UI", Arial, sans-serif';
    g.textAlign = 'left';
    g.fillText('FLOOR', 288, 68);
    g.fillStyle = '#8e7a60';
    g.font = '500 23px Bahnschrift, "Segoe UI", Arial, sans-serif';
    g.fillText('PRIVATE LIFT', 288, 112);
    g.fillStyle = '#6f5d47';
    g.font = '500 22px "Microsoft YaHei", "PingFang SC", Bahnschrift, Arial, sans-serif';
    g.fillText('虹缤之都', 288, 145);
  });
}

function towerSignTex() {
  return canvasTex(1024, 400, (g, w, h) => {
    g.fillStyle = '#17181a';
    g.fillRect(0, 0, w, h);
    const gr = g.createLinearGradient(0, 0, 0, h);
    gr.addColorStop(0, 'rgba(201,160,98,.16)');
    gr.addColorStop(0.5, 'rgba(201,160,98,.02)');
    gr.addColorStop(1, 'rgba(201,160,98,.12)');
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
    g.strokeStyle = '#b08a56'; g.lineWidth = 5; g.strokeRect(14, 14, w - 28, h - 28);
    g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillStyle = '#efd29c';
    g.font = '600 112px "Microsoft YaHei", "PingFang SC", Georgia, serif';
    g.letterSpacing = '16px';
    g.fillText('虹缤之都', w / 2 + 8, 154);
    g.letterSpacing = '0px';
    g.strokeStyle = '#8d6e45'; g.lineWidth = 2;
    g.beginPath(); g.moveTo(196, 236); g.lineTo(828, 236); g.stroke();
    g.fillStyle = '#c9a56f';
    g.font = '500 40px Bahnschrift, "Segoe UI", Arial, sans-serif';
    g.fillText('P R I V A T E   L I F T   ·   4 F  ↔  1 F', w / 2, 290);
    g.fillStyle = '#7f6b50';
    g.font = '500 27px Bahnschrift, "Segoe UI", Arial, sans-serif';
    g.fillText('RESIDENTS & DELIVERIES', w / 2, 346);
  });
}

function buttonTex() {
  return canvasTex(128, 128, (g, w, h) => {
    g.fillStyle = '#111314'; g.fillRect(0, 0, w, h);
    g.strokeStyle = '#b28b55'; g.lineWidth = 6; g.strokeRect(6, 6, w - 12, h - 12);
    g.strokeStyle = '#ffc06a'; g.lineWidth = 9; g.lineCap = 'round'; g.lineJoin = 'round';
    g.beginPath(); g.moveTo(42, 70); g.lineTo(64, 46); g.lineTo(86, 70); g.stroke();
    g.beginPath(); g.moveTo(42, 96); g.lineTo(64, 72); g.lineTo(86, 96); g.stroke();
    g.fillStyle = '#b28b55'; g.beginPath(); g.arc(64, 24, 5, 0, Math.PI * 2); g.fill();
  });
}

export function buildElevator({ scene, apt, T, M, kit, colliders, streetColliders }) {
  const { X0, X1, DOOR_H, OX0, OX1, OZ0, OZ1, TOP } = LIFT;
  const cx = 3.495;

  const brassTrim = M.brass;
  const darkTerrazzo = new THREE.MeshStandardMaterial({ color: 0x2a2c2b, roughness: 0.36, metalness: 0.22 });
  const slotGlow = new THREE.MeshBasicMaterial({ color: new THREE.Color(2.5, 1.32, 0.58), toneMapped: true });
  const warmGlow = new THREE.MeshBasicMaterial({ color: new THREE.Color(3.0, 1.62, 0.74), toneMapped: true });

  /* ============================== 1. TOWER ============================== */

  const tower = new THREE.Group();
  tower.name = 'LiftTower';
  scene.add(tower);                      // world space, y 0..TOP

  // side walls (full height, inner faces at x 2.83 / 4.16)
  kit.box(tower, 0.14, TOP, 1.58, M.stucco, 2.76, TOP / 2, 5.10, { cast: true, receive: true });
  kit.box(tower, 0.14, TOP, 1.58, M.stucco, 4.23, TOP / 2, 5.10, { cast: true, receive: true });

  // south face: bronze entrance band above the ground doors
  kit.box(tower, 1.33, 0.79, 0.13, M.brassDark, cx, 2.755, 5.825, { cast: true });
  kit.box(tower, 1.33, 0.035, 0.02, brassTrim, cx, 3.13, 5.90, { cast: false });
  kit.box(tower, 1.33, 0.03, 0.02, brassTrim, cx, 2.38, 5.90, { cast: false });
  // warm lamps flanking the indicator
  for (const sx of [-1, 1]) {
    kit.box(tower, 0.055, 0.34, 0.02, warmGlow, cx + sx * 0.57, 2.72, 5.892, { cast: false, receive: false });
    kit.box(tower, 0.09, 0.04, 0.03, brassTrim, cx + sx * 0.57, 2.53, 5.895, { cast: false });
    kit.box(tower, 0.09, 0.04, 0.03, brassTrim, cx + sx * 0.57, 2.91, 5.895, { cast: false });
  }

  // upper south facade slab (from above the entrance band to the crown)
  kit.box(tower, 1.61, 9.19, 0.045, M.stucco, cx, 3.15 + 9.19 / 2, 5.8775, { cast: true, receive: true });
  // two vertical light slots flanking the centre
  for (const sx of [-1, 1]) {
    kit.box(tower, 0.07, 8.35, 0.012, slotGlow, cx + sx * 0.455, 7.86, 5.904, { cast: false, receive: false });
    kit.box(tower, 0.105, 8.55, 0.02, M.brassDark, cx + sx * 0.455, 7.86, 5.898, { cast: false });
  }
  // crown + bronze edge reveals
  kit.box(tower, 1.75, 0.16, 1.82, M.concrete, cx, TOP - 0.08, 5.045, { cast: true });
  kit.box(tower, 1.79, 0.05, 1.86, brassTrim, cx, TOP - 0.185, 5.045, { cast: false });
  for (const sx of [-1, 1]) {
    kit.box(tower, 0.035, 9.19, 0.05, M.brassDark, cx + sx * 0.79, 7.745, 5.90, { cast: false });
    kit.box(tower, 0.035, TOP - 0.3, 0.03, M.brassDark, cx + sx * 0.735, TOP / 2 + 0.1, 5.895, { cast: false });
  }
  // thin bronze band across the shaft at each floor line (ties into the facade cornices)
  for (const y of [5.94, 8.94]) {
    kit.box(tower, 1.63, 0.10, 0.03, M.brassDark, cx, y, 5.897, { cast: false });
  }
  // tall bronze fin on the west cheek so the tower reads in profile from the bins
  kit.box(tower, 0.035, TOP - 3.2, 1.55, M.brassDark, OX0 - 0.014, 3.2 + (TOP - 3.2) / 2, 5.06, { cast: false });
  kit.box(tower, 0.05, TOP - 0.28, 0.08, M.brassDark, OX0 - 0.012, TOP / 2, 5.86, { cast: false });
  kit.box(tower, 0.05, TOP - 0.28, 0.08, M.brassDark, OX1 + 0.012, TOP / 2, 5.86, { cast: false });

  // tower name plaque
  const signMat = new THREE.MeshStandardMaterial({
    map: towerSignTex(), color: 0xffffff, roughness: 0.44, metalness: 0.35,
    emissive: 0xffffff, emissiveMap: null, emissiveIntensity: 0,
  });
  {
    const sign = new THREE.Mesh(new THREE.PlaneGeometry(1.02, 0.40), signMat);
    sign.position.set(cx, 4.42, 5.907);
    tower.add(sign);
    kit.box(tower, 1.10, 0.045, 0.045, M.brassDark, cx, 4.655, 5.907, { cast: false });
    kit.box(tower, 1.10, 0.045, 0.045, M.brassDark, cx, 4.185, 5.907, { cast: false });
    kit.box(tower, 1.10, 0.04, 0.035, brassTrim, cx, 4.66, 5.90, { cast: false });
    kit.box(tower, 1.10, 0.04, 0.035, brassTrim, cx, 4.18, 5.90, { cast: false });
  }
  // a small cloisonné roundel lower down
  {
    const disc = new THREE.Mesh(new THREE.CircleGeometry(0.135, 40), M.brassDark);
    disc.position.set(cx, 3.62, 5.902); tower.add(disc);
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.14, 0.165, 48), brassTrim);
    ring.position.set(cx, 3.62, 5.903); tower.add(ring);
    const inner = new THREE.Mesh(new THREE.CircleGeometry(0.095, 36), M.black);
    inner.position.set(cx, 3.62, 5.904); tower.add(inner);
    const glyph = new THREE.Mesh(new THREE.RingGeometry(0.045, 0.058, 36), warmGlow);
    glyph.position.set(cx, 3.62, 5.906); tower.add(glyph);
  }

  /* ------------------------------ ground doors ------------------------- */

  function makeGroundLeaf() {
    const g = new THREE.Group();
    // bronze stiles & rails, glazed centre
    kit.box(g, 0.05, 2.32, 0.038, M.brassDark, -0.30, 1.18, 0, { cast: true });
    kit.box(g, 0.05, 2.32, 0.038, M.brassDark, 0.30, 1.18, 0, { cast: true });
    kit.box(g, 0.60, 0.09, 0.04, M.brassDark, 0, 2.295, 0, { cast: true });
    kit.box(g, 0.60, 0.11, 0.04, M.brassDark, 0, 0.075, 0, { cast: true });
    kit.box(g, 0.60, 0.035, 0.026, brassTrim, 0, 1.02, 0, { cast: false });
    const gl = new THREE.Mesh(new THREE.PlaneGeometry(0.55, 2.06), M.glassRail);
    gl.material.side = THREE.DoubleSide;
    gl.position.set(0, 1.17, 0.021);
    g.add(gl);
    const gl2 = gl.clone(); gl2.position.z = -0.021; gl2.rotation.y = Math.PI; g.add(gl2);
    // brass pull bar on the meeting stile
    kit.cyl(g, 0.014, 0.014, 0.52, brassTrim, 0.245, 1.14, 0.045, { seg: 10, cast: false });
    kit.cyl(g, 0.014, 0.014, 0.52, brassTrim, 0.245, 1.14, -0.045, { seg: 10, cast: false });
    kit.box(g, 0.035, 0.03, 0.10, brassTrim, 0.245, 1.39, 0, { cast: false });
    kit.box(g, 0.035, 0.03, 0.10, brassTrim, 0.245, 0.89, 0, { cast: false });
    return g;
  }
  const gLeft = makeGroundLeaf(); gLeft.position.set(3.165, 0, 5.915); tower.add(gLeft);
  const gRight = makeGroundLeaf(); gRight.position.set(3.815, 0, 5.915); tower.add(gRight);

  // bronze jambs & head framing the ground doorway
  kit.box(tower, 0.055, DOOR_H, 0.13, M.brassDark, 2.82, DOOR_H / 2, 5.825, { cast: true });
  kit.box(tower, 0.055, DOOR_H, 0.13, M.brassDark, 4.17, DOOR_H / 2, 5.825, { cast: true });
  kit.box(tower, 1.40, 0.07, 0.15, M.brassDark, cx, DOOR_H - 0.035, 5.825, { cast: true });

  // ground floor indicator + call button
  {
    const plate = new THREE.Mesh(new THREE.PlaneGeometry(0.44, 0.151), new THREE.MeshBasicMaterial({ map: indicatorTex('1'), toneMapped: false }));
    plate.position.set(cx, 2.70, 5.893);
    tower.add(plate);
    const btnMat = new THREE.MeshBasicMaterial({ map: buttonTex(), toneMapped: false });
    const btn = new THREE.Mesh(new THREE.PlaneGeometry(0.105, 0.105), btnMat);
    btn.position.set(4.228, 1.36, 5.892);
    tower.add(btn);
    kit.box(tower, 0.125, 0.21, 0.012, M.brassDark, 4.228, 1.30, 5.888, { cast: false });
  }

  /* ============================ 2. 4F CAR ============================== */
  // built in apt-local coordinates (y=0 is the apartment floor, world 9.0)

  const car4 = new THREE.Group();
  car4.name = 'LiftCar4F';
  apt.add(car4);

  {
    // terrazzo car floor + brass threshold/inlay
    kit.box(car4, 1.33, 0.028, 1.44, darkTerrazzo, cx, 0.014, 5.04, { receive: true });
    kit.box(car4, 1.29, 0.012, 0.075, brassTrim, cx, 0.008, 4.225, { cast: false });
    for (const z of [4.34, 5.72]) kit.box(car4, 1.24, 0.006, 0.022, brassTrim, cx, 0.029, z, { cast: false });
    for (const x of [2.89, 4.10]) kit.box(car4, 0.022, 0.006, 1.36, brassTrim, x, 0.029, 5.03, { cast: false });

    // fluted walnut side walls
    kit.plane(car4, 1.43, 2.57, M.fluted, 2.833, 1.30, 5.03, { rx: 0, ry: Math.PI / 2, receive: true });
    kit.plane(car4, 1.43, 2.57, M.fluted, 4.163, 1.30, 5.03, { rx: 0, ry: -Math.PI / 2, receive: true });
    // brass skirting & corner reveals
    for (const x of [2.86, 4.135]) {
      kit.box(car4, 0.035, 0.11, 1.40, M.brassDark, x, 0.07, 5.03, { cast: false });
      kit.box(car4, 0.035, 2.52, 0.045, M.brassDark, x, 1.31, 4.335, { cast: false });
      kit.box(car4, 0.035, 2.52, 0.045, M.brassDark, x, 1.31, 5.70, { cast: false });
    }
    // handrails on both side walls
    for (const [x, sx] of [[2.905, 1], [4.09, -1]]) {
      kit.cyl(car4, 0.021, 0.021, 0.66, brassTrim, x, 0.96, 5.03, { rx: Math.PI / 2, seg: 12, cast: false });
      for (const z of [4.75, 5.31]) kit.cyl(car4, 0.011, 0.011, 0.075, M.brassDark, x - sx * 0.038, 0.96, z, { rz: Math.PI / 2, seg: 8, cast: false });
    }
    // back wall: bronze-framed walnut + mirror stripe + lit roundel
    kit.plane(car4, 1.33, 2.57, M.walnut, cx, 1.30, 5.758, { rx: 0, ry: Math.PI, receive: true });
    kit.plane(car4, 0.56, 1.72, M.mirror, cx, 1.42, 5.752, { rx: 0, ry: Math.PI, receive: false });
    for (const dx of [-0.30, 0.30]) kit.box(car4, 0.028, 1.80, 0.03, brassTrim, cx + dx, 1.42, 5.744, { cast: false });
    kit.box(car4, 0.63, 0.028, 0.03, brassTrim, cx, 2.33, 5.744, { cast: false });
    kit.box(car4, 0.63, 0.028, 0.03, brassTrim, cx, 0.51, 5.744, { cast: false });
    for (const dx of [-0.55, 0.55]) {
      kit.box(car4, 0.045, 1.96, 0.03, warmGlow, cx + dx, 1.44, 5.743, { cast: false, receive: false });
      kit.box(car4, 0.075, 2.06, 0.035, M.brassDark, cx + dx, 1.44, 5.749, { cast: false });
    }
    // handrail across the back wall
    kit.cyl(car4, 0.021, 0.021, 0.90, brassTrim, cx, 0.96, 5.675, { rz: Math.PI / 2, seg: 12, cast: false });
    for (const dx of [-0.38, 0.38]) kit.cyl(car4, 0.012, 0.012, 0.075, M.brassDark, cx + dx, 0.96, 5.71, { rx: Math.PI / 2, seg: 8, cast: false });

    // ceiling with two warm light slots
    kit.box(car4, 1.33, 0.05, 1.45, M.ceiling, cx, 2.585, 5.03, { cast: false, receive: false });
    for (const dx of [-0.28, 0.28]) {
      kit.box(car4, 0.085, 0.02, 1.06, warmGlow, cx + dx, 2.552, 5.02, { cast: false, receive: false });
      kit.box(car4, 0.115, 0.015, 1.10, M.brassDark, cx + dx, 2.557, 5.02, { cast: false, receive: false });
    }
    kit.point(car4, 0xffc58a, 2.6, 3.6, cx, 2.32, 5.05);
    // landing indicator on the lintel, facing the entry hall
    const plate = new THREE.Mesh(new THREE.PlaneGeometry(0.44, 0.151), new THREE.MeshBasicMaterial({ map: indicatorTex('4'), toneMapped: false }));
    plate.position.set(cx, 2.50, 4.124);
    plate.rotation.y = Math.PI;
    car4.add(plate);
    // slim brass trim on the hall-side reveal of the opening
    kit.box(car4, 0.03, 2.34, 0.05, M.brassDark, 2.855, 1.17, 4.16, { cast: false });
    kit.box(car4, 0.03, 2.34, 0.05, M.brassDark, 4.135, 1.17, 4.16, { cast: false });
    kit.box(car4, 1.31, 0.03, 0.05, M.brassDark, cx, 2.345, 4.16, { cast: false });
  }

  /* ----------------------- 4F pocket door (slides left) ---------------- */

  const door4 = new THREE.Group();
  door4.name = 'LiftDoor4F';
  door4.position.set(cx, 0, 4.20);
  apt.add(door4);
  {
    const W = 1.31, H = 2.34, Tk = 0.055;
    // walnut leaf + bronze stiles
    kit.rbox(door4, W, H, Tk - 0.02, 0.012, M.walnut, 0, H / 2, 0, { cast: true });
    kit.box(door4, 0.05, H, Tk, M.brassDark, -W / 2 + 0.025, H / 2, 0, { cast: false });
    kit.box(door4, 0.05, H, Tk, M.brassDark, W / 2 - 0.025, H / 2, 0, { cast: false });
    kit.box(door4, W, 0.055, Tk, M.brassDark, 0, H - 0.0275, 0, { cast: false });
    kit.box(door4, W, 0.06, Tk, M.brassDark, 0, 0.03, 0, { cast: false });
    // fluted inlay + brass lines + a warm backlit slit
    kit.box(door4, 0.60, 1.94, 0.018, M.fluted, 0, 1.20, Tk / 2 - 0.004, { cast: false });
    for (const dx of [-0.34, 0.34]) kit.box(door4, 0.018, 1.94, 0.016, brassTrim, dx, 1.20, Tk / 2 + 0.002, { cast: false });
    kit.box(door4, 0.054, 1.62, 0.014, warmGlow, 0, 1.22, Tk / 2 + 0.004, { cast: false, receive: false });
    kit.box(door4, 0.085, 1.72, 0.016, M.brassDark, 0, 1.22, Tk / 2 - 0.001, { cast: false });
    // recessed vertical pull on the leading edge
    kit.box(door4, 0.032, 0.62, 0.02, brassTrim, W / 2 - 0.13, 1.10, Tk / 2 + 0.01, { cast: false });
    kit.box(door4, 0.032, 0.62, 0.02, brassTrim, W / 2 - 0.13, 1.10, -Tk / 2 - 0.01, { cast: false });
    // a little engraved plate: LIFT
    const plateC = canvasTex(256, 96, (g, w, h) => {
      g.fillStyle = '#16181a'; g.fillRect(0, 0, w, h);
      g.strokeStyle = '#b08a56'; g.lineWidth = 3; g.strokeRect(4, 4, w - 8, h - 8);
      g.fillStyle = '#e6c48e'; g.textAlign = 'center'; g.textBaseline = 'middle';
      g.font = '500 44px Bahnschrift, "Segoe UI", Arial, sans-serif';
      g.fillText('P R I V A T E   L I F T', w / 2, h / 2 + 2);
    });
    const pl = new THREE.Mesh(new THREE.PlaneGeometry(0.36, 0.135), new THREE.MeshBasicMaterial({ map: plateC, toneMapped: true }));
    pl.position.set(-0.365, 1.42, Tk / 2 + 0.012);
    door4.add(pl);
  }
  function setAptDoor(open) {
    const o = Math.max(0, Math.min(1, open));
    door4.position.x = cx - o * LIFT.SLIDE;
  }

  /* ============================ 3. 1F CAR ============================== */
  // world space, y=0 is the pavement

  const car1 = new THREE.Group();
  car1.name = 'LiftCar1F';
  scene.add(car1);

  {
    // paved floor + brass threshold
    kit.box(car1, 1.33, 0.03, 1.33, darkTerrazzo, cx, 0.015, 5.09, { receive: true });
    kit.box(car1, 1.29, 0.012, 0.075, brassTrim, cx, 0.008, 5.80, { cast: false });
    for (const z of [4.47, 5.71]) kit.box(car1, 1.24, 0.006, 0.022, brassTrim, cx, 0.031, z, { cast: false });
    for (const x of [2.89, 4.10]) kit.box(car1, 0.022, 0.006, 1.27, brassTrim, x, 0.031, 5.09, { cast: false });

    // fluted walnut side walls
    kit.plane(car1, 1.34, 2.56, M.fluted, 2.833, 1.295, 5.09, { rx: 0, ry: Math.PI / 2, receive: true });
    kit.plane(car1, 1.34, 2.56, M.fluted, 4.163, 1.295, 5.09, { rx: 0, ry: -Math.PI / 2, receive: true });
    for (const x of [2.86, 4.135]) {
      kit.box(car1, 0.035, 0.11, 1.30, M.brassDark, x, 0.07, 5.09, { cast: false });
      kit.box(car1, 0.035, 2.52, 0.045, M.brassDark, x, 1.31, 4.445, { cast: false });
      kit.box(car1, 0.035, 2.52, 0.045, M.brassDark, x, 1.31, 5.725, { cast: false });
    }
    for (const [x, sx] of [[2.905, 1], [4.09, -1]]) {
      kit.cyl(car1, 0.021, 0.021, 0.60, brassTrim, x, 0.96, 5.09, { rx: Math.PI / 2, seg: 12, cast: false });
      for (const z of [4.84, 5.34]) kit.cyl(car1, 0.011, 0.011, 0.075, M.brassDark, x - sx * 0.038, 0.96, z, { rz: Math.PI / 2, seg: 8, cast: false });
    }
    // back wall (north side of the car): walnut + mirror + lit roundel
    kit.plane(car1, 1.33, 2.56, M.walnut, cx, 1.295, 4.432, { rx: 0, ry: 0, receive: true });
    kit.plane(car1, 0.56, 1.72, M.mirror, cx, 1.42, 4.438, { rx: 0, ry: 0, receive: false });
    for (const dx of [-0.30, 0.30]) kit.box(car1, 0.028, 1.80, 0.03, brassTrim, cx + dx, 1.42, 4.446, { cast: false });
    kit.box(car1, 0.63, 0.028, 0.03, brassTrim, cx, 2.33, 4.446, { cast: false });
    kit.box(car1, 0.63, 0.028, 0.03, brassTrim, cx, 0.51, 4.446, { cast: false });
    for (const dx of [-0.55, 0.55]) {
      kit.box(car1, 0.045, 1.96, 0.03, warmGlow, cx + dx, 1.44, 4.447, { cast: false, receive: false });
      kit.box(car1, 0.075, 2.06, 0.035, M.brassDark, cx + dx, 1.44, 4.441, { cast: false });
    }
    kit.cyl(car1, 0.021, 0.021, 0.90, brassTrim, cx, 0.96, 4.52, { rz: Math.PI / 2, seg: 12, cast: false });
    for (const dx of [-0.38, 0.38]) kit.cyl(car1, 0.012, 0.012, 0.075, M.brassDark, cx + dx, 0.96, 4.485, { rx: Math.PI / 2, seg: 8, cast: false });

    // ceiling + light slots
    kit.box(car1, 1.33, 0.05, 1.34, M.ceiling, cx, 2.585, 5.09, { cast: false, receive: false });
    for (const dx of [-0.28, 0.28]) {
      kit.box(car1, 0.085, 0.02, 0.98, warmGlow, cx + dx, 2.552, 5.08, { cast: false, receive: false });
      kit.box(car1, 0.115, 0.015, 1.02, M.brassDark, cx + dx, 2.557, 5.08, { cast: false, receive: false });
    }
    kit.point(car1, 0xffc58a, 2.8, 4.0, cx, 2.32, 5.05);
  }
  function setGroundDoors(open) {
    const o = Math.max(0, Math.min(1, open));
    gLeft.position.x = 3.165 - o * LIFT.GROUND_SLIDE;
    gRight.position.x = 3.815 + o * LIFT.GROUND_SLIDE;
  }
  setGroundDoors(0);

  /* ============================ 4. COLLIDERS =========================== */

  // shaft side walls apply on both floors
  for (const list of [colliders, streetColliders]) {
    list.push({ x: 2.76, z: 5.03, hw: 0.07, hd: 0.86 });   // x 2.69..2.83, z 4.17..5.89
    list.push({ x: 4.23, z: 5.03, hw: 0.07, hd: 0.86 });   // x 4.16..4.30
  }
  // 4F: back of the car + the wall either side of the doorway is handled by world.js
  colliders.push({ x: cx, z: 5.825, hw: 0.67, hd: 0.065 });     // z 5.76..5.89
  // 1F: the car's back wall (facade line)
  streetColliders.push({ x: cx, z: 4.47, hw: 0.67, hd: 0.06 }); // z 4.41..4.53

  return {
    LIFT, tower, car4, car1, door4, gLeft, gRight,
    setAptDoor, setGroundDoors,
    get groundOpen() { return { left: gLeft.position.x, right: gRight.position.x }; },
  };
}
