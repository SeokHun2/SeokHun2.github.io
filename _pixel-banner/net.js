// @ts-check
// The banner's living parts, all pure functions of time t mod T (the loop): the cables between the poles and
// the data centre, packets running along them, server LEDs behind the window, the mast beacon and a few far
// windows. Coordinates are px of the 640x112 frame (the camera is locked).

/** seeded hash → 0..1 @param {number} a @param {number} b */
const h01 = (a, b) => { let x = (a * 374761393 + b * 668265263) | 0; x = Math.imul(x ^ (x >>> 13), 1274126177); return ((x ^ (x >>> 16)) >>> 0) / 4294967296; };

/** @param {{ W: number, H: number, T: number, makeStyle: any, Z: any, farZ: number }} o */
export function createNet(o) {
  const { T, makeStyle, Z } = o;
  const S_CABLE = makeStyle({ z: Z.PROP, occ: 0, outline: null, shade: 'flat' });
  const S_PACKET = makeStyle({ z: Z.FRONT, occ: 0, emis: 170, emisGI: 0, outline: null, shade: 'flat' });
  const S_RACK = makeStyle({ z: 0.33, occ: 0, outline: null, shade: 'flat' });
  const S_LED = makeStyle({ z: 0.32, occ: 0, emis: 150, emisGI: 0, outline: null, shade: 'flat' });
  const S_FARWIN = makeStyle({ z: o.farZ - 0.01, occ: 0, emis: 70, emisGI: 0, outline: null, shade: 'flat' });

  // cable: pole1 top → pole2 top → the data centre's roof edge, each span a sagging curve, sampled once to whole px
  const X = 80;  // the scene was laid out at 480 px and centred in 640: everything on the play plane moves by X
  const spans = [[-2, 27, X + 37, 31, 5], [X + 37, 31, X + 174, 35, 7], [X + 175, 35, X + 296, 40, 6]];
  /** @type {number[][]} */ const path = [];
  for (const [x0, y0, x1, y1, sag] of spans) {
    for (let x = x0; x <= x1; x++) { const u = (x - x0) / (x1 - x0); path.push([x, Math.round(y0 + (y1 - y0) * u + sag * 4 * u * (1 - u))]); }
  }
  const xs = new Float32Array(path.map((p) => p[0] + 0.5)), ys = new Float32Array(path.map((p) => p[1] + 0.5));
  // packets: 4 run toward the data centre, 2 run back; one lap = T so the loop closes
  const PACKETS = [
    { lap: T, off: 0, dir: 1, c: 0x7ff3ff }, { lap: T, off: 0.26, dir: 1, c: 0x7ff3ff }, { lap: T, off: 0.5, dir: 1, c: 0xb8ff9a },
    { lap: T, off: 0.77, dir: 1, c: 0x7ff3ff }, { lap: T, off: 0.12, dir: -1, c: 0xffd27a }, { lap: T, off: 0.62, dir: -1, c: 0xffd27a },
  ];
  // racks behind the window (x 312..427, y 52..74): six cabinets, a column of LEDs each
  /** @type {{ x: number, y: number, c: number, rate: number, i: number }[]} */ const LEDS = [];
  const RACKS = [];
  for (let k = 0; k < 6; k++) {
    const rx = X + 316 + k * 18; RACKS.push(rx);
    for (let j = 0; j < 7; j++) {
      const i = k * 7 + j, pick = h01(i, 7);
      LEDS.push({ x: rx + 2 + (j % 2) * 6, y: 55 + j * 2 + (j % 2), c: pick < 0.6 ? 0x5cff8a : pick < 0.85 ? 0x66d9ff : 0xffb347, rate: [4, 8, 16][i % 3], i });
    }
  }
  // far windows on the skyline: a few warm and cool 2x1 marks, two switch on and off once per loop
  const FAR = [[66, 63], [70, 67], [154, 54], [160, 58], [208, 64], [248, 68], [280, 61], [276, 65], [365, 70], [395, 60], [458, 64], [452, 68], [110, 60], [236, 58]];

  return {
    /** @param {any} r @param {number} time */
    draw(r, time) {
      const t = ((time % T) + T) % T, b = r.batch;
      b.style(S_CABLE); b.polyline(xs, ys, path.length, 1, 0x1a1d2a);
      b.style(S_PACKET);
      for (const p of PACKETS) {
        let u = (t / p.lap + p.off) % 1; if (p.dir < 0) u = 1 - u;
        const q = path[Math.min(path.length - 1, Math.floor(u * path.length))];
        b.rect(q[0] - 1, q[1] - 1, 3, 2, p.c);
      }
      b.style(S_RACK);
      for (const rx of RACKS) { b.rect(rx, 53, 14, 19, 0x1e2538); b.rect(rx + 1, 54, 12, 17, 0x141a28); }
      b.style(S_LED);
      for (const l of LEDS) {
        const slot = Math.floor(t * l.rate) % Math.round(T * l.rate);
        if (h01(l.i, slot) < 0.72) b.rect(l.x, l.y, 2, 1, l.c);
      }
      // beacon: on for the first half of each 2 s
      if (t % 2 < 1) { b.style(S_PACKET); b.rect(X + 420, 2, 3, 3, 0xff4a3a); r.addLight({ name: 'beacon', x: X + 421.5, y: 3.5, radius: 22, color: [1, 0.12, 0.08], intensity: 0.9, kind: 'point' }); }
      b.style(S_FARWIN);
      FAR.forEach(([x, y], i) => { if (!((i === 3 && t > T / 2) || (i === 9 && t < T / 4))) b.rect(Math.round(x * 4 / 3), y, 2, 1, i % 3 ? 0xffe0a0 : 0xbfe4ff); });
    },
  };
}

/** colours the palette snap must keep: LEDs, packets, beacon, racks, cable (with a lighter step for bloom cores) */
export const EXTRA = [0x5cff8a, 0xb8ffc8, 0x66d9ff, 0xc8f0ff, 0xffb347, 0xffe0b0, 0x7ff3ff, 0xb8ff9a, 0xffd27a,
  0xff4a3a, 0xff9a8a, 0x1e2538, 0x141a28, 0x1a1d2a, 0xffe0a0, 0xbfe4ff];
