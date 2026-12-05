// DoubleRead v2 renderer: model-chosen canvas, z-ordered layers of flat SVG paths and toon-lit 3D solids, quantized to 3 values.
// Deterministic: no trig inside the pixel loop; output is a Uint8Array value map (0 dark, 1 mid, 2 light) = exact ground truth.
const DR = (() => {
  const TONE = [[28, 27, 26], [140, 138, 134], [241, 239, 233]];
  const V3 = {
    sub: (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], add: (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]],
    mul: (a, s) => [a[0] * s, a[1] * s, a[2] * s], dot: (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2],
    cross: (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]],
    norm: a => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; }
  };
  function sdf(o, p) {
    const q = V3.sub(p, o.at || [0, 0, 0]);
    switch (o.shape) {
      case 'sphere': return Math.hypot(q[0], q[1], q[2]) - o.r;
      case 'box': { const s = o.size || [1, 1, 1]; const d = [Math.abs(q[0]) - s[0] / 2, Math.abs(q[1]) - s[1] / 2, Math.abs(q[2]) - s[2] / 2];
        return Math.hypot(Math.max(d[0], 0), Math.max(d[1], 0), Math.max(d[2], 0)) + Math.min(Math.max(d[0], d[1], d[2]), 0); }
      case 'cylinder': { const dx = Math.hypot(q[0], q[2]) - o.r, dy = Math.abs(q[1] - o.h / 2) - o.h / 2;
        return Math.min(Math.max(dx, dy), 0) + Math.hypot(Math.max(dx, 0), Math.max(dy, 0)); }
      case 'cone': { // base at at, apex at at+h
        const r = Math.hypot(q[0], q[2]), y = q[1], k = o.r / o.h; const side = (r - k * (o.h - y)) / Math.hypot(1, k);
        return Math.max(side, -y, y - o.h); }
      default: return 1e9;
    }
  }
  function renderSolids(L, W, H, vm) {
    const objs = L.objects || [], cam = L.camera || {}, eye = cam.eye || [0, 2, 8], tgt = cam.look || [0, 1, 0];
    const fwd = V3.norm(V3.sub(tgt, eye)), right = V3.norm(V3.cross(fwd, [0, 1, 0])), up = V3.cross(right, fwd);
    const f = 1 / Math.tan(((cam.fov || 40) * Math.PI) / 360), ld = V3.norm(L.light || [-1, 1, 0.5]);
    const ground = L.ground; // {y, lit, shade, shadow, decals:[{d, v}]} ; decal paths are in ground units (x right, z toward camera)
    const TEX = 512, SPAN = 16, decal = new Int8Array(TEX * TEX).fill(-1);
    if (ground && Array.isArray(ground.decals)) {
      const dc = document.createElement('canvas'); dc.width = dc.height = TEX; const dg = dc.getContext('2d');
      for (const D of ground.decals) { if (typeof D.d !== 'string') continue; dg.setTransform(1, 0, 0, 1, 0, 0); dg.clearRect(0, 0, TEX, TEX);
        dg.setTransform(TEX / SPAN, 0, 0, TEX / SPAN, TEX / 2, TEX / 2);
        try { dg.fill(new Path2D(D.d)); } catch { continue; }
        const a = dg.getImageData(0, 0, TEX, TEX).data; const v = [0, 1, 2].includes(D.v) ? D.v : 0;
        for (let i = 0; i < TEX * TEX; i++) if (a[i * 4 + 3] >= 128) decal[i] = v; }
    }
    const scene = p => { let d = 1e9, id = -1; for (let i = 0; i < objs.length; i++) { const s = sdf(objs[i], p); if (s < d) { d = s; id = i; } }
      if (ground) { const g = p[1] - (ground.y || 0); if (g < d) { d = g; id = -2; } } return [d, id]; };
    const march = (ro, rd, maxT) => { let t = 0.02; for (let k = 0; k < 160 && t < maxT; k++) { const [d, id] = scene(V3.add(ro, V3.mul(rd, t))); if (d < 0.002) return [t, id]; t += d; } return [-1, -1]; };
    const asp = W / H;
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const u = ((x + 0.5) / W * 2 - 1) * asp, v = 1 - (y + 0.5) / H * 2;
      const rd = V3.norm(V3.add(V3.add(V3.mul(right, u), V3.mul(up, v)), V3.mul(fwd, f)));
      const [t, id] = march(eye, rd, 60); if (t < 0) continue; // transparent: lower layers show through
      const p = V3.add(eye, V3.mul(rd, t)), e = 0.002;
      const n = id === -2 ? [0, 1, 0] : V3.norm([scene([p[0] + e, p[1], p[2]])[0] - scene([p[0] - e, p[1], p[2]])[0], scene([p[0], p[1] + e, p[2]])[0] - scene([p[0], p[1] - e, p[2]])[0], scene([p[0], p[1], p[2] + e])[0] - scene([p[0], p[1], p[2] - e])[0]]);
      const tone = id === -2 ? ground : objs[id];
      const ndl = V3.dot(n, ld), shadowed = ndl > 0 && march(V3.add(p, V3.mul(n, 0.01)), ld, 40)[0] > 0;
      let val;
      if (ndl <= 0 || shadowed) val = tone.shadow ?? 0; else if (ndl <= (tone.half ?? 0.5)) val = tone.shade ?? 1; else val = tone.lit ?? 2;
      if (id === -2) { const tx = Math.floor((p[0] / SPAN + 0.5) * TEX), tz = Math.floor((p[2] / SPAN + 0.5) * TEX);
        if (tx >= 0 && tz >= 0 && tx < TEX && tz < TEX && decal[tz * TEX + tx] >= 0) val = decal[tz * TEX + tx]; }
      vm[y * W + x] = val;
    }
  }
  function render(spec, cv) {
    const c = spec.canvas || {}, W = Math.max(32, Math.min(480, c.w | 0 || 120)), H = Math.max(32, Math.min(480, c.h | 0 || 160));
    cv.width = W; cv.height = H; const g = cv.getContext('2d');
    const vm = new Uint8Array(W * H).fill(spec.background ?? 1);
    const layers = (spec.layers || []).slice(0, 60);
    const ok = []; const errs = [];
    for (const L of layers) {
      if (L.kind === 'solids') { renderSolids(L, W, H, vm); continue; }
      if (L.kind !== 'flat' || typeof L.d !== 'string') { errs.push('skipped layer ' + (L.id || '?')); continue; }
      // rasterize the path alone, then stamp its pixels with the layer value (quantize anti-aliasing at 50%)
      g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H); g.fillStyle = '#000';
      try { g.fill(new Path2D(L.d), L.rule === 'evenodd' ? 'evenodd' : 'nonzero'); } catch { errs.push('bad path ' + (L.id || '?')); continue; }
      const a = g.getImageData(0, 0, W, H).data; const v = [0, 1, 2].includes(L.v) ? L.v : 1;
      for (let i = 0; i < W * H; i++) if (a[i * 4 + 3] >= 128) vm[i] = v;
    }
    const img = g.createImageData(W, H);
    for (let i = 0; i < W * H; i++) { const t = TONE[vm[i]]; img.data[i * 4] = t[0]; img.data[i * 4 + 1] = t[1]; img.data[i * 4 + 2] = t[2]; img.data[i * 4 + 3] = 255; }
    g.putImageData(img, 0, 0);
    return { W, H, vm, errs };
  }
  return { render };
})();

export default DR;
