import * as THREE from 'three';

/* ------------------------------------------------------------------ *
 *  Procedural art department — every surface in the scene is painted
 *  into an offscreen canvas so the build stays self-contained & offline.
 * ------------------------------------------------------------------ */

function mulberry(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function cv(w, h = w) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return c;
}

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const lerp = (a, b, t) => a + (b - a) * t;

function grain(ctx, w, h, rnd, count, light = 0.5, dark = 0.5, alpha = 0.05) {
  for (let i = 0; i < count; i++) {
    const x = rnd() * w;
    const y = rnd() * h;
    const s = 0.5 + rnd() * 2.2;
    ctx.fillStyle = rnd() < 0.5
      ? `rgba(252,250,246,${alpha * light * rnd()})`
      : `rgba(18,15,12,${alpha * dark * rnd()})`;
    ctx.fillRect(x, y, s, s);
  }
}

/* ------------------------------- wood ------------------------------ */

function woodBoard({ w = 1024, h = 1024, rows = 15, hue = 29, sat = 37, light = 39, seed = 11, boardMin = 240, boardMax = 520, lJit = 11, sJit = 7 } = {}) {
  const c = cv(w, h);
  const ctx = c.getContext('2d');
  const rnd = mulberry(seed);
  ctx.fillStyle = `hsl(${hue} ${sat}% ${light}%)`;
  ctx.fillRect(0, 0, w, h);
  const rh = h / rows;
  for (let r = 0; r < rows; r++) {
    let x = -rnd() * 360;
    while (x < w) {
      const len = boardMin + rnd() * (boardMax - boardMin);
      const l = light + (rnd() - 0.5) * lJit;
      const s = sat + (rnd() - 0.5) * sJit;
      ctx.fillStyle = `hsl(${hue + (rnd() - 0.5) * 5} ${s}% ${l}%)`;
      ctx.fillRect(x, r * rh, len - 2, rh - 2);

      // long cathedral grain
      for (let g = 0; g < 10; g++) {
        const gy = r * rh + 5 + rnd() * (rh - 10);
        const amp = 1 + rnd() * 5;
        const ph = rnd() * Math.PI * 2;
        ctx.beginPath();
        for (let k = 0; k <= 28; k++) {
          const px = x + (len * k) / 28;
          const py = gy + Math.sin(k * 0.35 + ph) * amp + Math.sin(k * 0.09 + ph * 2) * 3;
          if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
        }
        ctx.strokeStyle = rnd() < 0.65
          ? `rgba(54,29,12,${0.035 + rnd() * 0.11})`
          : `rgba(255,218,170,${0.025 + rnd() * 0.06})`;
        ctx.lineWidth = 0.5 + rnd() * 1.8;
        ctx.stroke();
      }
      // occasional knot
      if (rnd() < 0.13) {
        const kx = x + 50 + rnd() * (len - 100);
        const ky = r * rh + rh * (0.3 + rnd() * 0.4);
        for (let q = 0; q < 5; q++) {
          ctx.beginPath();
          ctx.ellipse(kx, ky, 4 + q * 3.4, 2 + q * 1.9, rnd() * 0.4, 0, Math.PI * 2);
          ctx.strokeStyle = `rgba(49,25,10,${0.13 - q * 0.02})`;
          ctx.lineWidth = 1;
          ctx.stroke();
        }
      }
      // end seam
      ctx.fillStyle = 'rgba(35,18,8,.42)';
      ctx.fillRect(x + len - 2.5, r * rh, 2.2, rh);
      x += len;
    }
    ctx.fillStyle = 'rgba(34,18,9,.38)';
    ctx.fillRect(0, r * rh + rh - 1.6, w, 1.6);
  }
  // soft sheen bands
  const sheen = ctx.createLinearGradient(0, 0, w, h);
  sheen.addColorStop(0, 'rgba(252,248,240,.09)');
  sheen.addColorStop(0.45, 'rgba(252,248,240,0)');
  sheen.addColorStop(1, 'rgba(26,20,14,.12)');
  ctx.fillStyle = sheen;
  ctx.fillRect(0, 0, w, h);
  grain(ctx, w, h, rnd, 5000, 0.8, 0.7, 0.045);
  return c;
}

function flutedWoodCanvas() {
  const c = cv(768, 768);
  const ctx = c.getContext('2d');
  const rnd = mulberry(107);
  ctx.fillStyle = '#3e2a20';
  ctx.fillRect(0, 0, 768, 768);
  const n = 30;
  const w = 768 / n;
  for (let i = 0; i < n; i++) {
    const g = ctx.createLinearGradient(i * w, 0, (i + 1) * w, 0);
    g.addColorStop(0, '#1e130e');
    g.addColorStop(0.2, '#4b3427');
    g.addColorStop(0.5, '#6a4a36');
    g.addColorStop(0.8, '#4a3325');
    g.addColorStop(1, '#1b110d');
    ctx.fillStyle = g;
    ctx.fillRect(i * w, 0, w + 0.6, 768);
    for (let k = 0; k < 9; k++) {
      const gx = i * w + 4 + rnd() * (w - 8);
      ctx.strokeStyle = `rgba(20,10,6,${0.05 + rnd() * 0.12})`;
      ctx.lineWidth = 0.5 + rnd();
      ctx.beginPath();
      ctx.moveTo(gx, 0);
      ctx.bezierCurveTo(gx + rnd() * 8 - 4, 250, gx + rnd() * 8 - 4, 500, gx, 768);
      ctx.stroke();
    }
  }
  return c;
}

/* ------------------------------ stone ------------------------------ */

function marbleCanvas() {
  const c = cv(1024, 1024);
  const ctx = c.getContext('2d');
  const rnd = mulberry(227);
  ctx.fillStyle = '#ecebe8';
  ctx.fillRect(0, 0, 1024, 1024);
  for (let i = 0; i < 32; i++) {
    const x = rnd() * 1024;
    const y = rnd() * 1024;
    const r = 90 + rnd() * 280;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    const tone = rnd() < 0.55 ? '250,250,248' : '196,193,186';
    g.addColorStop(0, `rgba(${tone},${0.12 + rnd() * 0.16})`);
    g.addColorStop(1, `rgba(${tone},0)`);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 1024, 1024);
  }
  // broad smoky veins
  for (let v = 0; v < 19; v++) {
    let x = -80 + rnd() * 200;
    let y = rnd() * 1024;
    ctx.beginPath();
    ctx.moveTo(x, y);
    let ang = (rnd() - 0.5) * 1.4 + 0.45;
    for (let s = 0; s < 115; s++) {
      ang += (rnd() - 0.5) * 0.72;
      ang = lerp(ang, 0.55, 0.06);
      x += Math.cos(ang) * 12;
      y += Math.sin(ang) * 11;
      ctx.lineTo(x, y);
    }
    const warm = rnd() < 0.3;
    ctx.strokeStyle = warm ? `rgba(152,138,116,${0.10 + rnd() * 0.16})` : `rgba(92,90,86,${0.10 + rnd() * 0.24})`;
    ctx.lineWidth = 0.8 + rnd() * 4.4;
    ctx.lineJoin = 'round';
    ctx.stroke();
    if (rnd() < 0.65) {
      ctx.strokeStyle = warm ? 'rgba(190,178,158,.10)' : 'rgba(247,246,242,.5)';
      ctx.lineWidth = 1 + rnd() * 2;
      ctx.stroke();
    }
  }
  // hairline detail
  for (let v = 0; v < 36; v++) {
    let x = rnd() * 1024;
    let y = rnd() * 1024;
    ctx.beginPath();
    ctx.moveTo(x, y);
    for (let s = 0; s < 16; s++) {
      x += 7 + rnd() * 15;
      y += (rnd() - 0.5) * 24;
      ctx.lineTo(x, y);
    }
    ctx.strokeStyle = `rgba(85,80,74,${0.06 + rnd() * 0.12})`;
    ctx.lineWidth = 0.5 + rnd();
    ctx.stroke();
  }
  grain(ctx, 1024, 1024, rnd, 8000, 1, 0.8, 0.035);
  return c;
}

function stoneTileCanvas({ w = 1024, h = 1024, cols = 4, rows = 4, base = [206, 202, 194], seed = 57 } = {}) {
  const c = cv(w, h);
  const ctx = c.getContext('2d');
  const rnd = mulberry(seed);
  ctx.fillStyle = 'rgb(120,112,102)';
  ctx.fillRect(0, 0, w, h);
  const tw = w / cols;
  const th = h / rows;
  for (let r = 0; r < rows; r++) {
    for (let col = 0; col < cols; col++) {
      const dx = col * tw + 2;
      const dy = r * th + 2;
      const shade = (rnd() - 0.5) * 20;
      ctx.fillStyle = `rgb(${clamp(base[0] + shade, 0, 255)},${clamp(base[1] + shade, 0, 255)},${clamp(base[2] + shade, 0, 255)})`;
      ctx.fillRect(dx, dy, tw - 4, th - 4);
      // travertine banding
      for (let k = 0; k < 6; k++) {
        const yy = dy + rnd() * (th - 8);
        ctx.strokeStyle = `rgba(${rnd() < 0.4 ? '255,248,235' : '90,78,64'},${0.04 + rnd() * 0.09})`;
        ctx.lineWidth = 1 + rnd() * 3;
        ctx.beginPath();
        ctx.moveTo(dx + 4, yy);
        for (let xx = 0; xx <= tw; xx += 25) ctx.lineTo(dx + xx, yy + Math.sin(xx * 0.04 + rnd() * 4) * 4);
        ctx.stroke();
      }
      ctx.fillStyle = `rgba(255,245,225,${0.04 + rnd() * 0.05})`;
      ctx.fillRect(dx + 3, dy + 3, tw * 0.35, th * 0.25);
    }
  }
  grain(ctx, w, h, rnd, 10000, 0.9, 0.8, 0.05);
  return c;
}

/* ---------------------- v4 · real-home finishes -------------------- */

// Large-format warm-grey marble floor tiles (the real living / dining floor is
// honed stone, not oak).  2×2 tiles per canvas so one tile ≈ 0.8 m at repeat 3.8/3.05.
function marbleTileCanvas({ w = 1024, h = 1024, cols = 2, rows = 2, base = [184, 179, 171], seed = 81 } = {}) {
  const c = cv(w, h);
  const ctx = c.getContext('2d');
  const rnd = mulberry(seed);
  ctx.fillStyle = 'rgb(132,126,118)';
  ctx.fillRect(0, 0, w, h);
  const tw = w / cols, th = h / rows;
  for (let r = 0; r < rows; r++) {
    for (let col = 0; col < cols; col++) {
      const x0 = col * tw + 1.5, y0 = r * th + 1.5, ww = tw - 3, hh = th - 3;
      const sh = (rnd() - 0.5) * 10;
      ctx.fillStyle = `rgb(${clamp(base[0] + sh, 0, 255) | 0},${clamp(base[1] + sh, 0, 255) | 0},${clamp(base[2] + sh, 0, 255) | 0})`;
      ctx.fillRect(x0, y0, ww, hh);
      ctx.save();
      ctx.beginPath(); ctx.rect(x0, y0, ww, hh); ctx.clip();
      for (let i = 0; i < 14; i++) {
        const cx = x0 + rnd() * ww, cy = y0 + rnd() * hh, rr = 40 + rnd() * 140;
        const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, rr);
        const light = rnd() < 0.55;
        g.addColorStop(0, light ? `rgba(242,239,233,${0.07 + rnd() * 0.10})` : `rgba(120,114,105,${0.05 + rnd() * 0.08})`);
        g.addColorStop(1, 'rgba(200,195,185,0)');
        ctx.fillStyle = g; ctx.fillRect(x0, y0, ww, hh);
      }
      for (let v = 0; v < 4; v++) {
        let x = x0 + rnd() * ww, y = y0 + rnd() * hh;
        ctx.beginPath(); ctx.moveTo(x, y);
        let ang = (rnd() - 0.5) * 1.6 + 0.5;
        for (let s = 0; s < 20; s++) {
          ang += (rnd() - 0.5) * 0.55;
          x += Math.cos(ang) * 18; y += Math.sin(ang) * 16;
          ctx.lineTo(x, y);
        }
        ctx.strokeStyle = rnd() < 0.35 ? `rgba(244,241,235,${0.16 + rnd() * 0.22})` : `rgba(128,122,113,${0.10 + rnd() * 0.14})`;
        ctx.lineWidth = 0.7 + rnd() * 2.2;
        ctx.stroke();
      }
      grain(ctx, ww, hh, rnd, 1400, 1, 0.9, 0.03);
      ctx.restore();
    }
  }
  ctx.strokeStyle = 'rgba(105,99,92,.62)'; ctx.lineWidth = 2.5;
  for (let i = 0; i <= cols; i++) { ctx.beginPath(); ctx.moveTo(i * tw, 0); ctx.lineTo(i * tw, h); ctx.stroke(); }
  for (let i = 0; i <= rows; i++) { ctx.beginPath(); ctx.moveTo(0, i * th); ctx.lineTo(w, i * th); ctx.stroke(); }
  return c;
}

// Dark smoked "luxury stone" feature wall (TV wall): charcoal-brown mineral field
// crossed by bold pale / golden veins.
function smokedSlabCanvas() {
  const W = 768, H = 1024;
  const c = cv(W, H);
  const ctx = c.getContext('2d');
  const rnd = mulberry(517);
  const g = ctx.createLinearGradient(0, 0, W, H);
  g.addColorStop(0, '#4b4640'); g.addColorStop(0.35, '#37332f'); g.addColorStop(0.7, '#454039'); g.addColorStop(1, '#2b2825');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  for (let i = 0; i < 46; i++) {
    const x = rnd() * W, y = rnd() * H, r = 50 + rnd() * 190;
    const gg = ctx.createRadialGradient(x, y, 0, x, y, r);
    const t = rnd() < 0.5 ? '118,110,98' : '35,32,29';
    gg.addColorStop(0, `rgba(${t},${0.08 + rnd() * 0.14})`); gg.addColorStop(1, `rgba(${t},0)`);
    ctx.fillStyle = gg; ctx.fillRect(0, 0, W, H);
  }
  for (let v = 0; v < 16; v++) {
    let x = -60 + rnd() * 180, y = rnd() * H * 0.9 - 80;
    ctx.beginPath(); ctx.moveTo(x, y);
    let ang = 0.35 + rnd() * 0.9;
    for (let s = 0; s < 80; s++) {
      ang += (rnd() - 0.5) * 0.5; ang = lerp(ang, 0.85, 0.08);
      x += Math.cos(ang) * 12; y += Math.sin(ang) * 12;
      ctx.lineTo(x, y);
    }
    ctx.lineJoin = 'round';
    ctx.strokeStyle = `rgba(214,204,186,${0.05 + rnd() * 0.08})`; ctx.lineWidth = 8 + rnd() * 10; ctx.stroke();
    ctx.strokeStyle = `rgba(${rnd() < 0.35 ? '214,186,140' : '238,233,224'},${0.4 + rnd() * 0.42})`; ctx.lineWidth = 0.8 + rnd() * 2.6; ctx.stroke();
    if (rnd() < 0.6) {
      ctx.strokeStyle = `rgba(250,246,238,${0.35 + rnd() * 0.3})`; ctx.lineWidth = 0.6 + rnd(); ctx.stroke();
    }
  }
  for (let v = 0; v < 26; v++) {
    let x = rnd() * W, y = rnd() * H;
    ctx.beginPath(); ctx.moveTo(x, y);
    let ang = 0.3 + rnd() * 1.1;
    for (let s = 0; s < 22; s++) { ang += (rnd() - 0.5) * 0.6; x += Math.cos(ang) * 11; y += Math.sin(ang) * 10; ctx.lineTo(x, y); }
    ctx.strokeStyle = rnd() < 0.5 ? `rgba(210,198,174,${0.08 + rnd() * 0.12})` : `rgba(20,18,16,${0.12 + rnd() * 0.16})`;
    ctx.lineWidth = 1 + rnd() * 4; ctx.stroke();
  }
  grain(ctx, W, H, rnd, 14000, 1, 0.9, 0.04);
  return c;
}

// White marble with warm taupe-grey veining (coffee table, oval dining top, feature trims).
function calacattaCanvas() {
  const S = 1024;
  const c = cv(S, S);
  const ctx = c.getContext('2d');
  const rnd = mulberry(733);
  ctx.fillStyle = '#eeeae3'; ctx.fillRect(0, 0, S, S);
  for (let i = 0; i < 26; i++) {
    const x = rnd() * S, y = rnd() * S, r = 90 + rnd() * 260;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rnd() < 0.5 ? 'rgba(250,248,244,.16)' : 'rgba(176,163,146,.10)');
    g.addColorStop(1, 'rgba(230,224,214,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, S, S);
  }
  for (let v = 0; v < 16; v++) {
    let x = -60 + rnd() * 220, y = rnd() * S;
    let ang = 0.25 + rnd() * 0.8;
    ctx.beginPath(); ctx.moveTo(x, y);
    for (let s = 0; s < 70; s++) {
      ang += (rnd() - 0.5) * 0.7; ang = lerp(ang, 0.55, 0.07);
      x += Math.cos(ang) * 13; y += Math.sin(ang) * 12;
      ctx.lineTo(x, y);
    }
    const col = rnd() < 0.4 ? '150,128,102' : '108,99,88';
    ctx.lineJoin = 'round';
    ctx.strokeStyle = `rgba(${col},${0.06 + rnd() * 0.08})`; ctx.lineWidth = 12 + rnd() * 16; ctx.stroke();
    ctx.strokeStyle = `rgba(${col},${0.35 + rnd() * 0.32})`; ctx.lineWidth = 1 + rnd() * 2.6; ctx.stroke();
    if (rnd() < 0.55) { ctx.strokeStyle = 'rgba(252,250,246,.5)'; ctx.lineWidth = 0.8 + rnd() * 1.6; ctx.stroke(); }
  }
  for (let v = 0; v < 20; v++) {
    let x = rnd() * S, y = rnd() * S;
    ctx.beginPath(); ctx.moveTo(x, y);
    for (let s = 0; s < 14; s++) { x += 8 + rnd() * 16; y += (rnd() - 0.5) * 26; ctx.lineTo(x, y); }
    ctx.strokeStyle = `rgba(128,114,96,${0.06 + rnd() * 0.1})`; ctx.lineWidth = 0.6 + rnd(); ctx.stroke();
  }
  grain(ctx, S, S, rnd, 9000, 1, 0.8, 0.028);
  return c;
}

/* ----------------------------- surfaces ---------------------------- */

function plasterCanvas(seed = 4, base = [231, 231, 229]) {
  const c = cv(512, 512);
  const ctx = c.getContext('2d');
  const rnd = mulberry(seed);
  ctx.fillStyle = `rgb(${base[0]},${base[1]},${base[2]})`;
  ctx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 55; i++) {
    const x = rnd() * 512;
    const y = rnd() * 512;
    const r = 30 + rnd() * 100;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    const l = rnd() < 0.5 ? 255 : 170;
    g.addColorStop(0, `rgba(${l},${l - 2},${l - 5},${0.025 + rnd() * 0.05})`);
    g.addColorStop(1, `rgba(${l},${l},${l},0)`);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 512, 512);
  }
  grain(ctx, 512, 512, rnd, 18000, 1, 1, 0.035);
  return c;
}

function stuccoCanvas(seed = 42) {
  const c = cv(512, 512);
  const ctx = c.getContext('2d');
  const rnd = mulberry(seed);
  ctx.fillStyle = '#c9c5bc';
  ctx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 170; i++) {
    const x = rnd() * 512;
    const y = rnd() * 512;
    const r = 10 + rnd() * 60;
    ctx.fillStyle = rnd() < 0.5 ? `rgba(250,247,240,${0.025 + rnd() * 0.06})` : `rgba(70,67,60,${0.025 + rnd() * 0.055})`;
    ctx.beginPath();
    ctx.ellipse(x, y, r, r * (0.4 + rnd()), rnd() * 3, 0, Math.PI * 2);
    ctx.fill();
  }
  grain(ctx, 512, 512, rnd, 45000, 0.95, 1, 0.07);
  return c;
}

function concreteCanvas(seed = 7) {
  const c = cv(512, 512);
  const ctx = c.getContext('2d');
  const rnd = mulberry(seed);
  ctx.fillStyle = '#5c5a57';
  ctx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 150; i++) {
    const x = rnd() * 512;
    const y = rnd() * 512;
    const r = 20 + rnd() * 90;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    const l = rnd() < 0.5 ? 200 : 35;
    g.addColorStop(0, `rgba(${l},${l},${l},${0.03 + rnd() * 0.08})`);
    g.addColorStop(1, `rgba(${l},${l},${l},0)`);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 512, 512);
  }
  grain(ctx, 512, 512, rnd, 26000, 1, 1, 0.08);
  return c;
}

function asphaltCanvas() {
  const c = cv(1024, 1024);
  const ctx = c.getContext('2d');
  const rnd = mulberry(303);
  ctx.fillStyle = '#292b31';
  ctx.fillRect(0, 0, 1024, 1024);
  for (let i = 0; i < 62000; i++) {
    const g = 35 + rnd() * 95;
    ctx.fillStyle = `rgba(${g},${g - 2},${g + 4},${0.12 + rnd() * 0.25})`;
    const s = 0.6 + rnd() * 2.4;
    ctx.fillRect(rnd() * 1024, rnd() * 1024, s, s);
  }
  // tar seams / fine cracks
  ctx.strokeStyle = 'rgba(9,10,13,.42)';
  for (let k = 0; k < 6; k++) {
    ctx.lineWidth = 0.8 + rnd() * 1.6;
    ctx.beginPath();
    let x = rnd() * 1024;
    let y = 0;
    ctx.moveTo(x, y);
    while (y < 1024) {
      x += (rnd() - 0.5) * 70;
      y += 30 + rnd() * 70;
      ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
  return c;
}

function sidewalkCanvas() {
  const c = cv(1024, 1024);
  const ctx = c.getContext('2d');
  const rnd = mulberry(909);
  ctx.fillStyle = '#9a958b';
  ctx.fillRect(0, 0, 1024, 1024);
  const n = 4;
  const w = 1024 / n;
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const sh = (rnd() - 0.5) * 22;
      ctx.fillStyle = `rgb(${170 + sh},${169 + sh},${163 + sh})`;
      ctx.fillRect(x * w + 3, y * w + 3, w - 6, w - 6);
    }
  }
  ctx.strokeStyle = 'rgba(60,55,48,.42)';
  ctx.lineWidth = 3;
  for (let i = 0; i <= n; i++) {
    ctx.beginPath(); ctx.moveTo(i * w, 0); ctx.lineTo(i * w, 1024); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, i * w); ctx.lineTo(1024, i * w); ctx.stroke();
  }
  grain(ctx, 1024, 1024, rnd, 26000, 1, 1, 0.07);
  return c;
}

/* ------------------------------ fabric ----------------------------- */

function fabricCanvas(base = [196, 181, 160], seed = 22) {
  const c = cv(256, 256);
  const ctx = c.getContext('2d');
  const rnd = mulberry(seed);
  ctx.fillStyle = `rgb(${base[0]},${base[1]},${base[2]})`;
  ctx.fillRect(0, 0, 256, 256);
  for (let y = 0; y < 256; y += 2) {
    ctx.fillStyle = `rgba(252,250,246,${0.02 + 0.055 * Math.abs(Math.sin(y * 1.7 + 1))})`;
    ctx.fillRect(0, y, 256, 1);
    ctx.fillStyle = `rgba(30,22,15,${0.025 + 0.05 * Math.abs(Math.cos(y * 1.3))})`;
    ctx.fillRect(0, y + 1, 256, 1);
  }
  for (let x = 0; x < 256; x += 2) {
    ctx.fillStyle = `rgba(20,12,8,${0.02 + 0.035 * Math.abs(Math.sin(x * 1.6))})`;
    ctx.fillRect(x, 0, 1, 256);
  }
  grain(ctx, 256, 256, rnd, 3500, 1, 1, 0.06);
  return c;
}

function leatherCanvas(base = '#3a261b', tone = 0) {
  const c = cv(512, 512);
  const ctx = c.getContext('2d');
  const rnd = mulberry(88);
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 7000; i++) {
    const x = rnd() * 512;
    const y = rnd() * 512;
    const r = 1 + rnd() * 6;
    ctx.fillStyle = tone
      ? (rnd() < 0.5 ? 'rgba(246,238,224,.07)' : 'rgba(118,102,82,.09)')
      : (rnd() < 0.5 ? 'rgba(110,75,52,.06)' : 'rgba(10,6,4,.12)');
    ctx.beginPath();
    ctx.ellipse(x, y, r, r * 0.55, rnd() * 3, 0, Math.PI * 2);
    ctx.fill();
  }
  grain(ctx, 512, 512, rnd, 10000, tone ? 1 : 0.4, tone ? 0.7 : 1, 0.04);
  return c;
}

/* -------------------------------- rugs ----------------------------- */

function rugCanvas(kind = 'living') {
  const W = 1024;
  const H = kind === 'runner' ? 1024 : 768;
  const c = cv(W, H);
  const ctx = c.getContext('2d');
  const rnd = mulberry(kind === 'bedroom' ? 800 : 700);
  const pal = kind === 'bedroom'
    ? ['#d3c7b7', '#a7a08f', '#6a6658', '#b4775c', '#e5dbcb']
    : kind === 'runner'
      ? ['#573c30', '#b45f3f', '#d2b48e', '#e5d4b7', '#4c5c54']
      : ['#d7c6ae', '#b25c3d', '#77745b', '#e9dbc4', '#363b3b'];

  // base with mottled wool
  ctx.fillStyle = pal[0];
  ctx.fillRect(0, 0, W, H);
  for (let i = 0; i < 240; i++) {
    const g = ctx.createRadialGradient(rnd() * W, rnd() * H, 0, rnd() * W, rnd() * H, 30 + rnd() * 90);
    g.addColorStop(0, `rgba(255,245,225,${0.04 + rnd() * 0.05})`);
    g.addColorStop(1, 'rgba(255,245,225,0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
  }

  if (kind === 'runner') {
    // long art-deco runner
    ctx.fillStyle = pal[4]; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = pal[1]; ctx.fillRect(28, 0, W - 56, H);
    ctx.fillStyle = pal[2]; ctx.fillRect(54, 0, W - 108, H);
    for (let y = 40; y < H; y += 120) {
      const cx = W / 2;
      // diamond lattice
      ctx.save();
      ctx.translate(cx, y);
      ctx.strokeStyle = pal[3]; ctx.lineWidth = 7;
      ctx.beginPath(); ctx.moveTo(0, -50); ctx.lineTo(35, 0); ctx.lineTo(0, 50); ctx.lineTo(-35, 0); ctx.closePath(); ctx.stroke();
      ctx.strokeStyle = pal[4]; ctx.lineWidth = 3;
      ctx.strokeRect(-42, -58, 84, 116);
      ctx.fillStyle = pal[0];
      ctx.beginPath(); ctx.arc(0, 0, 11, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    }
    ctx.strokeStyle = pal[3]; ctx.lineWidth = 5;
    ctx.strokeRect(16, 16, W - 32, H - 32);
    // fringe
    ctx.fillStyle = pal[3];
    for (let x = 12; x < W - 12; x += 9) {
      ctx.fillRect(x, 0, 3, 18 + rnd() * 12);
      ctx.fillRect(x, H - 20, 3, 18 + rnd() * 10);
    }
    grain(ctx, W, H, rnd, 22000, 1, 1, 0.09);
    return c;
  }

  // v4: living rug is a modern ivory/hand-tufted wool with irregular taupe brush
  // blocks (the real home rug); the framed deco border belongs to the bedroom rugs only.
  if (kind !== 'living') {
    ctx.strokeStyle = pal[4]; ctx.lineWidth = 24; ctx.strokeRect(26, 26, W - 52, H - 52);
    ctx.strokeStyle = pal[2]; ctx.lineWidth = 8; ctx.strokeRect(48, 48, W - 96, H - 96);
    ctx.strokeStyle = pal[1]; ctx.lineWidth = 4; ctx.strokeRect(66, 66, W - 132, H - 132);
  }

  const cy = H / 2;
  const cx = W / 2;
  if (kind === 'living') {
    // abstract brush blocks — elongated taupe strokes scattered across the ivory field
    ctx.fillStyle = '#e7dfd0';
    ctx.fillRect(0, 0, W, H);
    for (let i = 0; i < 160; i++) {
      const g = ctx.createRadialGradient(rnd() * W, rnd() * H, 0, rnd() * W, rnd() * H, 40 + rnd() * 110);
      g.addColorStop(0, `rgba(252,248,240,${0.05 + rnd() * 0.07})`);
      g.addColorStop(1, 'rgba(252,248,240,0)');
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    }
    const strokes = [
      [0.13, 0.15, 0.25, 0.072, 0.10], [0.50, 0.11, 0.20, 0.058, -0.05], [0.83, 0.19, 0.21, 0.068, 0.08],
      [0.27, 0.36, 0.29, 0.082, -0.12], [0.64, 0.40, 0.24, 0.070, 0.15], [0.90, 0.50, 0.15, 0.058, 0.00],
      [0.12, 0.58, 0.22, 0.078, 0.14], [0.45, 0.62, 0.26, 0.072, -0.08], [0.75, 0.68, 0.27, 0.082, 0.10],
      [0.21, 0.83, 0.27, 0.078, 0.06], [0.58, 0.87, 0.23, 0.068, -0.14], [0.89, 0.91, 0.17, 0.058, 0.05],
      [0.36, 0.24, 0.105, 0.048, 0.40], [0.69, 0.28, 0.10, 0.044, -0.30], [0.07, 0.40, 0.10, 0.048, 0.20], [0.53, 0.52, 0.085, 0.042, 0.30],
    ];
    for (const [u, v, rx, ry, rot] of strokes) {
      const x = u * W, y = v * H, a = rx * W, b = ry * H;
      ctx.save(); ctx.translate(x, y); ctx.rotate(rot);
      const n = 22; const pts = [];
      for (let i = 0; i < n; i++) {
        const t = (i / n) * Math.PI * 2;
        const k = 1 + (rnd() - 0.5) * 0.44;
        pts.push([Math.cos(t) * a * k, Math.sin(t) * b * k]);
      }
      ctx.beginPath();
      ctx.moveTo((pts[0][0] + pts[n - 1][0]) / 2, (pts[0][1] + pts[n - 1][1]) / 2);
      for (let i = 0; i < n; i++) {
        const p = pts[i], q = pts[(i + 1) % n];
        ctx.quadraticCurveTo(p[0], p[1], (p[0] + q[0]) / 2, (p[1] + q[1]) / 2);
      }
      ctx.closePath();
      ctx.fillStyle = rnd() < 0.5 ? 'rgba(152,136,116,.84)' : 'rgba(134,118,100,.88)';
      ctx.fill();
      ctx.strokeStyle = 'rgba(92,80,66,.9)'; ctx.lineWidth = 3 + rnd() * 4; ctx.stroke();
      for (let k = 0; k < 7; k++) {
        ctx.strokeStyle = `rgba(214,202,184,${0.06 + rnd() * 0.10})`; ctx.lineWidth = 1 + rnd() * 3;
        const yy = (rnd() - 0.5) * b * 1.2;
        ctx.beginPath(); ctx.moveTo(-a * 0.8, yy); ctx.lineTo(a * 0.8, yy + (rnd() - 0.5) * 8); ctx.stroke();
      }
      ctx.restore();
    }
  } else if (kind === 'living_legacy') {
    // (kept for reference only — no longer reachable)
    // sun-disc and arches, art-deco modern
    ctx.save();
    ctx.translate(cx, cy);
    ctx.fillStyle = pal[1];
    ctx.beginPath(); ctx.arc(0, 0, 215, Math.PI, 0); ctx.lineTo(215, 105); ctx.lineTo(-215, 105); ctx.closePath(); ctx.fill();
    ctx.fillStyle = pal[3];
    ctx.beginPath(); ctx.arc(0, 10, 205, Math.PI, 0); ctx.fill();
    ctx.fillStyle = pal[1];
    for (let r = 0; r < 3; r++) {
      ctx.beginPath(); ctx.arc(0, 100, 180 - r * 54, Math.PI, 0, true); ctx.fill();
      ctx.fillStyle = r % 2 ? pal[1] : pal[3];
    }
    ctx.restore();
    // scattered half moon fans
    for (const [x, y, s, col] of [[185, 205, 1, pal[2]], [W - 185, 205, 1, pal[2]], [185, H - 205, 1, pal[2]], [W - 185, H - 205, 1, pal[2]]]) {
      for (let a = 0; a < 5; a++) {
        ctx.beginPath();
        ctx.arc(x, y, 46 + a * 12, Math.PI, Math.PI * 1.5);
        ctx.strokeStyle = col; ctx.lineWidth = 8; ctx.stroke();
      }
    }
    // lines across field
    ctx.strokeStyle = 'rgba(54,59,59,.35)'; ctx.lineWidth = 4;
    for (let i = -5; i <= 5; i++) {
      ctx.beginPath(); ctx.moveTo(cx - 330, cy + 240 + i * 11); ctx.lineTo(cx + 330, cy + 240 + i * 11); ctx.stroke();
    }
  } else {
    // bedroom: calm arcs & irregular blocks
    for (let i = 0; i < 7; i++) {
      ctx.beginPath();
      ctx.arc(cx + (i - 3) * 35, cy + 30, 65 + i * 28, Math.PI * 0.6, Math.PI * 1.65);
      ctx.strokeStyle = i % 2 ? pal[3] : pal[1];
      ctx.lineWidth = 22 - i * 1.5;
      ctx.stroke();
    }
    ctx.fillStyle = pal[4];
    ctx.beginPath(); ctx.ellipse(cx - 60, cy + 48, 170, 110, -0.2, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = pal[2];
    ctx.beginPath(); ctx.ellipse(cx + 165, cy - 70, 64, 82, .4, 0, Math.PI * 2); ctx.fill();
  }

  // woven noise
  for (let i = 0; i < 8000; i++) {
    ctx.fillStyle = rnd() < 0.5 ? 'rgba(255,240,220,.055)' : 'rgba(25,20,15,.06)';
    ctx.fillRect(rnd() * W, rnd() * H, 1.5, 4 + rnd() * 6);
  }
  // fringe (short ends) — bedroom rugs only; the living rug is a clean-edged tufted rug
  if (kind !== 'living') {
    ctx.fillStyle = pal[3];
    for (let y = 14; y < H - 10; y += 9) {
      ctx.fillRect(0, y, 16 + rnd() * 14, 3);
      ctx.fillRect(W - 16 - rnd() * 14, y, 16 + rnd() * 14, 3);
    }
  }
  grain(ctx, W, H, rnd, 12000, 1, 1, 0.09);
  return c;
}

/* ------------------------------- artwork --------------------------- */

function artCanvas(kind = 1) {
  const W = 700;
  const H = 880;
  const c = cv(W, H);
  const ctx = c.getContext('2d');
  const rnd = mulberry(kind * 41 + 9);
  if (kind === 1) {
    // "Low Sun" — warm modernist landscape
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, '#203f49'); g.addColorStop(0.42, '#5c7a79'); g.addColorStop(0.63, '#d59c6d'); g.addColorStop(1, '#8c3d2a');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = '#f2d195'; ctx.beginPath(); ctx.arc(W * 0.56, H * 0.48, 118, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = 'rgba(255,232,190,.3)'; ctx.beginPath(); ctx.arc(W * 0.56, H * 0.48, 190, 0, Math.PI * 2); ctx.fill();
    const layers = ['#465b58', '#31474a', '#20333a', '#101f27'];
    for (let l = 0; l < 4; l++) {
      ctx.beginPath(); ctx.moveTo(0, H);
      for (let x = 0; x <= W; x += 20) {
        const y = H * (0.56 + l * 0.08) + Math.sin(x * 0.01 + l * 2) * 22 + Math.sin(x * 0.031 + l) * 9;
        ctx.lineTo(x, y);
      }
      ctx.lineTo(W, H); ctx.closePath(); ctx.fillStyle = layers[l]; ctx.fill();
    }
    // a tiny sail / red chair accent
    ctx.fillStyle = '#d45a3c'; ctx.beginPath(); ctx.moveTo(170, H * 0.62); ctx.lineTo(215, H * 0.52); ctx.lineTo(228, H * 0.62); ctx.closePath(); ctx.fill();
    ctx.fillStyle = '#e8ddc6'; ctx.fillRect(150, H * 0.66, 320, 4);
  } else if (kind === 2) {
    // "Terracotta Arches" — gallery abstract
    ctx.fillStyle = '#e9dfcf'; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = '#a84e32'; ctx.beginPath(); ctx.arc(280, 520, 210, Math.PI, 0); ctx.lineTo(280, 790); ctx.lineTo(70, 790); ctx.closePath(); ctx.fill();
    ctx.fillStyle = '#2f3d39'; ctx.beginPath(); ctx.arc(410, 370, 150, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#e8c999'; ctx.beginPath(); ctx.arc(410, 370, 88, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#c98453'; ctx.fillRect(470, 600, 140, 190);
    ctx.strokeStyle = '#3a3730'; ctx.lineWidth = 10; ctx.beginPath(); ctx.arc(250, 790, 260, Math.PI, 0); ctx.stroke();
    ctx.fillStyle = '#3a3730'; ctx.beginPath(); ctx.arc(180, 230, 38, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#f4ede0'; ctx.beginPath(); ctx.arc(575, 200, 48, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = 'rgba(60,50,40,.4)'; ctx.lineWidth = 2;
    for (let i = 0; i < 5; i++) { ctx.beginPath(); ctx.moveTo(500 + i * 18, 650); ctx.lineTo(500 + i * 18, 790); ctx.stroke(); }
  } else {
    // "Botanical Study" — leaves on linen
    ctx.fillStyle = '#e7ddc9'; ctx.fillRect(0, 0, W, H);
    const greens = ['#314a3e', '#4b6853', '#74886a', '#223c35', '#907b52'];
    for (let i = 0; i < 11; i++) {
      const x = 140 + rnd() * 420;
      const y = 160 + rnd() * 590;
      const len = 120 + rnd() * 150;
      const rot = -0.9 + rnd() * 1.8;
      ctx.save(); ctx.translate(x, y); ctx.rotate(rot);
      ctx.strokeStyle = '#514d35'; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(0, len * 0.8); ctx.quadraticCurveTo(20, 20, 0, -len); ctx.stroke();
      ctx.fillStyle = greens[i % greens.length];
      for (let k = 0; k < 5; k++) {
        const yy = -len + k * len * 0.17;
        ctx.beginPath(); ctx.ellipse(-38, yy + 16, 44 - k * 3, 16, -0.55, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.ellipse(38, yy + 24, 44 - k * 3, 16, 0.55, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();
    }
    ctx.fillStyle = 'rgba(60,45,28,.66)'; ctx.font = 'italic 26px Georgia'; ctx.fillText('After the rain — No. 04', 78, H - 60);
  }
  // canvas weave & aged varnish
  grain(ctx, W, H, rnd, 19000, 1, 1, 0.055);
  const v = ctx.createLinearGradient(0, 0, W, H);
  v.addColorStop(0, 'rgba(255,230,190,.12)'); v.addColorStop(0.5, 'rgba(255,255,255,0)'); v.addColorStop(1, 'rgba(20,12,8,.18)');
  ctx.fillStyle = v; ctx.fillRect(0, 0, W, H);
  return c;
}

function tvCanvas() {
  const W = 1600;
  const H = 900;
  const c = cv(W, H);
  const ctx = c.getContext('2d');
  const rnd = mulberry(443);
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, '#1d3040'); g.addColorStop(0.38, '#53727e'); g.addColorStop(0.58, '#d18a63'); g.addColorStop(0.76, '#f1b681'); g.addColorStop(1, '#5a362d');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  // sun and reflection
  ctx.fillStyle = 'rgba(255,226,176,.95)'; ctx.beginPath(); ctx.arc(W * 0.64, H * 0.55, 95, 0, Math.PI * 2); ctx.fill();
  const glow = ctx.createRadialGradient(W * 0.64, H * 0.55, 40, W * 0.64, H * 0.55, 420);
  glow.addColorStop(0, 'rgba(255,189,121,.3)'); glow.addColorStop(1, 'rgba(255,189,121,0)');
  ctx.fillStyle = glow; ctx.fillRect(0, 0, W, H);
  // long sea horizon & headland
  ctx.fillStyle = '#3d4143'; ctx.beginPath(); ctx.moveTo(0, H * 0.65);
  for (let x = 0; x <= W; x += 20) ctx.lineTo(x, H * 0.65 + Math.sin(x * 0.004 + 1.3) * 28 - Math.max(0, (x - 250) / 9));
  ctx.lineTo(W, H); ctx.lineTo(0, H); ctx.fill();
  ctx.fillStyle = 'rgba(255,185,120,.22)';
  for (let i = 0; i < 40; i++) { const y = H * 0.67 + i * 6; const w = 60 + rnd() * 260; ctx.fillRect(W * 0.64 - w / 2 + (rnd() - .5) * 70, y, w, 2); }
  // shore villas silhouettes
  for (let i = 0; i < 11; i++) {
    const x = 70 + i * 135 + rnd() * 30;
    const hh = 30 + rnd() * 50;
    ctx.fillStyle = '#1e2527'; ctx.fillRect(x, H * 0.67 - hh, 70 + rnd() * 30, hh);
    ctx.fillStyle = '#ffcd8e'; for (let w = 0; w < 3; w++) ctx.fillRect(x + 12 + w * 18, H * 0.67 - hh + 12, 7, 9);
  }
  // painterly particles
  grain(ctx, W, H, rnd, 24000, 1, 1, 0.06);
  return c;
}

/* --------------------------- far-city facades ---------------------- */

function towerCanvas(variant = 0) {
  const W = 256;
  const H = 512;
  const c = cv(W, H);
  const ctx = c.getContext('2d');
  const rnd = mulberry(1200 + variant * 37);
  const bases = [['#27333d', '#18252f'], ['#3c3137', '#211d25'], ['#2a3b3f', '#15272d'], ['#4b3c37', '#261f20'], ['#30384b', '#191f31'], ['#3e3a32', '#1d1c1b']];
  const [top, bot] = bases[variant % bases.length];
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, top); g.addColorStop(1, bot);
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  const cols = 7 + (variant % 3);
  const rows = 17 + (variant % 4);
  const mx = 12, my = 16;
  const cw = (W - mx * 2) / cols;
  const ch = (H - my * 2) / rows;
  for (let r = 0; r < rows; r++) {
    for (let col = 0; col < cols; col++) {
      const lit = rnd() < 0.47;
      if (variant % 4 === 0) {
        // curtain-wall glass bands
        ctx.fillStyle = lit ? `rgba(255,${170 + rnd() * 40},${95 + rnd() * 55},${0.55 + rnd() * 0.4})` : `rgba(${25 + rnd() * 25},${44 + rnd() * 30},${55 + rnd() * 36},.92)`;
        ctx.fillRect(mx + col * cw + 2, my + r * ch + 2, cw - 4, ch - 4);
      } else {
        ctx.fillStyle = lit ? (rnd() < 0.18 ? `rgba(190,235,210,${0.45 + rnd() * 0.4})` : `rgba(255,${175 + rnd() * 40},${100 + rnd() * 50},${0.55 + rnd() * 0.42})`) : `rgba(${10 + rnd() * 16},${18 + rnd() * 18},${25 + rnd() * 20},.94)`;
        ctx.fillRect(mx + col * cw + cw * 0.16, my + r * ch + ch * 0.15, cw * 0.68, ch * 0.62);
      }
    }
  }
  // roof crown / mechanical floors
  ctx.fillStyle = '#1c1d20';
  ctx.fillRect(0, 0, W, 11 + rnd() * 10);
  // light falloff haze
  const hz = ctx.createLinearGradient(0, 0, 0, H);
  hz.addColorStop(0, 'rgba(255,180,120,.20)');
  hz.addColorStop(0.5, 'rgba(255,180,120,.02)');
  hz.addColorStop(1, 'rgba(20,30,45,.24)');
  ctx.fillStyle = hz; ctx.fillRect(0, 0, W, H);
  return c;
}

/* ---------------------- v4 · daytime neighbourhood facades --------- */

// Light grey / off-white residential blocks seen from the 4F window in daylight:
// slab bands, dark glass windows / sliding doors and pale balcony rails.
function towerDayCanvas(variant = 0) {
  const W = 256, H = 512;
  const c = cv(W, H);
  const ctx = c.getContext('2d');
  const rnd = mulberry(2200 + variant * 41);
  const bases = [['#dedbd4', '#c9c5bd'], ['#d7d2c8', '#bdb7aa'], ['#e3e0da', '#cbc7c0'], ['#cfcac0', '#b4aea2'], ['#e6e2da', '#cfc9bf'], ['#d2cdc3', '#bab4a8']];
  const [top, bot] = bases[variant % bases.length];
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, top); g.addColorStop(1, bot);
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  const rows = 8 + (variant % 3), cols = 5 + (variant % 2);
  const mTop = 22, mBot = 8, mSide = 10;
  const ch = (H - mTop - mBot) / rows, cw = (W - mSide * 2) / cols;
  for (let r = 0; r < rows; r++) {
    ctx.fillStyle = 'rgba(255,255,255,.22)'; ctx.fillRect(0, mTop + r * ch, W, 3);
    ctx.fillStyle = 'rgba(90,86,80,.18)'; ctx.fillRect(0, mTop + r * ch + 3, W, 2);
    for (let col = 0; col < cols; col++) {
      const wx = mSide + col * cw + cw * 0.14, wy = mTop + r * ch + ch * 0.22, ww = cw * 0.72, wh = ch * 0.56;
      const dark = rnd();
      ctx.fillStyle = dark < 0.3 ? '#3a4046' : dark < 0.7 ? '#4a5058' : '#2f3438';
      ctx.fillRect(wx, wy, ww, wh);
      const rg = ctx.createLinearGradient(wx, wy, wx + ww, wy + wh);
      rg.addColorStop(0, 'rgba(190,205,216,.38)'); rg.addColorStop(0.5, 'rgba(120,135,148,.08)'); rg.addColorStop(1, 'rgba(40,48,56,.2)');
      ctx.fillStyle = rg; ctx.fillRect(wx, wy, ww, wh);
      ctx.fillStyle = 'rgba(230,228,222,.7)'; ctx.fillRect(wx + ww * 0.48, wy, 1.5, wh);
      if (rnd() < 0.45) {
        ctx.fillStyle = 'rgba(150,168,178,.4)';
        ctx.fillRect(wx - 2, wy + wh - 3, ww + 4, ch * 0.25);
        ctx.fillStyle = 'rgba(70,74,78,.55)'; ctx.fillRect(wx - 2, wy + wh - 3, ww + 4, 1.5);
      }
    }
  }
  ctx.fillStyle = '#9c9890'; ctx.fillRect(0, 0, W, mTop * 0.55);
  ctx.fillStyle = '#6f6c66'; ctx.fillRect(0, mTop * 0.55, W, 3);
  ctx.fillStyle = 'rgba(60,58,54,.55)'; ctx.fillRect(0, H - mBot, W, mBot);
  const hz = ctx.createLinearGradient(0, 0, 0, H);
  hz.addColorStop(0, 'rgba(232,238,244,.22)'); hz.addColorStop(0.5, 'rgba(232,238,244,.06)'); hz.addColorStop(1, 'rgba(70,78,86,.10)');
  ctx.fillStyle = hz; ctx.fillRect(0, 0, W, H);
  return c;
}

/* --------------------------- sign & bin labels --------------------- */

function roundedRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function binLabelCanvas(kind) {
  const W = 640, H = 420;
  const c = cv(W, H);
  const ctx = c.getContext('2d');
  const data = {
    food: { color: '#3c8b50', zh: '厨余垃圾', en: 'FOOD WASTE', icon: 'leaf' },
    recycle: { color: '#2f7ea2', zh: '可回收物', en: 'RECYCLABLES', icon: 'recycle' },
    harmful: { color: '#bd3d32', zh: '有害垃圾', en: 'HAZARDOUS', icon: 'hazard' },
    other: { color: '#5d6266', zh: '其他垃圾', en: 'RESIDUAL', icon: 'bin' },
  }[kind];
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = 'rgba(250,247,240,.96)';
  roundedRect(ctx, 12, 12, W - 24, H - 24, 34); ctx.fill();
  ctx.strokeStyle = data.color; ctx.lineWidth = 12;
  roundedRect(ctx, 14, 14, W - 28, H - 28, 34); ctx.stroke();
  // icon circle
  ctx.fillStyle = data.color;
  ctx.beginPath(); ctx.arc(138, 148, 78, 0, Math.PI * 2); ctx.fill();
  ctx.strokeStyle = '#fff'; ctx.fillStyle = '#fff'; ctx.lineWidth = 10; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  ctx.save(); ctx.translate(138, 148);
  if (data.icon === 'leaf') {
    ctx.beginPath(); ctx.moveTo(-36, 32); ctx.quadraticCurveTo(-30, -42, 38, -40); ctx.quadraticCurveTo(40, 28, -28, 36); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(-36, 34); ctx.lineTo(12, -12); ctx.stroke();
  } else if (data.icon === 'recycle') {
    for (let k = 0; k < 3; k++) {
      ctx.save(); ctx.rotate(k * Math.PI * 2 / 3);
      ctx.beginPath(); ctx.moveTo(0, -48); ctx.lineTo(30, 4); ctx.lineTo(8, 4); ctx.lineTo(-10, 28); ctx.stroke();
      ctx.restore();
    }
  } else if (data.icon === 'hazard') {
    ctx.beginPath(); ctx.moveTo(0, -44); ctx.lineTo(44, 34); ctx.lineTo(-44, 34); ctx.closePath(); ctx.stroke();
    ctx.fillStyle = '#fff'; ctx.font = 'bold 52px Arial'; ctx.textAlign = 'center'; ctx.fillText('!', 0, 28);
  } else {
    ctx.beginPath(); ctx.moveTo(-34, -20); ctx.lineTo(34, -20); ctx.lineTo(26, 38); ctx.lineTo(-26, 38); ctx.closePath(); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(-42, -32); ctx.lineTo(42, -32); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(-12, -44); ctx.lineTo(12, -44); ctx.stroke();
  }
  ctx.restore();
  ctx.fillStyle = '#1d2324'; ctx.textAlign = 'left';
  ctx.font = '700 88px "Microsoft YaHei","PingFang SC",sans-serif';
  ctx.fillText(data.zh, 238, 158);
  ctx.fillStyle = data.color;
  ctx.font = '600 30px Bahnschrift, Arial, sans-serif';
  ctx.fillText(data.en, 242, 208);
  ctx.fillStyle = '#545b5d';
  ctx.font = '500 26px "Microsoft YaHei",sans-serif';
  ctx.fillText('虹缤之都 · 缤潮户型 · 115 m²', 242, 262);
  ctx.strokeStyle = 'rgba(40,45,45,.22)'; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(246, 290); ctx.lineTo(590, 290); ctx.stroke();
  ctx.fillStyle = '#5a6062'; ctx.font = '24px Bahnschrift,Arial,sans-serif';
  ctx.fillText('PLEASE SORT  ·  KEEP OUR HOME CLEAN', 246, 332);
  return c;
}

function signCanvas(text, sub = '', { w = 1024, h = 256, color = '#f6ead7', accent = '#d9a159' } = {}) {
  const c = cv(w, h);
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = 'rgba(19,24,26,.86)';
  roundedRect(ctx, 8, 8, w - 16, h - 16, 26); ctx.fill();
  ctx.strokeStyle = accent; ctx.lineWidth = 3;
  roundedRect(ctx, 14, 14, w - 28, h - 28, 22); ctx.stroke();
  ctx.fillStyle = color; ctx.textAlign = 'left';
  ctx.font = '700 84px Bahnschrift, "Microsoft YaHei", sans-serif';
  ctx.fillText(text, 54, h * (sub ? 0.52 : 0.65));
  if (sub) {
    ctx.fillStyle = accent; ctx.font = '500 32px Bahnschrift, "Microsoft YaHei", sans-serif';
    ctx.fillText(sub, 58, h * 0.82);
  }
  return c;
}

function labelCanvas(text, sub, color = '#fff') {
  const c = cv(512, 128);
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, 512, 128);
  ctx.fillStyle = 'rgba(10,13,15,.62)';
  roundedRect(ctx, 4, 8, 504, 112, 22); ctx.fill();
  ctx.strokeStyle = 'rgba(255,209,145,.55)'; ctx.lineWidth = 2;
  roundedRect(ctx, 8, 12, 496, 104, 18); ctx.stroke();
  ctx.fillStyle = color; ctx.textAlign = 'left';
  ctx.font = '700 44px Bahnschrift, "Microsoft YaHei", sans-serif';
  ctx.fillText(text, 28, 62);
  ctx.fillStyle = 'rgba(255,215,165,.9)'; ctx.font = '500 24px Bahnschrift, "Microsoft YaHei", sans-serif';
  ctx.fillText(sub, 30, 100);
  return c;
}

function shadowCanvas() {
  const c = cv(256, 256);
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(128, 128, 4, 128, 128, 124);
  g.addColorStop(0, 'rgba(0,0,0,.62)');
  g.addColorStop(0.42, 'rgba(0,0,0,.32)');
  g.addColorStop(0.75, 'rgba(0,0,0,.10)');
  g.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  return c;
}

function carpetNoiseCanvas() {
  const c = cv(512, 512);
  const ctx = c.getContext('2d');
  const rnd = mulberry(522);
  ctx.fillStyle = '#aaa69d'; ctx.fillRect(0, 0, 512, 512);
  grain(ctx, 512, 512, rnd, 50000, 1, 1, 0.13);
  return c;
}

/* ------------------------------- export ---------------------------- */

export function createTextures(renderer) {
  const aniso = Math.min(8, renderer.capabilities.getMaxAnisotropy());
  const T = {};

  function tex(canvas, { repeat = [1, 1], srgb = true, wrap = true } = {}) {
    const t = new THREE.CanvasTexture(canvas);
    if (wrap) {
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.repeat.set(repeat[0], repeat[1]);
    }
    if (srgb) t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = aniso;
    t.needsUpdate = true;
    return t;
  }

  // calibrated against real surfaces (wall_colors refs 03/05/07/08/10 floor regions):
  // natural white-oak floor -> sRGB ~180/167/151, Lab ~66/3.5/10.5, R/B ~1.2, sat ~0.19.
  // v3 r1: was hue 33 / sat 23 / light 51 (rendered 143,118,87 = L51, b20.6, sat .40 -- too dark
  // and too orange next to the reference floors).  walnut is now a browner, less red chocolate;
  // the light-oak veneer matches the pale oak furniture in ref05/08/10.
  T.woodFloor = tex(woodBoard({ rows: 17, hue: 34, sat: 16, light: 64, seed: 11, boardMin: 560, boardMax: 1280, lJit: 5.5, sJit: 3.0 }), { repeat: [3.4, 2.1] });
  T.woodOak = tex(woodBoard({ rows: 6, hue: 34, sat: 19, light: 59, seed: 31, boardMin: 420, boardMax: 960, lJit: 6.5, sJit: 3.5 }), { repeat: [1, 1] });
  T.woodDark = tex(woodBoard({ rows: 9, hue: 27, sat: 20, light: 29, seed: 21, boardMin: 400, boardMax: 900, lJit: 8 }), { repeat: [1, 1] });
  T.flutedWood = tex(flutedWoodCanvas(), { repeat: [1, 1] });
  T.marble = tex(marbleCanvas(), { repeat: [1.3, 1.3] });
  T.marbleSlab = tex(marbleCanvas(), { repeat: [2.4, 0.55] });
  T.stoneTile = tex(stoneTileCanvas({ cols: 4, rows: 4 }), { repeat: [4.4, 2.7] });
  T.bathTile = tex(stoneTileCanvas({ cols: 5, rows: 5, base: [214, 212, 207], seed: 99 }), { repeat: [1.7, 2.0] });
  T.plaster = tex(plasterCanvas(4), { repeat: [2, 2] });
  T.stucco = tex(stuccoCanvas(42), { repeat: [3, 3] });
  T.concrete = tex(concreteCanvas(7), { repeat: [2, 2] });
  T.asphalt = tex(asphaltCanvas(), { repeat: [11, 11] });
  T.sidewalk = tex(sidewalkCanvas(), { repeat: [9, 3] });
  T.fabricCream = tex(fabricCanvas([206, 203, 197], 22));
  T.fabricOlive = tex(fabricCanvas([106, 110, 92], 31));
  T.fabricCharcoal = tex(fabricCanvas([62, 64, 62], 52));
  T.fabricRust = tex(fabricCanvas([166, 98, 74], 71));
  T.fabricLinen = tex(fabricCanvas([223, 221, 216], 82));
  T.leather = tex(leatherCanvas());
  // v4 · real-home finishes (photo-calibrated)
  T.marbleFloor = tex(marbleTileCanvas({ cols: 2, rows: 2, base: [184, 179, 171], seed: 81 }), { repeat: [3.8, 3.05] });
  T.calacatta = tex(calacattaCanvas(), { repeat: [1, 1] });
  T.smokedSlab = tex(smokedSlabCanvas(), { repeat: [1, 1] });
  T.leatherOat = tex(leatherCanvas('#c6b9a3', 1));
  T.rugLiving = tex(rugCanvas('living'), { wrap: false });
  T.rugBedroom = tex(rugCanvas('bedroom'), { wrap: false });
  T.rugRunner = tex(rugCanvas('runner'), { wrap: false });
  T.art1 = tex(artCanvas(1), { wrap: false });
  T.art2 = tex(artCanvas(2), { wrap: false });
  T.art3 = tex(artCanvas(3), { wrap: false });
  T.tv = tex(tvCanvas(), { wrap: false });
  T.towers = [0, 1, 2, 3, 4, 5].map(i => tex(towerCanvas(i), { wrap: false }));
  T.towersDay = [0, 1, 2, 3, 4, 5].map(i => tex(towerDayCanvas(i), { wrap: false }));
  T.binLabels = {
    food: tex(binLabelCanvas('food'), { wrap: false }),
    recycle: tex(binLabelCanvas('recycle'), { wrap: false }),
    harmful: tex(binLabelCanvas('harmful'), { wrap: false }),
    other: tex(binLabelCanvas('other'), { wrap: false }),
  };
  T.labelBins = tex(labelCanvas('垃圾分类投放点', 'SORTING POINT  ·  GROUND FLOOR'), { wrap: false });
  T.labelBuilding = tex(labelCanvas('虹缤之都 · 缤潮户型', '115 M²  /  4室2厅2卫'), { wrap: false });
  T.shadow = tex(shadowCanvas(), { wrap: false, srgb: false });
  T.carpet = tex(carpetNoiseCanvas(), { repeat: [4, 4] });

  return T;
}

export function cloneTexture(base, rx = 1, ry = 1) {
  const t = base.clone();
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(rx, ry);
  t.needsUpdate = true;
  return t;
}
