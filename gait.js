/* Gait: where the feet are. Embedded after actorAt; uses plan, poses, EASE, mix, turn, actorAt, RAD, TAU.
   Steps are planned once per actor from the blocking, then read back at any frame, so scrubbing in any
   order gives the same picture. Progress is counted in steps: distance walked plus angle turned. A foot
   only moves during its own swing. Between swings it is a fixed world point. Lengths are fractions of
   body height unless noted. Running and braking keep the original time-driven leg pose. */
const GAIT = {
  step: 0.45,     // longest gap between successive footfalls
  pivot: 60,      // most degrees of turn per step
  settle: 0.25,   // a stance change bigger than this needs recovery steps
  contact: 0.08,  // share of each step, at both ends, with both feet down
  limb: 0.243,    // thigh and shin
  wide: 0.05, ankle: 0.025, foot: 0.07, lift: 0.06, sway: 0.02, tilt: 0.008,
};
const gaitTakes = new Map();  // cast id -> Map(shot id -> take)

const gaitLunge = (q, side) => q.plant * (0.16 + side * 0.08);
function gaitPoint(a, fw, rt, z) {
  const H = a.who.height, c = Math.cos(a.facing * RAD), n = Math.sin(a.facing * RAD);
  return [a.pos[0] + (c * fw + n * rt) * H, a.pos[1] + (n * fw - c * rt) * H, z * H];
}
/* A foot resting in its place under body state a. */
function gaitPlant(a, side) {
  const lunge = gaitLunge(a.q, side), at = gaitPoint(a, lunge, side * GAIT.wide, GAIT.ankle);
  return {at, toeZ: at[2], yaw: a.facing, lunge};
}
function gaitProgress(spans, f) {
  let done = 0;
  for (const p of spans) {
    const u = Math.max(0, Math.min(1, (f - p.a.frame) / (p.b.frame - p.a.frame)));
    done += p.cost * EASE[p.b.ease || 'linear'](u);
  }
  return done;
}
/* Inverse of gaitProgress, which never decreases. */
function gaitFrame(spans, goal) {
  let lo = spans[0].a.frame, hi = spans[spans.length - 1].b.frame;
  for (let i = 0; i < 40; i++) {
    const mid = (lo + hi) / 2;
    if (gaitProgress(spans, mid) < goal) lo = mid; else hi = mid;
  }
  return hi;
}

/* A take is a run of shots across which the actor never jumps, so footing carries through the cuts. */
function gaitBuild(id) {
  const byShot = new Map(), H = plan.cast[id].height;
  let take = null, end = null;
  for (const s of plan.shots) {
    const track = s.blocking[id];
    if (!track) { end = null; continue; }
    const k0 = track.start;
    const joined = end && Math.hypot(k0.pos[0] - end.pos[0], k0.pos[1] - end.pos[1]) < 1e-6
      && Math.abs(turn(end.facing, k0.facing, 1) - end.facing) < 1e-6;
    if (!joined) take = {spans: [], bouts: []};
    byShot.set(s.id, take);
    end = track.end;
    const ks = [{...k0, frame: s.start_frame}, ...(track.via || []), {...track.end, frame: s.end_frame}];
    for (let i = 1; i < ks.length; i++) {
      const a = ks[i - 1], b = ks[i], spin = turn(a.facing, b.facing, 1) - a.facing;
      const dist = Math.hypot(b.pos[0] - a.pos[0], b.pos[1] - a.pos[1]);
      const lunge = Math.abs(poses[b.pose].plant - poses[a.pose].plant);
      const cost = dist / (GAIT.step * H) + Math.abs(spin) / GAIT.pivot + (lunge > GAIT.settle ? lunge : 0);
      take.spans.push({s, a, b, spin, dist, cost: cost < 1e-6 ? 0 : cost});
    }
  }
  for (const t of new Set(byShot.values())) gaitSteps(id, t);
  return byShot;
}
function gaitSteps(id, take) {
  const {spans, bouts} = take;
  const body = f => actorAt((spans.find(p => f <= p.b.frame) || spans[spans.length - 1]).s, id, f);
  const first = body(spans[0].a.frame);
  const feet = {'1': gaitPlant(first, 1), '-1': gaitPlant(first, -1)};
  take.feet = {...feet};
  spans.forEach((p, i) => {
    if (!p.cost) return;
    if (!i || !spans[i - 1].cost) bouts.push({spans: [], steps: []});
    bouts[bouts.length - 1].spans.push(p);
  });
  let side = 1;
  for (const b of bouts) {
    const stop = b.spans[b.spans.length - 1].b.frame, total = gaitProgress(b.spans, stop);
    const n = Math.ceil(total - 1e-9), gap = total / n;
    const spin = b.spans.reduce((sum, p) => sum + p.spin, 0);
    if (spin && b.spans.every(p => p.dist < 1e-6)) side = spin < 0 ? 1 : -1;  // open the inside foot first
    // Footfalls land every `gap` along the path; the extra last step brings the trailing foot level.
    // The body is midway between two footfalls when the feet swap jobs.
    for (let i = 1; i <= n + 1; i++) {
      const lo = i === 1 ? 0 : (i - 1.5) * gap, hi = i > n ? total : (i - 0.5) * gap, hold = GAIT.contact * (hi - lo);
      const to = gaitPlant(body(i < n ? gaitFrame(b.spans, i * gap) : stop), side);
      b.steps.push({side, lo: lo + hold, hi: hi - hold, from: feet[side], to});
      feet[side] = to;
      side = -side;
    }
  }
}

/* The original run and brake pose: cadence follows time, not distance. */
function gaitDash(f, a) {
  const q = a.q, phase = f / plan.fps * TAU * 1.45, swing = Math.sin(phase) * q.stride;
  const hip = 0.5 - 0.1 * q.crouch + Math.abs(Math.cos(phase)) * q.stride * 0.03;
  return {hip, swing, legs: [1, -1].map(side => {
    const m = side * swing, rt = side * GAIT.wide;
    const fw = m * 0.3 + gaitLunge(q, side), z = GAIT.ankle + Math.max(0, -m) * 0.17;
    return {side, hip: gaitPoint(a, 0, rt, hip),
      knee: gaitPoint(a, fw / 2 + 0.03 + 0.08 * q.crouch + 0.1 * Math.abs(m), rt, (hip + z) / 2 + 0.02),
      ankle: gaitPoint(a, fw, rt, z), toe: gaitPoint(a, fw + GAIT.foot, rt, z)};
  })};
}

function gaitAt(s, id, f, a) {
  if (!gaitTakes.has(id)) gaitTakes.set(id, gaitBuild(id));
  const take = gaitTakes.get(id).get(s.id), H = a.who.height, feet = {...take.feet};
  let airSide = 0, air = 0;
  for (const b of take.bouts) {
    const p = gaitProgress(b.spans, f);
    if (p <= 0) break;
    for (const {side, lo, hi, from, to} of b.steps) {
      if (p <= lo) break;
      if (p >= hi) { feet[side] = to; continue; }
      const v = (p - lo) / (hi - lo), e = EASE.smooth(v), up = Math.sin(Math.PI * v);
      const reach = Math.hypot(to.at[0] - from.at[0], to.at[1] - from.at[1]) / H;
      const size = Math.min(1, reach / 0.4 + Math.abs(turn(from.yaw, to.yaw, 1) - from.yaw) / 120);
      const at = mix(from.at, to.at, e), ground = at[2], lift = GAIT.lift * size * H;
      at[2] += lift * up;
      // Heel peels off first and lands first.
      feet[side] = {at, toeZ: ground + lift * (up - Math.sin(TAU * v) / 2), yaw: turn(from.yaw, to.yaw, e), lunge: mix(from.lunge, to.lunge, e)};
      airSide = side; air = size * up;
    }
  }

  // Weight moves over the support foot, and the pelvis sinks when the legs are spread so they never stretch.
  const shift = -airSide * GAIT.sway * air, socket = side => gaitPoint(a, 0, side * GAIT.wide + shift, 0);
  let hip = 0.5 - 0.1 * a.q.crouch;
  for (const side of [1, -1]) {
    const at = feet[side].at, o = socket(side), d = Math.hypot(at[0] - o[0], at[1] - o[1]) / H;
    hip = Math.min(hip, at[2] / H + Math.sqrt(Math.max(0, 4 * GAIT.limb ** 2 - d * d)));
  }
  hip = Math.max(0.34, hip);

  const fwd = [Math.cos(a.facing * RAD), Math.sin(a.facing * RAD), 0];
  const ahead = side => ((feet[side].at[0] - a.pos[0]) * fwd[0] + (feet[side].at[1] - a.pos[1]) * fwd[1]) / H - feet[side].lunge;
  const walk = {hip, swing: Math.max(-1, Math.min(1, (ahead(1) - ahead(-1)) / 0.6)), legs: [1, -1].map(side => {
    const {at, toeZ, yaw} = feet[side], o = socket(side);
    o[2] = (hip - (side === airSide ? GAIT.tilt * air : 0)) * H;
    // Two equal bones: the knee sits off the middle of the hip-ankle line, toward the front.
    const d = at.map((v, i) => v - o[i]), len = Math.hypot(...d), along = (fwd[0] * d[0] + fwd[1] * d[1]) / (len * len);
    const out = fwd.map((v, i) => v - d[i] * along), bend = Math.sqrt(Math.max(0, (GAIT.limb * H) ** 2 - len * len / 4)) / Math.hypot(...out);
    return {side, hip: o, knee: o.map((v, i) => v + d[i] / 2 + out[i] * bend), ankle: [...at],
      toe: [at[0] + Math.cos(yaw * RAD) * GAIT.foot * H, at[1] + Math.sin(yaw * RAD) * GAIT.foot * H, toeZ]};
  })};

  // 1 for run, brake and the blend between them; 0 for stand, signal and winded.
  const w = Math.max(0, Math.min(1, (a.q.stride + a.q.plant - 0.3) / 0.7));
  if (!w) return walk;
  const dash = gaitDash(f, a);
  return {hip: mix(walk.hip, dash.hip, w), swing: mix(walk.swing, dash.swing, w), legs: walk.legs.map((l, i) => {
    const r = dash.legs[i];
    return {side: l.side, hip: mix(l.hip, r.hip, w), knee: mix(l.knee, r.knee, w), ankle: mix(l.ankle, r.ankle, w), toe: mix(l.toe, r.toe, w)};
  })};
}
