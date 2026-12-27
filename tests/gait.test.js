// Run with: node --test tests/gait.test.js
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.join(__dirname, '..');
const read = name => fs.readFileSync(path.join(root, name), 'utf8');
const crane = JSON.parse(read('examples/paper_crane.json'));
const courierPlan = JSON.parse(read('examples/crossing_guard.json'));

// Use the board's real poses and motion code, not copies of them.
const py = read('director.py');
const motion = py.match(/const EASE =[\s\S]*?function actorAt[\s\S]*?\n\}/)[0];
const poses = JSON.parse(py.match(/^POSES = (\{[\s\S]*?\n\})/m)[1].replace(/,(\s*\})/g, '$1'));
const load = plan => {
  const api = new Function('plan', 'poses', `'use strict'; const RAD = Math.PI / 180, TAU = Math.PI * 2;
    ${motion}\n${read('gait.js')}\nreturn {gaitAt, actorAt};`)(plan, poses);
  return (id, f, s = plan.shots.find(x => f < x.end_frame) || plan.shots.at(-1)) => {
    const a = api.actorAt(s, id, f);
    return {...api.gaitAt(s, id, f, a), a, H: a.who.height};
  };
};

const JOINTS = ['hip', 'knee', 'ankle', 'toe'];
const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
const near = (a, b, msg, tol = 1e-9) => assert.ok(Math.abs(a - b) <= tol, `${msg}: ${a} vs ${b}`);
const range = (from, to, by = 1) => Array.from({length: Math.round((to - from) / by) + 1}, (_, i) => from + i * by);
const moved = (p, q, i) => Math.max(dist(p.legs[i].ankle, q.legs[i].ankle), dist(p.legs[i].toe, q.legs[i].toe));
const airborne = (g, i) => g.legs[i].ankle[2] > 0.025 * g.H + 1e-6;

/** Sides in the order they swing. Fails if both feet are ever off the ground or moving together. */
function swings(at, id, from, to, by) {
  const order = [];
  let prev = null;
  for (const f of range(from, to, by)) {
    const g = at(id, f);
    assert.deepEqual(g.legs.map(l => l.side), [1, -1]);
    assert.ok(!(airborne(g, 0) && airborne(g, 1)), `both feet up at ${f}`);
    if (prev) assert.ok(Math.min(moved(prev, g, 0), moved(prev, g, 1)) < 1e-9, `support foot slid at ${f}`);
    g.legs.forEach((l, i) => {
      if (airborne(g, i)) {
        if (order.at(-1) !== l.side) order.push(l.side);
      } else if (prev && !airborne(prev, i)) {
        assert.ok(moved(prev, g, i) < 1e-9, `grounded foot ${l.side} slid at ${f}`);
      }
      assert.ok(l.toe[2] >= 0.025 * g.H - 1e-9, `toe underground at ${f}`);
      near(dist(l.hip, l.knee), 0.243 * g.H, `thigh length at ${f}`);
      near(dist(l.knee, l.ankle), 0.243 * g.H, `shin length at ${f}`);
    });
    prev = g;
  }
  return order;
}
function restsUnderBody(g) {
  for (const k of [0, 1]) near((g.legs[0].ankle[k] + g.legs[1].ankle[k]) / 2, g.a.pos[k], 'stance centre');
  for (const l of g.legs) {
    near(l.toe[0] - l.ankle[0], Math.cos(g.a.facing * Math.PI / 180) * 0.07 * g.H, 'toe direction x');
    near(l.toe[1] - l.ankle[1], Math.sin(g.a.facing * Math.PI / 180) * 0.07 * g.H, 'toe direction y');
  }
}

test('mechanic walks frames 112 to 148 on planted, alternating feet', () => {
  const at = load(crane), gs = range(112, 148).map(f => at('mechanic', f)), H = gs[0].H;
  const {via} = crane.shots[1].blocking.mechanic;
  const walked = dist(...[112, 148].map(frame => via.find(k => k.frame === frame).pos));
  assert.ok(walked > 1, `the walk is ${walked} m`);
  assert.deepEqual(swings(at, 'mechanic', 112, 148, 1), [1, -1, 1]);
  assert.deepEqual(swings(at, 'mechanic', 112, 148, 0.1), [1, -1, 1]);
  restsUnderBody(gs[0]);
  restsUnderBody(gs.at(-1));
  for (const i of [0, 1]) {
    near(dist(gs[0].legs[i].ankle, gs.at(-1).legs[i].ankle), walked, 'each foot covers the walk');
    const lift = Math.max(...gs.map(g => g.legs[i].ankle[2])) / H - 0.025;
    assert.ok(lift > 0.03 && lift < 0.08, `lift ${lift}`);
  }
  const swing = gs.map(g => g.swing), hips = gs.map(g => g.hip);
  assert.ok(Math.max(...swing) > 0.4 && Math.min(...swing) < -0.4, 'arms get both directions');
  near(swing[0], 0, 'swing at rest');
  near(swing.at(-1), 0, 'swing after closing');
  const bob = Math.max(...hips) - Math.min(...hips);
  assert.ok(bob > 0.01 && bob < 0.07, `hip bob ${bob}`);  // about 0.064 at this near-full 0.45 H step
  for (const g of gs) {
    const up = g.legs.findIndex((l, i) => l.ankle[2] > 0.05 * H);
    if (up < 0) continue;
    const n = g.a.facing * Math.PI / 180;  // hips sit toward the support foot
    const right = [0, 1].map(k => (g.legs[0].hip[k] + g.legs[1].hip[k]) / 2 - g.a.pos[k]);
    assert.ok((right[0] * Math.sin(n) - right[1] * Math.cos(n)) * g.legs[up].side < 0, 'weight over support foot');
  }
  gs.slice(1).forEach((g, i) => g.legs.forEach((l, j) => JOINTS.forEach(k =>
    assert.ok(dist(l[k], gs[i].legs[j][k]) < 0.25, `${k} pops at ${113 + i}`))));
});

test('mechanic turns by stepping, straight through the cut', () => {
  const at = load(crane);
  assert.deepEqual(swings(at, 'mechanic', 60, 100, 0.05), [1, -1, 1, -1]);  // clockwise: right foot opens
  restsUnderBody(at('mechanic', 98));  // the turn's last key
  const [out, into] = crane.shots.map(s => at('mechanic', 72, s));
  out.legs.forEach((l, i) => JOINTS.forEach(k => near(dist(l[k], into.legs[i][k]), 0, `${k} at the cut`)));
});

test('any scene: turn into a walk with no slide', () => {
  const key = (pos, facing, more) => ({pos, facing, pose: 'stand', ...more});
  const plan = {fps: 24, cast: {walker: {height: 1.7}}, shots: [{id: 'a', start_frame: 0, end_frame: 100, blocking: {walker: {
    start: key([0, 0], 90),
    via: [key([0, 0], 0, {frame: 20}), key([3, 0], 0, {frame: 90, ease: 'smooth'})],
    end: key([3, 0], 0),
  }}}]};
  const at = load(plan), order = swings(at, 'walker', 0, 100, 0.1);
  assert.equal(order.length, 7);
  order.slice(1).forEach((side, i) => assert.equal(side, -order[i]));
  restsUnderBody(at('walker', 95));
});

test('standing actors keep their feet still while they gesture', () => {
  for (const [plan, id] of [[courierPlan, 'guard'], [crane, 'colleague']]) {
    const at = load(plan), first = at(id, 0);
    for (const f of range(1, plan.total_frames - 1)) {
      const g = at(id, f);
      assert.ok(moved(first, g, 0) + moved(first, g, 1) < 1e-9, `${id} slid at ${f}`);
    }
  }
});

/** The leg pose the board drew before gait.js. */
function original(f, fps, a) {
  const q = a.q, H = a.who.height, phase = f / fps * Math.PI * 2 * 1.45, swing = Math.sin(phase) * q.stride;
  const c = Math.cos(a.facing * Math.PI / 180), n = Math.sin(a.facing * Math.PI / 180);
  const J = (fw, rt, z) => [a.pos[0] + (c * fw + n * rt) * H, a.pos[1] + (n * fw - c * rt) * H, z * H];
  const hip = 0.5 - 0.1 * q.crouch + Math.abs(Math.cos(phase)) * q.stride * 0.03;
  return {hip, swing, legs: [1, -1].map(side => {
    const m = side * swing, foot = [m * 0.3 + q.plant * (0.16 + side * 0.08), 0.025 + Math.max(0, -m) * 0.17];
    return {hip: J(0, side * 0.05, hip), knee: J(foot[0] / 2 + 0.03 + 0.08 * q.crouch + 0.1 * Math.abs(m), side * 0.05, (hip + foot[1]) / 2 + 0.02),
      ankle: J(foot[0], side * 0.05, foot[1]), toe: J(foot[0] + 0.07, side * 0.05, foot[1])};
  })};
}

test('courier runs and brakes exactly as before, then settles on the same marks', () => {
  const at = load(courierPlan);
  for (const f of range(0, 191)) {
    const g = at('courier', f), was = original(f, courierPlan.fps, g.a);
    const same = f <= 132 ? JOINTS : f >= 148 ? ['ankle', 'toe'] : [];
    if (same.length) {
      near(g.hip, was.hip, `hip height at ${f}`);
      near(g.swing, was.swing, `swing at ${f}`);
    }
    g.legs.forEach((l, i) => {
      same.forEach(k => near(dist(l[k], was.legs[i][k]), 0, `${k} at ${f}`));
      JOINTS.forEach(k => assert.ok(l[k].every(Number.isFinite), `${k} at ${f}`));
      assert.ok(l.ankle[2] >= 0.025 * g.H - 1e-9, `foot underground at ${f}`);
    });
  }
});

test('scrubbing in any order gives the same frame', () => {
  for (const plan of [courierPlan, crane]) for (const id of Object.keys(plan.cast)) {
    const forward = load(plan), jumpy = load(plan), frames = range(0, plan.total_frames - 1);
    const want = frames.map(f => forward(id, f));
    for (const i of frames) {
      const f = (i * 77 + 50) % plan.total_frames;
      assert.deepEqual(jumpy(id, f), want[f]);
    }
  }
});
