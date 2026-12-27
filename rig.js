/* Rig: bodies, hands, faces and the offered crane. Embedded after gait.js; uses plan, poses, EASE, mix, turn,
   actorAt, shotAt, shade, gaitAt, NEAR, RAD, TAU. Everything is a pure function of the frame.
   Points are world metres. Sizes are fractions of body height unless noted. */
const RIG = {
  upper: 0.18, fore: 0.15, hand: 0.05,       // shoulder-elbow, elbow-wrist, wrist-palm centre
  ink: '#0a0c13', skin: '#efc4a0', boot: '#7a5c47', sole: '#d8c7a6',
  curl: {open: 0, relax: 0.45, hold: 0.85},  // 0 flat hand, 1 fist
};
const rigClamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const rigRamp = u => EASE.smooth(rigClamp(u, 0, 1));
const rigDot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const rigCross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const rigUnit = v => { const n = Math.hypot(...v) || 1; return v.map(x => x / n); };
/* rigSum(p, v, k, w, m, ...) = p + v*k + w*m + ... */
function rigSum(p, ...terms) {
  const o = [...p];
  for (let i = 0; i < terms.length; i += 2) for (let j = 0; j < 3; j++) o[j] += terms[i][j] * terms[i + 1];
  return o;
}
/* Neighbouring keys and eased blend at frame f. The first and last keys hold outward. */
function rigKey(track, f) {
  if (!track || !track.length) return null;
  let i = 1;
  while (i < track.length - 1 && f > track[i].frame) i++;
  const a = track[i - 1], b = track[i] || a;
  return [a, b, a === b ? 0 : rigRamp((f - a.frame) / (b.frame - a.frame))];
}

/* 1 while this actor carries the crane, easing over 6 frames around the transfer. */
function rigCarry(id, f) {
  const o = plan.offering;
  if (!o) return 0;
  return id === o.giver ? 1 - rigRamp((f - o.transfer) / 6) : id === o.receiver ? rigRamp((f - o.transfer + 6) / 6) : 0;
}

/* One arm: blend the pose's hanging arm with the acted palm target, then solve the elbow. */
function rigArm(track, side, S, body, f, carry) {
  const {H, F, R, q, swing} = body, Z = [0, 0, 1], n = side * swing, raise = side === 1 ? q.arm : 0;
  const hang = rigSum(S, F, (0.035 - n * (0.12 + 0.1 * q.stride) + 0.15 * q.plant) * H, R, side * (0.035 + 0.06 * q.plant) * H,
    Z, (-0.335 + 0.12 * q.stride + 0.05 * q.plant + Math.max(0, -n) * (0.03 + 0.08 * q.stride)) * H);
  const rest = mix(hang, rigSum(S, F, 0.25 * H, R, 0.03 * H, Z, 0.17 * H), raise);
  let w = 0, goal = rest, grip = RIG.curl.relax, open = 0;
  const key = rigKey(track, f);
  if (key) {
    const [a, b, u] = key;
    w = mix(a.weight ?? 1, b.weight ?? 1, u);
    goal = mix(a.pos, b.pos, u);
    grip = mix(RIG.curl[a.grip] ?? RIG.curl.relax, RIG.curl[b.grip] ?? RIG.curl.relax, u);
    open = mix(a.grip === 'open' ? 1 : 0, b.grip === 'open' ? 1 : 0, u);
  }
  const target = mix(rest, goal, w), acted = Math.max(w, carry), up = Math.max(open * w, carry);
  const curl = mix(mix(mix(RIG.curl.relax, 0.05, raise), grip, w), Math.min(grip, 0.3), carry);

  // The shoulder gives a little toward a far target before the arm runs out.
  const gap = rigSum(target, S, -1);
  S = rigSum(S, rigUnit(gap), rigClamp(Math.hypot(...gap) - 0.33 * H, 0, 0.06 * H) * w);
  const along = rigUnit(rigSum(target, S, -1));
  const loose = rigUnit(mix(rigSum(along, F, 0.15), Z, raise * 0.85));
  const flat = rigUnit(rigSum([along[0], along[1], along[2] * 0.3], F, 0.15));
  const d = rigUnit(mix(loose, flat, acted));

  const A = RIG.upper * H, B = RIG.fore * H, line = rigSum(target, d, -RIG.hand * H, S, -1), e = rigUnit(line);
  const D = rigClamp(Math.hypot(...line), (RIG.upper - RIG.fore + 0.02) * H, (RIG.upper + RIG.fore - 0.001) * H);
  const wrist = rigSum(S, e, D), palm = rigSum(wrist, d, RIG.hand * H);
  const k = (A * A - B * B + D * D) / (2 * D), pole = rigSum([0, 0, -0.8], F, -0.55, R, side * 0.4);
  const elbow = rigSum(S, e, k, rigUnit(rigSum(pole, e, -rigDot(pole, e))), Math.sqrt(Math.max(0, A * A - k * k)));

  // Palm faces the thigh at rest, up when open or carrying, over the top when gripping, outward in a signal.
  let palmward = rigSum(mix(R.map(v => -side * v), Z, up), Z, -0.7 * w * (1 - up));
  palmward = mix(palmward, F, raise * (1 - acted));
  const normal = rigUnit(rigSum(palmward, d, -rigDot(palmward, d)));
  return {shoulder: S, elbow, wrist, palm, d, normal, thumb: rigCross(d, normal).map(v => v * side), curl};
}

function rigAt(s, id, f, a) {
  const H = a.who.height, q = a.q, act = (plan.acting || {})[id] || {}, gait = gaitAt(s, id, f, a), t = f / plan.fps;
  const F = [Math.cos(a.facing * RAD), Math.sin(a.facing * RAD), 0], R = [F[1], -F[0], 0], Z = [0, 0, 1];
  const phase = Object.keys(plan.cast).indexOf(id) * 0.37, swing = gait.swing;
  const breath = 0.006 * Math.min(q.breath, 0.4) / 0.4 * Math.sin(TAU * (0.28 * t + phase))
    + 0.011 * Math.max(0, q.breath - 0.4) * Math.sin(TAU * 0.85 * t);
  const hips = {1: gait.legs.find(l => l.side === 1).hip, '-1': gait.legs.find(l => l.side === -1).hip};
  const pelvis = mix(hips[1], hips[-1], 0.5), tilt = hips[1][2] - hips[-1][2];
  // The chest stays nearer the middle than the pelvis, so weight shifts bend the waist.
  const chest = rigSum(mix(pelvis, [a.pos[0], a.pos[1], pelvis[2]], 0.5), F, Math.sin(q.lean) * 0.3 * H, Z, (Math.cos(q.lean) * 0.3 + breath) * H);
  const body = {H, F, R, q, swing}, arms = {};
  for (const side of [1, -1]) {
    const S = rigSum(chest, R, side * 0.098 * H, F, -side * swing * (0.02 + 0.03 * q.stride) * H, Z, -side * 0.5 * tilt);
    arms[side] = rigArm(side === 1 ? act.right : act.left, side, S, body, f, side === 1 ? rigCarry(id, f) : 0);
  }
  return {right: arms[1].palm, left: arms[-1].palm, arms, gait, hips, pelvis, chest, waist: mix(pelvis, chest, 0.42), F, R, breath, phase};
}

/* Filled hull of projected balls [point, radius in metres], grown by some pixels. Safe across the near plane. */
function rigBlob(g, L, balls, color, grow = 0) {
  const all = balls.map(([p, r]) => [...L.view(p), r]), seen = all.filter(v => v[2] > NEAR), pts = [];
  if (!seen.length) return;
  if (seen.length < all.length) for (const a of seen.slice()) for (const b of all)
    if (b[2] <= NEAR) seen.push(mix(a, b, (NEAR - a[2]) / (b[2] - a[2])));
  for (const v of seen) {
    const [x, y] = L.scr(v), r = v[3] * L.k / v[2] + grow;
    for (let i = 0; i < 16; i++) pts.push([x + Math.cos(i / 16 * TAU) * r, y + Math.sin(i / 16 * TAU) * r]);
  }
  pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const half = list => {
    const o = [];
    for (const p of list) {
      while (o.length > 1) {
        const a = o[o.length - 2], b = o[o.length - 1];
        if ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0) break;
        o.pop();
      }
      o.push(p);
    }
    return o.slice(0, -1);
  };
  const hull = [...half(pts), ...half(pts.reverse())];
  g.fillStyle = color; g.beginPath();
  hull.forEach((p, i) => i ? g.lineTo(...p) : g.moveTo(...p));
  g.closePath(); g.fill();
}

function rigHand(arm, H, color, part) {
  const {palm, wrist, d, normal, thumb, curl} = arm;
  const parts = [part(color, [wrist, 0.013], [rigSum(palm, d, 0.014 * H, thumb, 0.012 * H), 0.013], [rigSum(palm, d, 0.014 * H, thumb, -0.012 * H), 0.013])];
  const bend = 0.1 + curl * 1.25;
  for (let i = 0; i < 4; i++) {
    const l = 1 - i * 2 / 3, fan = l * 0.3 * (1 - curl);
    const a = rigSum(palm, d, 0.024 * H, thumb, l * 0.018 * H);
    const b = rigSum(a, rigSum([0, 0, 0], d, Math.cos(bend), normal, Math.sin(bend), thumb, fan), (0.03 - 0.005 * Math.abs(l - 0.3)) * H);
    const e = rigSum(b, rigSum([0, 0, 0], d, Math.cos(bend * 2), normal, Math.sin(bend * 2), thumb, fan), 0.023 * H);
    parts.push(part(color, [a, 0.0085], [b, 0.0075]), part(color, [b, 0.0075], [e, 0.006]));
  }
  const root = rigSum(palm, d, -0.012 * H, thumb, 0.014 * H);
  const tip = rigSum(root, rigUnit(rigSum([0, 0, 0], thumb, 0.85 - 0.4 * curl, d, 0.6, normal, curl * 0.7)), 0.036 * H);
  parts.push(part(color, [root, 0.01], [tip, 0.007]));
  return parts;
}

/* Part of a patch on the unit sphere that faces e, closed along the horizon. */
function rigFront(pts, e) {
  const out = [];
  pts.forEach((a, i) => {
    const b = pts[(i + 1) % pts.length], da = rigDot(a, e), db = rigDot(b, e);
    if (da >= 0) out.push([a, false]);
    if (da >= 0 !== db >= 0) out.push([rigUnit(mix(a, b, da / (da - db))), true]);
  });
  return out.flatMap(([p, edge], i) => {
    const [n, next] = out[(i + 1) % out.length];
    return edge && next ? Array.from({length: 8}, (_, j) => rigUnit(mix(p, n, j / 8))) : [p];
  });
}

/* Head: features sit on an egg in local units (x = performer's right, y = out of the face, z = crown),
   so turning, tilting and foreshortening come from the projection. */
function rigHead({f, a, H, px, c, strip, poly}, r, line) {
  const act = (plan.acting || {})[a.id] || {}, Z = [0, 0, 1], col = a.who.color, u = H * px;
  const key = rigKey(act.gaze, f), pitch = key ? mix(key[0].pitch, key[1].pitch, key[2]) : 0;
  const yaw = key ? turn(key[0].yaw, key[1].yaw, key[2]) : a.look;
  const nod = rigClamp(pitch * 0.35, -20, 20), cn = Math.cos(nod * RAD), sn = Math.sin(nod * RAD);
  const roll = 0.09 * Math.sin(turn(0, a.look - a.facing, 1) * RAD) + 0.02 * Math.sin(TAU * (0.11 * f / plan.fps + r.phase));
  const ahead = [Math.cos(a.look * RAD), Math.sin(a.look * RAD), 0], across = [ahead[1], -ahead[0], 0];
  const F = rigSum([0, 0, 0], ahead, cn, Z, sn), crown = rigSum([0, 0, 0], Z, cn, ahead, -sn);
  const R = rigSum([0, 0, 0], across, Math.cos(roll), crown, Math.sin(roll)), U = rigSum([0, 0, 0], crown, Math.cos(roll), across, -Math.sin(roll));
  const at = rigSum(r.chest, r.F, (Math.sin(a.q.lean) * 0.1 + 0.012) * H, Z, 0.125 * H);
  const W = 0.066 * H, D = 0.07 * H, V = 0.08 * H, eye = rigSum(c.pos, at, -1);
  const e = rigUnit([rigDot(eye, R) / W, rigDot(eye, F) / D, rigDot(eye, U) / V]);
  const put = (p, k = 1) => {  // the jaw narrows and the chin comes forward
    const low = Math.min(0, p[2]) ** 2, t = 1 - 0.26 * low;
    return rigSum(at, R, p[0] * W * t * k, F, (p[1] * t + 0.16 * low) * D * k, U, p[2] * V * k);
  };
  const patch = (pts, color, k) => poly(rigFront(pts, e).map(p => put(p, k)), color);
  const seen = pts => pts.filter(p => rigDot(p, e) > 0).map(p => put(p));
  const ball = (az, el) => [Math.sin(az * RAD) * Math.cos(el * RAD), Math.cos(az * RAD) * Math.cos(el * RAD), Math.sin(el * RAD)];
  const disc = (mid, wide) => {
    const p = rigUnit(rigCross(mid, Math.abs(mid[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0])), q = rigCross(mid, p);
    return Array.from({length: 32}, (_, i) => rigSum([0, 0, 0], mid, Math.cos(wide * RAD), p, Math.sin(wide * RAD) * Math.cos(i / 32 * TAU), q, Math.sin(wide * RAD) * Math.sin(i / 32 * TAU)));
  };
  const ink = line / (0.07 * u), hair = shade(col, 0.34), skull = disc(e, 90);

  const cap = a.who.silhouette === 'cap', arc = [-55, -35, -15, 0, 15, 35, 55].map(az => rigSum([0, 0, 0], ball(az, 27), 1.1));
  const rim = arc.map((p, i) => [p[0] * 1.05, p[1] + 0.55 * Math.cos((i - 3) / 3 * 1.3), p[2] - 0.1]);
  const brim = () => {
    const loop = [...arc, ...rim.reverse()].map(p => put(p)), ring = [...loop, loop[0]];
    strip(ring, RIG.ink, 0.012 * u + line * 2); strip(ring, shade(col, 0.5), 0.012 * u); poly(loop, shade(col, 0.5));
  };
  if (cap && e[1] < -0.15) brim();

  const nose = [[0, 1, -0.08], [0, 1.2, -0.3], [0, 0.9, -0.42]].map(p => put(p)), noseSeen = e[1] > -0.1;
  if (noseSeen) strip([...nose, nose[0]], RIG.ink, line * 2);
  poly(skull.map(p => put(p, 1 + ink)), RIG.ink);
  poly(skull.map(p => put(p)), hair);
  patch(Array.from({length: 36}, (_, i) => {
    const t = i / 36 * TAU, up = Math.sin(t);
    return ball(70 * Math.cos(t), -25 + 55 * up - (up > 0 ? 12 * Math.abs(Math.sin(3 * t)) : 0));  // three locks of fringe
  }), RIG.skin);
  if (noseSeen) { poly(nose, RIG.skin); strip(seen([ball(0, -17), ball(0, -24)]), '#c98f6e', Math.max(1, 0.008 * u)); }

  const shut = (act.blink || []).reduce((m, p) => Math.max(m, rigRamp(1 - Math.abs(f - p) / 3)), 0), lid = 1 - 1.8 * shut;
  let gx = -turn(0, yaw - a.look, 1) / 35, gz = (pitch - nod) / 25;
  const over = Math.max(1, Math.hypot(gx, gz)); gx /= over; gz /= over;
  for (const side of [1, -1]) {
    const pt = (x, z) => { const X = side * 0.5 + x * 0.36, Y = -0.1 + z * 0.34; return rigUnit([X, Math.sqrt(Math.max(0.02, 1 - X * X - Y * Y)), Y]); };
    const oval = (x, z, rx, rz, top) => Array.from({length: 24}, (_, i) => pt(x + rx * Math.cos(i / 24 * TAU), Math.min(top, z + rz * Math.sin(i / 24 * TAU))));
    if (shut < 0.9) {
      patch(oval(0, 0, 1.14, 1.12, lid + 0.12), '#7a4a3c');
      patch(oval(0, 0, 1, 1, lid), '#fffdf8');
      patch(oval(gx * 0.44, gz * 0.4, 0.5, 0.58, lid), '#171421');
      if (u > 240 && shut < 0.3) patch(oval(gx * 0.44 - 0.16, gz * 0.4 + 0.24, 0.13, 0.13, lid), '#ffffff');
    }
    const lash = [-1, -0.8, -0.5, -0.2, 0.2, 0.5, 0.8, 1].map(x => { const y = Math.sqrt(1 - x * x); return pt(x * 1.08, Math.max(-y, Math.min(y, lid))); });
    strip(seen(lash), RIG.ink, Math.max(1.4, 0.011 * u));
    strip(seen([-0.9, -0.3, 0.3, 0.9].map(x => pt(x, 1.5 - 0.18 * x * x + 0.2 * gz))), hair, Math.max(1.2, 0.009 * u));
  }
  strip(seen([-11, 0, 11].map(az => ball(az, -48 - (az ? 0 : 1)))), '#8a4a45', Math.max(1.1, 0.007 * u));

  if (cap) {
    const dome = disc(rigUnit([0, -0.15, 1]), 64);
    patch(dome, RIG.ink, 1.12 + ink); patch(dome, shade(col, 0.72), 1.12);
    if (e[1] >= -0.15) brim();
  }
}

function drawRig(view) {
  const {s, id, f, a, H, px, g, L, c, strip} = view, r = rigAt(s, id, f, a), {F, R, chest, waist, arms, hips} = r, Z = [0, 0, 1];
  const u = H * px, line = rigClamp(0.009 * u, 1.2, 3), tone = k => shade(a.who.color, k), deep = p => L.view(p)[2];
  const part = (color, ...balls) => ({color, balls: balls.map(([p, k]) => [p, k * H])});
  const draw = parts => {  // one outline round the whole group, so joints stay clean
    for (const p of parts) rigBlob(g, L, p.balls, RIG.ink, line);
    for (const p of parts) rigBlob(g, L, p.balls, p.color);
  };
  const toCam = rigUnit(rigSum(c.pos, chest, -1)), away = rigDot(F, toCam) < 0;
  const far = deep(arms[1].shoulder) > deep(arms[-1].shoulder) ? 1 : -1;

  const limb = side => {
    const arm = arms[side], {shoulder, elbow, wrist} = arm, k = side === far ? 0.62 : 0.95;
    return {side, front: deep(arm.palm) < deep(chest) + (side === far ? -0.02 : 0.35) * H,
      upper: [part(tone(k), [shoulder, 0.036], [elbow, 0.028])],
      fore: [part(tone(k), [elbow, 0.028], [wrist, 0.021]), part(tone(k * 0.6), [mix(elbow, wrist, 0.82), 0.025], [wrist, 0.023]),
        ...rigHand(arm, H, shade(RIG.skin, side === far ? 0.84 : 1), part)]};
  };
  const sleeves = [far, -far].map(limb);
  for (const l of sleeves) if (!l.front) draw([...l.upper, ...l.fore]); else if (l.side === far) draw(l.upper);

  const pack = () => {
    const sway = swingSide => R.map(v => v * (swingSide * 0.036 + r.gait.swing * 0.012) * H);
    const at = (p, back, side, z) => rigSum(p, F, -back * H, sway(side), 1, Z, z * H);
    draw([part(tone(0.45), [at(chest, 0.1, 1, -0.03), 0.042], [at(chest, 0.1, -1, -0.03), 0.042], [at(waist, 0.105, 1, -0.02), 0.05], [at(waist, 0.105, -1, -0.02), 0.05]),
      part(tone(0.62), [at(chest, 0.105, 1, -0.015), 0.04], [at(chest, 0.105, -1, -0.015), 0.04], [at(chest, 0.115, 0, -0.06), 0.036])]);
  };
  const packed = a.who.silhouette === 'pack';
  if (packed && !away) pack();

  for (const side of [far, -far]) {
    const {hip, knee, ankle, toe} = r.gait.legs.find(l => l.side === side), k = side === far ? 0.4 : 0.6, leather = shade(RIG.boot, side === far ? 0.7 : 1);
    const d = rigUnit(rigSum(toe, ankle, -1)), up = rigUnit(rigSum(Z, d, -d[2]));
    const heel = rigSum(ankle, d, -0.02 * H, up, -0.003 * H), ball = rigSum(toe, up, -0.006 * H);
    draw([part(tone(k), [hip, 0.05], [knee, 0.036]), part(tone(k), [knee, 0.035], [ankle, 0.025]),
      part(leather, [mix(ankle, knee, 0.34), 0.033], [ankle, 0.027]), part(leather, [heel, 0.02], [rigSum(ankle, up, 0.008 * H), 0.025], [ball, 0.017])]);
    strip([rigSum(heel, up, -0.016 * H), rigSum(ball, up, -0.013 * H)], shade(RIG.sole, side === far ? 0.6 : 0.9), Math.max(1.2, 0.009 * u));
  }

  const girdle = [1, -1].map(side => [rigSum(waist, R, side * 0.034 * H), 0.046]);
  draw([part(tone(0.8), [hips[1], 0.05], [hips[-1], 0.05], ...girdle),
    part(tone(0.8), ...girdle, [arms[1].shoulder, 0.034], [arms[-1].shoulder, 0.034], [rigSum(chest, F, 0.018 * H, Z, -0.07 * H), 0.058 + r.breath])]);
  if (!away) strip([rigSum(chest, F, 0.05 * H), rigSum(chest, F, 0.076 * H, Z, -0.07 * H), rigSum(waist, F, 0.046 * H), rigSum(r.pelvis, F, 0.05 * H)], tone(0.45), Math.max(1, 0.008 * u));
  if (packed) {
    if (away) pack();
    for (const side of [1, -1]) if (rigDot(rigSum(F, R, side * 0.5), toCam) > 0.15)
      strip([rigSum(chest, R, side * 0.06 * H, Z, 0.034 * H), rigSum(chest, R, side * 0.055 * H, F, 0.066 * H, Z, -0.06 * H), rigSum(waist, R, side * 0.07 * H, F, 0.02 * H)], tone(0.35), Math.max(1.5, 0.016 * u));
  }

  const nape = rigSum(chest, Z, 0.03 * H);
  draw([part(shade(RIG.skin, 0.8), [nape, 0.026], [rigSum(chest, F, 0.012 * H, Z, 0.085 * H), 0.026])]);
  draw([part(tone(0.62), [rigSum(nape, R, 0.026 * H), 0.019], [rigSum(nape, R, -0.026 * H), 0.019])]);
  rigHead(view, r, line);

  for (const l of sleeves) if (l.front) draw(l.side === far ? l.fore : [...l.upper, ...l.fore]);
}

/* The folded crane rides the giver's right palm until the transfer frame, then the receiver's. */
function rigCrane({s, f, L, strip, poly}, o) {
  const palm = (id, at, shot) => rigAt(shot, id, at, actorAt(shot, id, at)).right, from = shotAt(o.transfer);
  const owner = f < o.transfer ? o.giver : o.receiver;
  if (!s.blocking[owner]) return;
  let base = palm(owner, f, s);
  const slack = f < o.transfer ? 0 : 1 - rigRamp((f - o.transfer) / 6);
  if (slack && from.blocking[o.giver] && from.blocking[o.receiver])  // absorb any small miss between the two palms
    base = rigSum(base, palm(o.giver, o.transfer, from), slack, palm(o.receiver, o.transfer, from), -slack);

  const yaw = rigHeading(s, f, o), fw = [Math.cos(yaw * RAD), Math.sin(yaw * RAD), 0], rt = [fw[1], -fw[0], 0];
  const stir = 0.05 * Math.sin(TAU * 1.1 * f / plan.fps), size = 0.1;  // metres per unit
  const P = (x, y, z) => rigSum(base, fw, x * size, rt, y * size, [0, 0, 1], (z + 0.35) * size);
  const wing = side => [P(0.4, side * 0.08, 0.4), P(-0.1, side * 0.95, 1.15 + stir), P(-0.4, side * 0.08, 0.4)];
  const faces = [
    [[P(0.36, 0, 0.3), P(0, 0.22, 0.25), P(-0.36, 0, 0.3), P(0, 0, -0.05)], '#c9d0e6'],
    [[P(0.36, 0, 0.3), P(0, -0.22, 0.25), P(-0.36, 0, 0.3), P(0, 0, -0.05)], '#dfe4f3'],
    [[P(0.36, 0, 0.3), P(0, 0.22, 0.25), P(-0.36, 0, 0.3), P(0, 0, 0.55)], '#f4f6fd'],
    [[P(0.15, 0, 0.1), P(1.05, 0, 1.08), P(0.32, 0, 0.45)], '#ffffff'],
    [[P(0.92, 0, 0.92), P(1.05, 0, 1.08), P(1.38, 0, 0.8)], '#e3e8f6'],
    [[P(-0.15, 0, 0.1), P(-1.15, 0, 1.05), P(-0.32, 0, 0.45)], '#eef1fa'],
    [wing(1), '#ffffff'], [wing(-1), '#ffffff'],
  ].map(([pts, color]) => [pts, color, pts.reduce((sum, p) => sum + L.view(p)[2], 0) / pts.length]).sort((a, b) => b[2] - a[2]);
  const mid = L.view(base)[2];
  if (mid <= NEAR) return;
  const fold = rigClamp(0.006 * L.k / mid, 0.7, 2);
  for (const [pts] of faces) strip([...pts, pts[0]], RIG.ink, fold + 2.4);
  for (const [pts, color] of faces) { poly(pts, color); strip([...pts, pts[0]], '#9aa3bf', fold); }
}
/* The crane keeps the giver's heading from the moment of the transfer, so changing hands never spins it. */
function rigHeading(s, f, o) {
  const shot = f < o.transfer ? s : shotAt(o.transfer);
  return shot.blocking[o.giver] ? actorAt(shot, o.giver, Math.min(f, o.transfer)).facing : 0;
}

/* Lit door, handle and the crane's shadow sliding onto it. */
function rigDoor({s, f, L, c, strip, poly}, o) {
  const door = plan.set.props.find(p => p.id === o.door);
  if (!door) return;
  const Z = [0, 0, 1], a = [...door.a, 0], span = [door.b[0] - door.a[0], door.b[1] - door.a[1], 0], long = Math.hypot(...span);
  const t = rigUnit(span), high = door.height, sun = plan.lights[s.light].key.color;
  let n = [-t[1], t[0], 0];
  if (rigDot(rigSum(c.pos, a, -1), n) < 0) n = n.map(v => -v);
  const at = (x, z) => rigSum(a, t, x * long, Z, z * high), wide = (p, m) => Math.max(1.5, m * L.k / Math.max(NEAR, L.view(p)[2]));
  const box = (x0, x1, z0, z1) => [at(x0, z0), at(x1, z0), at(x1, z1), at(x0, z1)];
  const ring = (pts, color, m) => strip([...pts, pts[0]], color, wide(pts[0], m));
  poly(box(0, 1, 0, 1), shade(sun, 0.5));
  ring(box(0, 1, 0, 1), shade(sun, 0.26), 0.045);
  ring(box(0.16, 0.84, 0.62, 0.92), shade(sun, 0.4), 0.018);
  ring(box(0.16, 0.84, 0.08, 0.4), shade(sun, 0.4), 0.018);

  const off = rigDot(rigSum(o.handle, a, -1), n), root = rigSum(o.handle, n, -off);
  const inward = rigDot(rigSum(at(0.5, 0), o.handle, -1), t) < 0 ? -1 : 1, lever = [root, o.handle, rigSum(o.handle, t, inward * 0.11)];
  poly([[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, z]) => rigSum(root, t, x * 0.032, Z, z * 0.09)), '#3b3f50');
  strip(lever, RIG.ink, wide(o.handle, 0.026) + 2.4);
  strip(lever, '#e6e0d0', wide(o.handle, 0.026));

  const u = rigRamp((f - o.appear + 10) / 10);
  if (!u) return;
  const side = rigDot(rigSum(o.shadow, o.handle, -1), t) < 0 ? -1 : 1, yaw = rigHeading(s, f, o) * RAD;
  const flip = Math.cos(yaw) * t[0] + Math.sin(yaw) * t[1] < 0 ? -1 : 1;
  const mid = rigSum(o.shadow, t, side * 0.16 * (1 - u), Z, -0.06 * (1 - u));
  const shape = [[-1.15, 1.05], [-0.4, 0.46], [-0.15, 1.35], [0.4, 0.46], [0.93, 0.93], [1.05, 1.1], [1.4, 0.8], [1.03, 0.86], [0.35, 0.1], [0, -0.1], [-0.35, 0.1]];
  poly(shape.map(([x, z]) => rigSum(mid, t, (x - 0.12) * flip * 0.11, Z, (z - 0.62) * 0.11)), 'rgba(16,18,34,' + (0.85 * u).toFixed(3) + ')');
}

/* Called twice per frame: background = true before the actors, false after them. */
function drawOffering(view, background) {
  if (plan.offering) (background ? rigDoor : rigCrane)(view, plan.offering);
}
