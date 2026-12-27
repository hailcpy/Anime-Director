#!/usr/bin/env python3
"""Anime-Director: check a shot plan (JSON) and render a self-contained animatic.

    python director.py examples/crossing_guard.json --out build

Exit codes: 0 = board written, 1 = the plan has problems, 2 = file or usage error.
Nothing is written unless the whole plan passes.

ASSUMPTIONS
- World units are metres: x = right along the set, y = away from the default camera, z = up.
  Angles are degrees counter-clockwise from +x (0 = right, 90 = away, 180 = left).
- A shot covers [start_frame, end_frame). Its "end" pose is the state AT end_frame, the
  instant of the cut, so it must equal the next shot's "start" pose. Beat frames are
  absolute film frames, and so are "via" keys and framing windows.
- "ease" on a key shapes the move ARRIVING at that key. The default is linear.
- The camera is a pinhole with no roll. "fov" is horizontal.
- The 180-degree line is the plan's explicit "axis"; it is not inferred. As a second guard,
  the left/right screen order of visible cast is compared across each cut.
- Performers are upright and their feet are on z = 0. Framing checks use head and chest only.
  Occlusion, arm reach and the truth of free text (prompts, notes) are not checked.
- "acting" (optional) holds hand, gaze and blink tracks per cast id, in film frames. Values ease
  smoothly between keys and hold before the first and after the last. Hands are world positions.
- "offering" (optional) is a paper crane passed between right palms at its "transfer" frame.
- gait.js and rig.js sit beside this file and are embedded in the board.
- A deliberate discontinuity must be listed in the incoming shot's "declared_breaks".
- Reference slots are descriptions. Their "file" value is never opened.
- Extra keys are rejected to catch typos, except keys starting with "x_".
"""
import argparse
import html
import json
import math
import re
import reprlib
import sys
from pathlib import Path

MAX_SPEED = 9.0          # m/s, a very fast human sprint
MAX_TURN = 720.0         # deg/s for body or head
MIN_REACTION = 4         # frames between one person's cue and another's response
JUMP_TOLERANCE = 0.15    # metres across a cut
TURN_TOLERANCE = 20.0    # degrees across a cut
LOOK_TOLERANCE = 15.0    # degrees off target on an attention beat
SAFE = 0.95              # usable part of the half-frame
MIN_FIGURE = 0.08        # smallest readable figure, as a fraction of frame height
NEAR = 0.1               # near plane, metres
PALM_TOLERANCE = 0.01    # metres between the two palms at a transfer
SCRIPTS = [Path(__file__).resolve().with_name(name) for name in ("gait.js", "rig.js")]  # in load order

EASES = {
    "linear": lambda u: u,
    "smooth": lambda u: u * u * (3 - 2 * u),
    "in": lambda u: u * u,
    "out": lambda u: 1 - (1 - u) ** 2,
}
PEAK = {"linear": 1.0, "smooth": 1.5, "in": 2.0, "out": 2.0}  # peak / average speed

# Joint parameters blended between keys. The browser draws figures from these.
POSES = {
    "stand":  {"lean": 0.00, "crouch": 0.0, "stride": 0, "plant": 0.0, "arm": 0, "breath": 0.4},
    "run":    {"lean": 0.28, "crouch": 0.3, "stride": 1, "plant": 0.0, "arm": 0, "breath": 0.0},
    "brake":  {"lean": -0.3, "crouch": 0.9, "stride": 0, "plant": 1.0, "arm": 0, "breath": 0.0},
    "signal": {"lean": 0.00, "crouch": 0.0, "stride": 0, "plant": 0.2, "arm": 1, "breath": 0.4},
    "winded": {"lean": 0.16, "crouch": 0.3, "stride": 0, "plant": 0.3, "arm": 0, "breath": 1.6},
}


class PlanError(Exception):
    """The plan is unusable. `problems` holds one readable line per fault."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


# --- Stage 1: shape -----------------------------------------------------------------
# Each spec is a function (value, path, errs) that appends readable messages to errs.

def _num(lo=-1000, hi=1000, whole=False):
    def check(v, path, errs):
        ok = type(v) is int or (not whole and type(v) is float and math.isfinite(v))
        if not ok or not lo <= v <= hi:
            kind = "a whole number" if whole else "a number"
            errs.append(f"{path}: expected {kind} from {lo} to {hi}, got {reprlib.repr(v)}")
    return check


def _text(pattern=None, hint="non-empty text"):
    def check(v, path, errs):
        if type(v) is not str or not v.strip() or (pattern and not re.fullmatch(pattern, v)):
            errs.append(f"{path}: expected {hint}, got {reprlib.repr(v)}")
    return check


def _choice(*options):
    def check(v, path, errs):
        if type(v) is not str or v not in options:
            errs.append(f"{path}: expected one of {', '.join(options)}, got {reprlib.repr(v)}")
    return check


def _maybe(spec):
    return lambda v, path, errs: None if v is None else spec(v, path, errs)


def _list(spec, lo=0, hi=500):
    def check(v, path, errs):
        if type(v) is not list or not lo <= len(v) <= hi:
            size = f"{lo}" if lo == hi else f"{lo} to {hi}"
            errs.append(f"{path}: expected a list of {size} items, got {reprlib.repr(v)}")
            return
        for i, item in enumerate(v):
            spec(item, f"{path}[{i}]", errs)
    return check


def _map(spec, lo=1):
    def check(v, path, errs):
        if type(v) is not dict or len(v) < lo:
            errs.append(f"{path}: expected an object with at least {lo} entries, got {reprlib.repr(v)}")
            return
        for key, item in v.items():
            ID(key, f"{path} key", errs)
            spec(item, f"{path}.{key}", errs)
    return check


def _obj(required, optional=None):
    known = {**required, **(optional or {})}

    def check(v, path, errs):
        if type(v) is not dict:
            errs.append(f"{path}: expected an object, got {reprlib.repr(v)}")
            return
        for key in required:
            if key not in v:
                errs.append(f"{path}: missing \"{key}\"")
        for key, item in v.items():
            if key in known:
                known[key](item, f"{path}.{key}", errs)
            elif not key.startswith("x_"):
                errs.append(f"{path}: unknown key {reprlib.repr(key)} (prefix extensions with x_)")
    return check


TEXT = _text()
ID = _text(r"[a-z][a-z0-9_]*", "an id like night_guard")
COLOR = _text(r"#[0-9a-fA-F]{6}", "a colour like #ffb35c")
FRAME = _num(0, 20000, whole=True)
VEC2, VEC3 = _list(_num(), 2, 2), _list(_num(), 3, 3)
EASE = _choice(*EASES)

_POSE = {"pos": VEC2, "facing": _num(-360, 360), "pose": _choice(*POSES)}
_POSE_OPT = {"look": _num(-360, 360), "ease": EASE}
_EDGE = _obj({**_POSE, "state": _map(TEXT, 0)}, _POSE_OPT)
_CAM = {"pos": VEC3, "look_at": VEC3, "fov": _num(10, 120)}

SHOT = _obj({
    "id": ID, "title": TEXT, "start_frame": FRAME, "end_frame": FRAME,
    "action": TEXT, "prompt": TEXT, "light": ID, "lighting_note": TEXT,
    "secondary_motion": _list(TEXT, 1), "references": _list(ID),
    "camera": _obj({"note": TEXT, "start": _obj(_CAM), "end": _obj(_CAM, {"ease": EASE})},
                   {"via": _list(_obj({"frame": FRAME, **_CAM}, {"ease": EASE}))}),
    "framing": _list(_obj({"cast": ID, "from_frame": FRAME, "to_frame": FRAME}), 1),
    "blocking": _map(_obj({"start": _EDGE, "end": _EDGE},
                          {"via": _list(_obj({"frame": FRAME, **_POSE}, _POSE_OPT))})),
    "beats": _list(_obj({"id": ID, "frame": FRAME, "who": ID, "note": TEXT,
                         "kind": _choice("action", "attention")},
                        {"target": ID, "after": ID}), 1),
}, {
    "cut_in": _obj({"type": _choice("cut"), "on": TEXT, "note": TEXT}),
    "declared_breaks": _list(_obj({"type": _choice("jump", "axis", "light", "state"),
                                   "reason": TEXT}, {"cast": ID})),
})

_HAND = _list(_obj({"frame": FRAME, "pos": VEC3, "grip": _choice("open", "hold", "relax"),
                    "weight": _num(0, 1)}), 1)
ACTING = _obj({}, {
    "right": _HAND, "left": _HAND, "blink": _list(FRAME),
    "gaze": _list(_obj({"frame": FRAME, "pitch": _num(-90, 90), "yaw": _num(-360, 360)}), 1),
})
OFFERING = _obj({"kind": _choice("crane"), "giver": ID, "receiver": ID, "transfer": FRAME,
                 "door": ID, "handle": VEC3, "shadow": VEC3, "appear": FRAME})

PLAN = _obj({
    "schema_version": _num(1, 1, whole=True), "title": TEXT, "logline": TEXT,
    "fps": _num(1, 120, whole=True), "duration_seconds": _num(0.04, 1000),
    "total_frames": _num(1, 20000, whole=True), "aspect": _list(_num(1, 100), 2, 2),
    "cast": _map(_obj({"name": TEXT, "height": _num(0.3, 5), "color": COLOR,
                       "silhouette": _choice("plain", "pack", "cap"), "description": TEXT})),
    "set": _obj({"bounds": _list(_num(), 4, 4), "notes": TEXT,
                 "props": _list(_obj({"id": ID, "type": _choice("barrier", "kerb", "facade"),
                                      "a": VEC2, "b": VEC2, "height": _num(0, 100),
                                      "label": TEXT}))}),
    "axis": _obj({"a": VEC2, "b": VEC2, "note": TEXT}),
    "lights": _map(_obj({"key": _obj({"label": TEXT, "pos": VEC3, "color": COLOR,
                                      "kelvin": _num(1000, 20000)}),
                         "fill": _obj({"label": TEXT, "color": COLOR,
                                       "kelvin": _num(1000, 20000)}), "note": TEXT})),
    "reference_slots": _list(_obj({"id": ID, "brief": TEXT, "file": _maybe(TEXT),
                                   "role": _choice("character", "location", "prop", "style", "light")},
                                  {"cast": ID})),
    "shots": _list(SHOT, 1),
}, {"acting": _map(ACTING, 0), "offering": OFFERING})


# --- Motion and projection ----------------------------------------------------------

def keys_for(track, shot):
    return [{**track["start"], "frame": shot["start_frame"]}, *track.get("via", []),
            {**track["end"], "frame": shot["end_frame"]}]


def _span(keys, frame):
    for a, b in zip(keys, keys[1:]):
        if frame <= b["frame"]:
            break
    u = (frame - a["frame"]) / (b["frame"] - a["frame"])
    return a, b, EASES[b.get("ease", "linear")](u)


def _mix(a, b, u):
    return [x + (y - x) * u for x, y in zip(a, b)]


def _turn(a, b):
    """Signed shortest turn from angle a to angle b."""
    return (b - a + 180) % 360 - 180


def _look(key):
    return key.get("look", key["facing"])


def actor_at(shot, cast_id, frame):
    a, b, u = _span(keys_for(shot["blocking"][cast_id], shot), frame)
    return {"pos": _mix(a["pos"], b["pos"], u),
            "facing": a["facing"] + _turn(a["facing"], b["facing"]) * u,
            "look": _look(a) + _turn(_look(a), _look(b)) * u}


def hand_at(keys, frame):
    """Hand target, smooth between keys and held outside them."""
    a = next((k for k in reversed(keys) if k["frame"] <= frame), keys[0])
    b = next((k for k in keys if k["frame"] >= frame), keys[-1])
    gap = b["frame"] - a["frame"]
    u = EASES["smooth"]((frame - a["frame"]) / gap) if gap > 0 else 0
    return {"pos": _mix(a["pos"], b["pos"], u), "weight": a["weight"] + (b["weight"] - a["weight"]) * u}


def camera_at(shot, frame):
    a, b, u = _span(keys_for(shot["camera"], shot), frame)
    return {"pos": _mix(a["pos"], b["pos"], u), "look_at": _mix(a["look_at"], b["look_at"], u),
            "fov": a["fov"] + (b["fov"] - a["fov"]) * u}


def project(cam, point, aspect):
    """World point -> (x, y, depth), x and y in -1..1 inside the frame. None if behind."""
    f = [t - p for t, p in zip(cam["look_at"], cam["pos"])]
    size, flat = math.hypot(*f), math.hypot(f[0], f[1])
    fx, fy, fz = (c / size for c in f)
    rx, ry = f[1] / flat, -f[0] / flat
    ux, uy, uz = ry * fz, -rx * fz, rx * fy - ry * fx
    dx, dy, dz = (p - c for p, c in zip(point, cam["pos"]))
    depth = dx * fx + dy * fy + dz * fz
    if depth <= NEAR:
        return None
    half = depth * math.tan(math.radians(cam["fov"] / 2))
    return ((dx * rx + dy * ry) / half,
            (dx * ux + dy * uy + dz * uz) / half * aspect[0] / aspect[1], depth)


def _cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _hits(p, q, a, b):
    """True when the move p->q reaches or crosses the wall a-b."""
    return _cross(p, q, a) * _cross(p, q, b) < 0 and _cross(a, b, p) * _cross(a, b, q) <= 0


# --- Stage 2: names and timing ------------------------------------------------------

def _where(shot):
    return f"shot \"{shot['id']}\""


def _check_links(plan):
    errs, cast, shots = [], plan["cast"], plan["shots"]
    props = {p["id"] for p in plan["set"]["props"]}
    slots = {r["id"] for r in plan["reference_slots"]}
    beats = {b["id"]: b for s in shots for b in s["beats"]}

    def unique(items, what):
        seen = set()
        for item in items:
            if item["id"] in seen:
                errs.append(f"{what} id \"{item['id']}\" is used more than once")
            seen.add(item["id"])

    unique(shots, "shot")
    unique(plan["set"]["props"], "prop")
    unique(plan["reference_slots"], "reference slot")
    unique([b for s in shots for b in s["beats"]], "beat")

    def known_cast(cast_id, where):
        if cast_id not in cast:
            errs.append(f"{where}: unknown cast \"{cast_id}\" (known: {', '.join(cast)})")
            return False
        return True

    for slot in plan["reference_slots"]:
        if "cast" in slot:
            known_cast(slot["cast"], f"reference slot \"{slot['id']}\"")

    total = plan["total_frames"]
    if abs(plan["fps"] * plan["duration_seconds"] - total) > 1e-6:
        errs.append(f"timing: {plan['duration_seconds']} s at {plan['fps']} fps is "
                    f"{plan['fps'] * plan['duration_seconds']:g} frames, but total_frames is {total}")
    x0, y0, x1, y1 = plan["set"]["bounds"]
    if x0 >= x1 or y0 >= y1:
        errs.append("set.bounds: expected [min_x, min_y, max_x, max_y] with min below max")
    if plan["axis"]["a"] == plan["axis"]["b"]:
        errs.append("axis: a and b must be different points")

    def in_set(pos, where):
        if not (x0 <= pos[0] <= x1 and y0 <= pos[1] <= y1):
            errs.append(f"{where}: position {pos} is outside set.bounds")

    cursor = 0
    for i, shot in enumerate(shots):
        where, start, end = _where(shot), shot["start_frame"], shot["end_frame"]
        if start != cursor:
            errs.append(f"{where}: starts at frame {start}, expected {cursor} "
                        f"({'overlap' if start < cursor else 'gap'})")
        cursor = end
        if end <= start:
            errs.append(f"{where}: impossible timing, end_frame {end} is not after start_frame {start}")
            continue
        if ("cut_in" in shot) != (i > 0):
            errs.append(f"{where}: " + ("needs a \"cut_in\" explaining the cut" if i
                                        else "is the first shot, so it cannot have \"cut_in\""))
        if shot["light"] not in plan["lights"]:
            errs.append(f"{where}: unknown light \"{shot['light']}\"")
        for ref in shot["references"]:
            if ref not in slots:
                errs.append(f"{where}: unknown reference slot \"{ref}\"")
        for item in shot.get("declared_breaks", []):
            if "cast" in item:
                known_cast(item["cast"], f"{where} declared_breaks")

        tracks = {"camera": shot["camera"], **{f"blocking.{c}": t for c, t in shot["blocking"].items()}}
        for name, track in tracks.items():
            keys = keys_for(track, shot)
            if any(b["frame"] <= a["frame"] for a, b in zip(keys, keys[1:])):
                errs.append(f"{where} {name}: impossible timing, key frames "
                            f"{[k['frame'] for k in keys]} must strictly increase")
            for key in keys:
                in_set(key["pos"], f"{where} {name} frame {key['frame']}")
        for cast_id in shot["blocking"]:
            known_cast(cast_id, f"{where} blocking")
        for item in shot["framing"]:
            if known_cast(item["cast"], f"{where} framing") and item["cast"] not in shot["blocking"]:
                errs.append(f"{where} framing: \"{item['cast']}\" has no blocking in this shot")
            if not start <= item["from_frame"] < item["to_frame"] <= end:
                errs.append(f"{where} framing: window {item['from_frame']}-{item['to_frame']} "
                            f"does not fit inside {start}-{end}")

        if not any(b["kind"] == "attention" for b in shot["beats"]):
            errs.append(f"{where}: needs at least one attention beat")
        for beat in shot["beats"]:
            at = f"{where} beat \"{beat['id']}\""
            if not start <= beat["frame"] < end:
                errs.append(f"{at}: impossible timing, frame {beat['frame']} is outside {start}-{end - 1}")
            if known_cast(beat["who"], at) and beat["who"] not in shot["blocking"]:
                errs.append(f"{at}: \"{beat['who']}\" has no blocking in this shot")
            target = beat.get("target")
            if beat["kind"] == "attention" and target is None:
                errs.append(f"{at}: an attention beat needs a \"target\"")
            if target is not None and target not in shot["blocking"] and target not in props:
                errs.append(f"{at}: target \"{target}\" is neither blocked cast in this shot nor a prop")
            if target is not None and target == beat["who"]:
                errs.append(f"{at}: cannot target themselves")
            if "after" in beat:
                cause = beats.get(beat["after"])
                if cause is None:
                    errs.append(f"{at}: unknown cause \"{beat['after']}\"")
                    continue
                need = 1 if cause["who"] == beat["who"] else MIN_REACTION
                if beat["frame"] - cause["frame"] < need:
                    errs.append(f"{at}: impossible timing, response at frame {beat['frame']} must come at "
                                f"least {need} frames after its cause \"{cause['id']}\" at {cause['frame']}")
    if cursor != total:
        errs.append(f"timing: shots end at frame {cursor}, but total_frames is {total}")

    def in_space(pos, where):
        in_set(pos, where)
        if pos[2] < 0:
            errs.append(f"{where}: position {pos} is below the ground")

    def in_film(frame, where):
        if frame >= total:
            errs.append(f"{where}: impossible timing, frame {frame} is outside 0-{total - 1}")

    acting = plan.get("acting", {})
    for cast_id, tracks in acting.items():
        known_cast(cast_id, "acting")
        for name in ("right", "left", "gaze", "blink"):
            where, keys = f"acting.{cast_id}.{name}", tracks.get(name, [])
            frames = keys if name == "blink" else [k["frame"] for k in keys]
            if any(b <= a for a, b in zip(frames, frames[1:])):
                errs.append(f"{where}: impossible timing, frames {frames} must strictly increase")
            for frame in frames:
                in_film(frame, where)
            if name in ("right", "left"):
                for key in keys:
                    in_space(key["pos"], f"{where} frame {key['frame']}")

    if "offering" in plan:
        offer = plan["offering"]
        giver, receiver, transfer = offer["giver"], offer["receiver"], offer["transfer"]
        if offer["door"] not in props:
            errs.append(f"offering: unknown door prop \"{offer['door']}\"")
        for name in ("handle", "shadow"):
            in_space(offer[name], f"offering.{name}")
        for name in ("transfer", "appear"):
            in_film(offer[name], f"offering.{name}")
        if offer["appear"] >= transfer:
            errs.append(f"offering: impossible timing, the shadow must appear before the transfer at {transfer}")
        if giver == receiver:
            errs.append("offering: giver and receiver must be different cast")
        palms = []
        for role, cast_id in (("giver", giver), ("receiver", receiver)):
            where = f"offering {role} \"{cast_id}\""
            if not known_cast(cast_id, f"offering.{role}"):
                continue
            for shot in shots:  # the crane is always in one of these two hands
                if cast_id not in shot["blocking"]:
                    errs.append(f"{where}: has no blocking in {_where(shot)}")
            keys = acting.get(cast_id, {}).get("right")
            if not keys:
                errs.append(f"{where}: needs an acting \"right\" track")
                continue
            palm = hand_at(keys, transfer)
            palms.append(palm["pos"])
            if palm["weight"] < 1 - 1e-6:
                errs.append(f"{where}: right hand weight is {palm['weight']:.2f} at transfer frame "
                            f"{transfer}, expected 1")
        if len(palms) == 2 and math.dist(*palms) > PALM_TOLERANCE:
            errs.append(f"offering: right palms are {math.dist(*palms):.2f} m apart at transfer frame {transfer}")
    return errs


# --- Stage 3: geometry and continuity -----------------------------------------------

def _declared(shot, kind, cast_id=None):
    return any(b["type"] == kind and b.get("cast") in (None, cast_id)
               for b in shot.get("declared_breaks", []))


def _check_motion(plan):
    errs, fps = [], plan["fps"]
    walls = [p for p in plan["set"]["props"] if p["type"] != "kerb"]
    for shot in plan["shots"]:
        for cast_id, track in shot["blocking"].items():
            keys = keys_for(track, shot)
            for a, b in zip(keys, keys[1:]):
                at = f"{_where(shot)} {cast_id} frames {a['frame']}-{b['frame']}"
                rate = PEAK[b.get("ease", "linear")] * fps / (b["frame"] - a["frame"])
                speed = math.dist(a["pos"], b["pos"]) * rate
                if speed > MAX_SPEED:
                    errs.append(f"{at}: position jump, move peaks at {speed:.1f} m/s (limit {MAX_SPEED:g})")
                turn = max(abs(_turn(a["facing"], b["facing"])), abs(_turn(_look(a), _look(b)))) * rate
                if turn > MAX_TURN:
                    errs.append(f"{at}: turn peaks at {turn:.0f} deg/s (limit {MAX_TURN:g})")
                for wall in walls:
                    if _hits(a["pos"], b["pos"], wall["a"], wall["b"]):
                        errs.append(f"{at}: path goes through \"{wall['id']}\"")
        for beat in shot["beats"]:
            if beat["kind"] != "attention":
                continue
            me, target = actor_at(shot, beat["who"], beat["frame"]), beat["target"]
            if target in shot["blocking"]:
                goal = actor_at(shot, target, beat["frame"])["pos"]
            else:
                prop = next(p for p in plan["set"]["props"] if p["id"] == target)
                goal = _mix(prop["a"], prop["b"], 0.5)
            bearing = math.degrees(math.atan2(goal[1] - me["pos"][1], goal[0] - me["pos"][0]))
            off = abs(_turn(me["look"], bearing))
            if off > LOOK_TOLERANCE:
                errs.append(f"{_where(shot)} beat \"{beat['id']}\": {beat['who']} looks {off:.0f} deg "
                            f"away from {target} (look should be about {bearing % 360:.0f})")
    return errs


def _check_views(plan):
    """project() divides by the horizontal look distance, so rule out vertical views first."""
    errs = []
    for shot in plan["shots"]:
        for frame in range(shot["start_frame"], shot["end_frame"] + 1):
            cam = camera_at(shot, frame)
            if math.dist(cam["pos"][:2], cam["look_at"][:2]) < 0.05:
                errs.append(f"{_where(shot)} frame {frame}: camera looks straight up or down, so it has "
                            "no screen direction; move look_at sideways")
                break
    return errs


def _check_camera(plan):
    errs, axis, established = [], plan["axis"], 0
    span = math.dist(axis["a"], axis["b"])
    for shot in plan["shots"]:
        where, start, end = _where(shot), shot["start_frame"], shot["end_frame"]
        cams = {f: camera_at(shot, f) for f in range(start, end + 1)}
        reported = _declared(shot, "axis")
        for frame, cam in cams.items():
            offset = _cross(axis["a"], axis["b"], cam["pos"]) / span
            side = 0 if abs(offset) < 0.05 else math.copysign(1, offset)  # 0 = neutral, on the line
            if side and established and side != established and not reported:
                how = "at the cut" if frame == start else "mid-shot"
                errs.append(f"{where} frame {frame}: axis flip, camera crosses the 180-degree line {how}")
                reported = True
            established = side or established
        for item in shot["framing"]:
            height, bad = plan["cast"][item["cast"]]["height"], []
            for frame in range(item["from_frame"], item["to_frame"]):
                pos = actor_at(shot, item["cast"], frame)["pos"]
                head, chest, feet = (project(cams[frame], [*pos, z * height], plan["aspect"])
                                     for z in (1, 0.7, 0))
                if not head or not chest:
                    bad.append((frame, "is behind the camera"))
                elif max(abs(v) for p in (head, chest) for v in p[:2]) > SAFE:
                    bad.append((frame, "has head or chest outside the safe frame"))
                elif feet and (head[1] - feet[1]) / 2 < MIN_FIGURE:
                    bad.append((frame, "is too small to read"))
            if bad:
                errs.append(f"{where} framing: {item['cast']} {bad[0][1]} at frame {bad[0][0]} "
                            f"({len(bad)} bad frames in {item['from_frame']}-{item['to_frame']})")
    return errs


def _check_cuts(plan):
    errs, shots, last = [], plan["shots"], {}
    for i, shot in enumerate(shots):
        where, start = _where(shot), shot["start_frame"]
        for cast_id, track in shot["blocking"].items():
            now = track["start"]
            if cast_id in last:
                was, since = last[cast_id]
                gap = (start - since) / plan["fps"]  # time spent off screen since last seen
                moved = math.dist(was["pos"], now["pos"])
                if not _declared(shot, "jump", cast_id):
                    if moved > JUMP_TOLERANCE + MAX_SPEED * gap:
                        errs.append(f"{where} frame {start}: position jump, {cast_id} moves {moved:.2f} m "
                                    f"from {was['pos']} to {now['pos']} across the cut")
                    if not gap:
                        turned = max(abs(_turn(was["facing"], now["facing"])),
                                     abs(_turn(_look(was), _look(now))))
                        if turned > TURN_TOLERANCE:
                            errs.append(f"{where} frame {start}: {cast_id} turns {turned:.0f} deg across the cut")
                        if was["pose"] != now["pose"]:
                            errs.append(f"{where} frame {start}: {cast_id} pose changes from "
                                        f"{was['pose']} to {now['pose']} across the cut")
                if was["state"] != now["state"] and not _declared(shot, "state", cast_id):
                    keys = sorted(k for k in was["state"].keys() | now["state"].keys()
                                  if was["state"].get(k) != now["state"].get(k))
                    errs.append(f"{where} frame {start}: state continuity break, {cast_id} changes "
                                f"{', '.join(keys)} across the cut")
            last[cast_id] = (track["end"], shot["end_frame"])
        if i == 0:
            continue
        prev = shots[i - 1]
        if prev["light"] != shot["light"] and not _declared(shot, "light"):
            errs.append(f"{where} frame {start}: light continuity break, "
                        f"\"{prev['light']}\" becomes \"{shot['light']}\"")
        if _declared(shot, "axis"):
            continue
        seen = {}
        for cast_id in [c for c in shot["blocking"] if c in prev["blocking"]]:
            xs = []
            for s in (prev, shot):
                pos = actor_at(s, cast_id, start)["pos"]
                xs.append(project(camera_at(s, start), [*pos, plan["cast"][cast_id]["height"] * 0.7],
                                  plan["aspect"]))
            if all(p and abs(p[0]) <= 1 for p in xs):
                seen[cast_id] = [p[0] for p in xs]
        names = list(seen)
        for j, a in enumerate(names):
            for b in names[j + 1:]:
                if (seen[a][0] - seen[b][0]) * (seen[a][1] - seen[b][1]) < 0:
                    errs.append(f"{where} frame {start}: axis flip, {a} and {b} swap screen sides at the cut")
    return errs


def validate(plan):
    """Return a list of problems, empty when the plan is good.

    Stages stop at the first one that fails, so later checks can trust the data.
    """
    errs = []
    PLAN(plan, "plan", errs)
    errs = errs or _check_links(plan)
    errs = errs or _check_views(plan)
    return errs or _check_motion(plan) + _check_camera(plan) + _check_cuts(plan)


# --- Input and output ---------------------------------------------------------------

def _no_constant(name):
    raise ValueError(f"{name} is not a valid JSON number")


def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {reprlib.repr(key)}")
        out[key] = value
    return out


def load_plan(path):
    raw = Path(path).read_bytes()
    try:
        return json.loads(raw.decode("utf-8-sig"), parse_constant=_no_constant,
                          object_pairs_hook=_no_duplicates)
    except json.JSONDecodeError as e:
        raise PlanError([f"invalid JSON at line {e.lineno}, column {e.colno}: {e.msg}"]) from None
    except UnicodeDecodeError:
        raise PlanError(["invalid JSON: the file is not UTF-8 text"]) from None
    except RecursionError:
        raise PlanError(["invalid JSON: nested too deeply"]) from None
    except ValueError as e:
        raise PlanError([f"invalid JSON: {e}"]) from None


def _scripts():
    """Drawing code to embed inline. A missing or unreadable file is an OSError."""
    out = []
    for path in SCRIPTS:
        try:
            code = path.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise OSError(f"{path} is not UTF-8 text") from None
        if re.search(r"</?script|<!--", code, re.I):  # would break out of the inline script element
            raise OSError(f"{path} contains a script tag or HTML comment, so it cannot be embedded")
        out.append(code)
    return "\n".join(out)


def render(plan):
    """Validate and return the whole board as one HTML string."""
    problems = validate(plan)
    if problems:
        raise PlanError(problems)
    data = json.dumps({"plan": plan, "poses": POSES}, allow_nan=False)  # ASCII only
    for char in "<>&":  # so no plan text can close the script element
        data = data.replace(char, f"\\u{ord(char):04x}")
    parts = {"TITLE": html.escape(plan["title"]), "DATA": data, "SCRIPTS": _scripts()}
    return re.sub("__(TITLE|DATA|SCRIPTS)__", lambda m: parts[m[1]], TEMPLATE)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check a shot plan and render a timed animatic.")
    parser.add_argument("plan", help="path to the plan JSON")
    parser.add_argument("--out", default="build", help="output folder (default: build)")
    args = parser.parse_args(argv)
    try:
        plan = load_plan(args.plan)
        page = render(plan)
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "board.html").write_bytes(page.encode("utf-8", "replace"))
    except PlanError as e:
        print(f"{args.plan}: {len(e.problems)} problem(s), nothing written", file=sys.stderr)
        for problem in e.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"file error: {e}", file=sys.stderr)
        return 2
    print(f"Wrote {out / 'board.html'} ({len(plan['shots'])} shots, {plan['total_frames']} frames)")
    return 0


# The script reads plan text only through JSON.parse and textContent / fillText, never as markup.
TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>__TITLE__</title>
<style>
:root{color-scheme:dark;--bg:#0f1119;--panel:#171a26;--line:#2b3044;--text:#ece9e1;--dim:#a3a9bf;--amber:#ffb35c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:1500px;margin:auto;padding:20px 24px 40px}
header{display:flex;flex-wrap:wrap;gap:4px 20px;align-items:baseline;margin-bottom:16px}
h1{font-size:24px;line-height:1.2;margin:0}
h2{font-size:15px;margin:0}
h3{font-size:13px;margin:16px 0 4px;color:var(--amber);font-weight:600}
p{margin:0;overflow-wrap:anywhere}
.dim{color:var(--dim)}
.panes,.notes{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.pane,.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;overflow:hidden;min-width:0}
.bar{display:flex;justify-content:space-between;gap:12px;padding:8px 12px;font-size:13px}
.stage{position:relative}
canvas{display:block;width:100%}
#cut{position:absolute;top:12px;left:12px;background:var(--amber);color:#14161f;font-weight:700;padding:4px 10px;border-radius:4px}
[hidden]{display:none!important}
#now{padding:10px 12px;min-height:46px;border-top:1px solid var(--line)}
.deck{margin:16px 0;padding:12px;background:var(--panel);border:1px solid var(--line);border-radius:8px}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
button{font:inherit;color:var(--text);background:#22273a;border:1px solid #3a415c;border-radius:6px;padding:6px 12px;cursor:pointer}
button:hover{background:#2c334b}
#play{background:var(--amber);border-color:var(--amber);color:#14161f;font-weight:700;min-width:76px}
:focus-visible{outline:2px solid #fff;outline-offset:2px}
#count{margin-left:auto;font:600 20px/1.2 ui-monospace,Consolas,monospace;font-variant-numeric:tabular-nums}
#track{position:relative;height:34px;margin:12px 8px 0;border-radius:4px;overflow:hidden;background:#10131d}
.seg{position:absolute;top:0;bottom:0;padding:6px 8px;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;background:#22273a}
.seg+.seg{border-left:3px solid var(--amber)}
.tick{position:absolute;bottom:0;width:3px;height:10px}
#head{position:absolute;top:0;bottom:0;width:2px;background:#fff}
#scrub{width:100%;margin:8px 0 0;accent-color:var(--amber)}
.card{padding:16px}
.beat{display:grid;grid-template-columns:44px 1fr;gap:10px;width:100%;text-align:left;background:none;border-color:transparent;padding:7px 8px;margin-top:4px}
.beat[aria-current=true]{background:#262c42;border-color:var(--amber)}
.beat code{font:13px/1.7 ui-monospace,Consolas,monospace;color:var(--dim)}
ul{margin:0;padding-left:18px}
@media(max-width:900px){main{padding:14px}.panes,.notes{grid-template-columns:1fr}#count{margin-left:0;width:100%}}
</style>
</head>
<body>
<main>
<header><h1 id="title"></h1><p id="logline" class="dim"></p></header>
<div class="panes">
  <section class="pane"><div class="bar"><h2>Overhead map</h2><span id="mapinfo" class="dim"></span></div>
    <div class="stage"><canvas id="map" role="img" aria-label="Overhead map of cast, camera and set"></canvas></div></section>
  <section class="pane"><div class="bar"><h2>Camera view</h2><span id="caminfo" class="dim"></span></div>
    <div class="stage"><canvas id="view" role="img" aria-label="Framed camera view with blocking silhouettes"></canvas><div id="cut" hidden></div></div></section>
</div>
<section class="deck" aria-label="Transport">
  <div class="controls">
    <button id="prev" type="button">Previous shot</button>
    <button id="back" type="button">&minus;1 frame</button>
    <button id="play" type="button">Play</button>
    <button id="fwd" type="button">+1 frame</button>
    <button id="next" type="button">Next shot</button>
    <span class="dim" id="time"></span>
    <span id="count"></span>
  </div>
  <div id="track"></div>
  <input id="scrub" type="range" min="0" step="1" value="0" aria-label="Frame">
  <p id="now"></p>
</section>
<div class="notes">
  <section class="card"><h2>Action beats</h2><div id="beats"></div></section>
  <section class="card" id="shot"></section>
</div>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
'use strict';
const {plan, poses} = JSON.parse(document.getElementById('data').textContent);
const $ = id => document.getElementById(id), RAD = Math.PI / 180, TAU = Math.PI * 2, NEAR = 0.1;
const last = plan.total_frames - 1, ratio = plan.aspect[0] / plan.aspect[1];
const FONT = 'system-ui,"Segoe UI",sans-serif';
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

/* Motion: must match _span, actor_at and camera_at in director.py */
const EASE = {linear: u => u, smooth: u => u * u * (3 - 2 * u), in: u => u * u, out: u => 1 - (1 - u) * (1 - u)};
const mix = (a, b, u) => Array.isArray(a) ? a.map((x, i) => x + (b[i] - x) * u) : a + (b - a) * u;
const turn = (a, b, u) => a + ((((b - a + 180) % 360) + 360) % 360 - 180) * u;
const look = k => k.look ?? k.facing;
function span(track, s, f) {
  const ks = [{...track.start, frame: s.start_frame}, ...(track.via || []), {...track.end, frame: s.end_frame}];
  let i = 1;
  while (i < ks.length - 1 && f > ks[i].frame) i++;
  const a = ks[i - 1], b = ks[i];
  return [a, b, EASE[b.ease || 'linear']((f - a.frame) / (b.frame - a.frame))];
}
function camAt(s, f) {
  const [a, b, u] = span(s.camera, s, f);
  return {pos: mix(a.pos, b.pos, u), look_at: mix(a.look_at, b.look_at, u), fov: mix(a.fov, b.fov, u)};
}
function actorAt(s, id, f) {
  const [a, b, u] = span(s.blocking[id], s, f), q = {};
  for (const k in poses[a.pose]) q[k] = mix(poses[a.pose][k], poses[b.pose][k], u);
  return {id, who: plan.cast[id], q, pos: mix(a.pos, b.pos, u), facing: turn(a.facing, b.facing, u), look: turn(look(a), look(b), u)};
}
const shotAt = f => plan.shots.find(s => f < s.end_frame) || plan.shots[plan.shots.length - 1];

/* Drawing helpers */
function fit(c) {
  const w = c.clientWidth, h = w / ratio, d = window.devicePixelRatio || 1;
  const W = Math.round(w * d), H = Math.round(h * d);
  if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
  const g = c.getContext('2d');
  g.setTransform(d, 0, 0, d, 0, 0);
  g.clearRect(0, 0, w, h);
  g.lineCap = g.lineJoin = 'round';
  return [g, w, h];
}
const shade = (hex, k) => 'rgb(' + [1, 3, 5].map(i => Math.round(parseInt(hex.slice(i, i + 2), 16) * k)).join(',') + ')';
function tag(g, x, y, text, color, w) {
  g.font = '600 12px ' + FONT;
  const n = g.measureText(text).width + 12;
  x = Math.max(4, Math.min(w - n - 4, x - n / 2));
  g.fillStyle = 'rgba(12,14,22,.86)'; g.fillRect(x, y - 10, n, 20);
  g.fillStyle = color; g.fillRect(x, y - 10, 3, 20);
  g.textAlign = 'left'; g.textBaseline = 'middle';
  g.fillStyle = '#ece9e1'; g.fillText(text, x + 8, y + 0.5);
}
function gridStep() { const b = plan.set.bounds; return Math.max(b[2] - b[0], b[3] - b[1]) > 60 ? 20 : 2; }
function gridLines(draw) {
  const [x0, y0, x1, y1] = plan.set.bounds, n = gridStep();
  for (let x = Math.ceil(x0 / n) * n; x <= x1; x += n) draw([x, y0], [x, y1], x, true);
  for (let y = Math.ceil(y0 / n) * n; y <= y1; y += n) draw([x0, y], [x1, y], y, false);
}

/* Overhead map */
function drawMap(s, f) {
  const [g, w, h] = fit($('map')), [x0, y0, x1, y1] = plan.set.bounds;
  const k = Math.min((w - 24) / (x1 - x0), (h - 24) / (y1 - y0));
  const ox = (w - k * (x1 - x0)) / 2, oy = (h - k * (y1 - y0)) / 2;
  const X = p => [ox + (p[0] - x0) * k, h - oy - (p[1] - y0) * k];
  const line = (pts, color, width, dash) => {
    g.strokeStyle = color; g.lineWidth = width; g.setLineDash(dash || []);
    g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(...X(p)) : g.moveTo(...X(p))); g.stroke(); g.setLineDash([]);
  };
  g.fillStyle = '#11141f'; g.fillRect(0, 0, w, h);
  g.font = '10px ' + FONT; g.textBaseline = 'middle'; g.textAlign = 'center';
  gridLines((a, b, v, isX) => {
    line([a, b], v === 0 ? '#343b55' : '#1f2435', 1);
    if (v % (gridStep() * 2) === 0) { const p = X(a); g.fillStyle = '#7f86a0'; g.fillText(v, isX ? p[0] : p[0] + 10, isX ? p[1] - 6 : p[1]); }
  });
  const lamp = plan.lights[s.light].key, lp = X(lamp.pos), glow = g.createRadialGradient(...lp, 0, ...lp, 4 * k);
  glow.addColorStop(0, lamp.color + '66'); glow.addColorStop(1, lamp.color + '00');
  g.fillStyle = glow; g.fillRect(lp[0] - 4 * k, lp[1] - 4 * k, 8 * k, 8 * k);
  g.fillStyle = lamp.color; g.beginPath(); g.arc(...lp, 4, 0, TAU); g.fill();
  for (const p of plan.set.props) {
    const wall = p.type === 'barrier';
    line([p.a, p.b], wall ? '#ffd23f' : p.type === 'facade' ? '#5b658a' : '#3f4763', wall ? 6 : p.type === 'facade' ? 5 : 2);
    if (wall) line([p.a, p.b], '#14161f', 6, [5, 9]);
  }
  line([plan.axis.a, plan.axis.b], '#c9a4ff', 1.5, [8, 6]);
  const ax = X(plan.axis.a);
  g.fillStyle = '#c9a4ff'; g.font = '11px ' + FONT; g.textAlign = 'left'; g.fillText('180\u00b0 line', ax[0] + 6, ax[1] - 9);

  const path = (at, from, to) => { const o = []; for (let i = from; i < to; i += 3) o.push(at(i)); o.push(at(to)); return o; };
  const c = camAt(s, f), ray = Math.atan2(c.look_at[1] - c.pos[1], c.look_at[0] - c.pos[0]);
  const reach = Math.hypot(c.look_at[0] - c.pos[0], c.look_at[1] - c.pos[1]) * 1.2;
  const edge = side => [c.pos[0] + Math.cos(ray + side * c.fov / 2 * RAD) * reach, c.pos[1] + Math.sin(ray + side * c.fov / 2 * RAD) * reach];
  g.fillStyle = 'rgba(236,233,225,.09)'; g.beginPath(); g.moveTo(...X(c.pos)); g.lineTo(...X(edge(1))); g.lineTo(...X(edge(-1))); g.fill();
  line([edge(1), c.pos, edge(-1)], 'rgba(236,233,225,.5)', 1);
  line(path(i => camAt(s, i).pos, s.start_frame, s.end_frame), 'rgba(236,233,225,.4)', 1.5, [2, 5]);
  const cp = X(c.pos);
  g.save(); g.translate(...cp); g.rotate(-ray); g.fillStyle = '#ece9e1'; g.fillRect(-9, -6, 13, 12);
  g.beginPath(); g.moveTo(3, 0); g.lineTo(10, -6); g.lineTo(10, 6); g.fill(); g.restore();
  tag(g, cp[0], Math.min(h - 12, cp[1] + 20), 'Camera ' + s.id, '#ece9e1', w);

  Object.keys(s.blocking).forEach((id, i) => {
    const a = actorAt(s, id, f), p = X(a.pos), col = a.who.color;
    line(path(j => actorAt(s, id, j).pos, s.start_frame, s.end_frame), col + '55', 3);
    line(path(j => actorAt(s, id, j).pos, s.start_frame, f), col, 3);
    const to = (deg, m) => [a.pos[0] + Math.cos(deg * RAD) * m, a.pos[1] + Math.sin(deg * RAD) * m];
    line([a.pos, to(a.look, 2.6)], '#ffffff', 1.5, [3, 4]);
    const r = Math.max(6, k * 0.35);
    g.fillStyle = col; g.strokeStyle = '#0c0e16'; g.lineWidth = 2;
    g.save(); g.translate(...p); g.rotate(-a.facing * RAD);
    g.beginPath(); g.moveTo(r * 1.9, 0); g.lineTo(r * 0.3, -r); g.lineTo(r * 0.3, r); g.fill();
    g.beginPath(); g.arc(0, 0, r, 0, TAU); g.fill(); g.stroke(); g.restore();
    tag(g, p[0], p[1] + (i % 2 ? -24 : 24), a.who.name + ' ' + a.pos.map(v => (Math.abs(v) < 0.05 ? 0 : v).toFixed(1)).join(', '), col, w);
  });
}

/* Camera view: must match project() in director.py */
function lens(c, w, h) {
  const d = c.look_at.map((v, i) => v - c.pos[i]), n = Math.hypot(...d), m = Math.hypot(d[0], d[1]);
  const f = d.map(v => v / n), r = [d[1] / m, -d[0] / m, 0];
  const u = [r[1] * f[2], -r[0] * f[2], r[0] * f[1] - r[1] * f[0]], k = w / 2 / Math.tan(c.fov / 2 * RAD);
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  return {f, k, view: p => { const e = p.map((v, i) => v - c.pos[i]); return [dot(e, r), dot(e, u), dot(e, f)]; },
    scr: v => [w / 2 + v[0] * k / v[2], h / 2 - v[1] * k / v[2]]};
}
function clip(vs) {
  const out = [];
  vs.forEach((a, i) => {
    const b = vs[(i + 1) % vs.length], inA = a[2] >= NEAR, inB = b[2] >= NEAR;
    if (inA) out.push(a);
    if (inA !== inB) out.push(mix(a, b, (NEAR - a[2]) / (b[2] - a[2])));
  });
  return out;
}

__SCRIPTS__

function drawView(s, f) {
  const [g, w, h] = fit($('view')), c = camAt(s, f), L = lens(c, w, h);
  const lamp = plan.lights[s.light].key, fill = plan.lights[s.light].fill;
  const poly = (pts, color) => {
    const v = clip(pts.map(L.view)).map(L.scr);
    if (v.length < 3) return;
    g.fillStyle = color; g.beginPath(); v.forEach((p, i) => i ? g.lineTo(...p) : g.moveTo(...p)); g.closePath(); g.fill();
  };
  const strip = (pts, color, width) => {
    g.strokeStyle = color; g.lineWidth = width; g.beginPath();
    for (let i = 1; i < pts.length; i++) {
      const v = clip([L.view(pts[i - 1]), L.view(pts[i])]).map(L.scr);
      if (v.length > 1) { g.moveTo(...v[0]); g.lineTo(...v[1]); }
    }
    g.stroke();
  };
  const quad = (a, b, z0, z1, color) => poly([[...a, z0], [...b, z0], [...b, z1], [...a, z1]], color);

  const far = L.scr(L.view([c.pos[0] + L.f[0] * 1e4, c.pos[1] + L.f[1] * 1e4, 0]))[1];
  const sky = g.createLinearGradient(0, 0, 0, h);
  sky.addColorStop(0, shade(fill.color, 0.2)); sky.addColorStop(1, shade(fill.color, 0.5));
  g.fillStyle = sky; g.fillRect(0, 0, w, h);
  g.fillStyle = '#1a1e2d'; g.fillRect(0, Math.max(0, far), w, h);
  gridLines((a, b) => strip([[...a, 0], [...b, 0]], 'rgba(130,145,190,.16)', 1));

  for (const p of plan.set.props) {
    if (p.type === 'kerb') strip([[...p.a, 0], [...p.b, 0]], '#66708f', 2);
    if (p.type !== 'facade') continue;
    quad(p.a, p.b, 0, p.height, '#202538');
    const n = Math.min(60, Math.floor(Math.hypot(p.b[0] - p.a[0], p.b[1] - p.a[1]) / 2.5));
    for (let i = 0; i < n; i++) {
      const a = mix(p.a, p.b, (i + 0.15) / n), b = mix(p.a, p.b, (i + 0.85) / n);
      quad(a, b, p.height * 0.03, p.height * 0.34, i % 2 ? '#2a3048' : '#272d43');
      quad(a, b, p.height * 0.5, p.height * 0.72, i % 5 === 2 ? '#7b6444' : '#181c2b');
    }
  }
  const [lx, ly, lz] = lamp.pos;
  for (const r of [3.8, 2.2]) poly(Array.from({length: 40}, (_, i) => [lx + Math.cos(i / 40 * TAU) * r, ly + Math.sin(i / 40 * TAU) * r, 0]), lamp.color + '24');
  strip([[lx, ly, 0], [lx, ly, lz]], '#0c0e16', 5);
  const lv = L.view(lamp.pos);
  if (lv[2] > NEAR) {
    const p = L.scr(lv), r = 2.4 * L.k / lv[2], glow = g.createRadialGradient(...p, 0, ...p, r);
    glow.addColorStop(0, lamp.color + 'ee'); glow.addColorStop(0.15, lamp.color + '77'); glow.addColorStop(1, lamp.color + '00');
    g.fillStyle = glow; g.fillRect(p[0] - r, p[1] - r, r * 2, r * 2);
  }

  const items = [], tags = [], offering = background => { if (plan.offering) drawOffering({s, f, g, L, c, strip, poly}, background); };
  let deepest = -Infinity;
  for (const p of plan.set.props.filter(p => p.type === 'barrier')) {
    const mid = mix(p.a, p.b, 0.5);
    items.push([L.view([...mid, 0])[2], () => {
      for (const q of [p.a, p.b]) strip([[...q, 0], [...q, p.height]], '#0c0e16', 5);
      for (const [z0, z1] of [[0.62, 1], [0.22, 0.4]]) for (let i = 0; i < 8; i++)
        quad(mix(p.a, p.b, i / 8), mix(p.a, p.b, (i + 1) / 8), p.height * z0, p.height * z1, i % 2 ? '#20232f' : '#ffd23f');
    }]);
  }
  for (const id of Object.keys(s.blocking)) {
    const a = actorAt(s, id, f), H = a.who.height, depth = L.view([...a.pos, H / 2])[2];
    if (depth <= NEAR) continue;
    if (lz > H + 0.2) {
      const d = [a.pos[0] - lx, a.pos[1] - ly].map(v => v * H / (lz - H)), t = Math.min(1, 4 / (Math.hypot(...d) || 1));
      strip([[...a.pos, 0], [a.pos[0] + d[0] * t, a.pos[1] + d[1] * t, 0]], 'rgba(5,7,14,.55)', 0.32 * L.k / depth);
    }
    deepest = Math.max(deepest, depth);
    items.push([depth, () => drawRig({s, id, f, a, H, px: L.k / depth, g, L, c, strip, poly})]);
    const top = L.view([...a.pos, H + 0.32]);
    if (top[2] > NEAR) { const p = L.scr(top); if (p[0] > 0 && p[0] < w) tags.push([p[0], Math.max(14, p[1]), a.who.name, a.who.color]); }
  }

  items.push([deepest + 1e-6, () => offering(true)]);  // over anything behind the cast, under every actor
  items.sort((a, b) => b[0] - a[0]).forEach(i => i[1]());
  offering(false);

  const edge = g.createRadialGradient(w / 2, h / 2, h * 0.45, w / 2, h / 2, w * 0.65);
  edge.addColorStop(0, 'rgba(8,10,18,0)'); edge.addColorStop(1, 'rgba(8,10,18,.6)');
  g.fillStyle = edge; g.fillRect(0, 0, w, h);
  g.strokeStyle = 'rgba(236,233,225,.2)'; g.lineWidth = 1;
  g.strokeRect(w * 0.025, h * 0.025, w * 0.95, h * 0.95);
  tags.forEach(t => tag(g, ...t, w));
  $('caminfo').textContent = 'height ' + c.pos[2].toFixed(2) + ' m, fov ' + c.fov.toFixed(0) + '\u00b0';
}

/* Notes */
const allBeats = plan.shots.flatMap(s => s.beats.map(b => ({...b, shot: s}))).sort((a, b) => a.frame - b.frame);
$('title').textContent = plan.title;
$('logline').textContent = plan.logline;
for (const s of plan.shots) {
  const e = el('div', 'seg', s.id + '  ' + s.title);
  e.style.left = s.start_frame / plan.total_frames * 100 + '%';
  e.style.width = (s.end_frame - s.start_frame) / plan.total_frames * 100 + '%';
  $('track').append(e);
}
for (const b of allBeats) {
  const e = el('div', 'tick');
  e.style.left = b.frame / plan.total_frames * 100 + '%';
  e.style.background = plan.cast[b.who].color;
  $('track').append(e);
  const row = el('button', 'beat'), body = el('span');
  row.type = 'button';
  const name = el('strong', '', plan.cast[b.who].name + (b.kind === 'attention' ? ' looks to ' + (plan.cast[b.target] ? plan.cast[b.target].name : plan.set.props.find(p => p.id === b.target).label) : ''));
  name.style.color = plan.cast[b.who].color;
  body.append(name, el('br'), document.createTextNode(b.note));
  row.append(el('code', '', String(b.frame).padStart(3, '0')), body);
  row.onclick = () => { pause(); show(b.frame); };
  b.row = row;
  $('beats').append(row);
}
const playhead = el('div'); playhead.id = 'head'; $('track').append(playhead);

function shotNotes(s) {
  const box = $('shot'), add = (h, ...rows) => {
    box.append(el('h3', '', h));
    if (rows.length === 1) return box.append(el('p', '', rows[0]));
    const ul = el('ul'); rows.forEach(r => ul.append(el('li', '', r))); box.append(ul);
  };
  box.replaceChildren(el('h2', '', s.id + ': ' + s.title), el('p', 'dim', 'Frames ' + s.start_frame + ' to ' + (s.end_frame - 1) + ', ' + ((s.end_frame - s.start_frame) / plan.fps).toFixed(2) + ' s'));
  add('Action', s.action);
  if (s.cut_in) add('Cut on ' + s.cut_in.on, s.cut_in.note);
  if (s.declared_breaks && s.declared_breaks.length) add('Declared breaks', ...s.declared_breaks.map(b => b.type + (b.cast ? ' (' + b.cast + ')' : '') + ': ' + b.reason));
  add('Camera', s.camera.note);
  add('Light', s.lighting_note + ' ' + plan.lights[s.light].note);
  add('Secondary motion', ...s.secondary_motion);
  add('Shot prompt', s.prompt);
  if (s.references.length) add('Reference slots', ...s.references.map(id => { const r = plan.reference_slots.find(x => x.id === id); return r.role + ', ' + r.id + (r.file ? '' : ' (empty)') + ': ' + r.brief; }));
}

/* Transport */
let frame = 0, current = null, playing = false, t0 = 0, origin = 0;
function show(f) {
  frame = Math.max(0, Math.min(last, f));
  const s = shotAt(frame);
  if (s !== current) { current = s; shotNotes(s); }
  drawMap(s, frame); drawView(s, frame);
  const pad = n => String(n).padStart(String(last).length, '0');
  $('count').textContent = 'Frame ' + pad(frame) + ' / ' + last;
  $('time').textContent = (frame / plan.fps).toFixed(2) + ' s, ' + plan.total_frames + ' frames at ' + plan.fps + ' fps';
  $('mapinfo').textContent = 'grid ' + gridStep() + ' m, dashed white = gaze';
  $('scrub').value = frame;
  $('scrub').setAttribute('aria-valuetext', 'Frame ' + frame + ', shot ' + s.id);
  playhead.style.left = frame / plan.total_frames * 100 + '%';
  const beat = allBeats.filter(b => b.shot === s && b.frame <= frame).pop();
  $('now').textContent = beat ? plan.cast[beat.who].name + ': ' + beat.note : s.action;
  allBeats.forEach(b => b.row.setAttribute('aria-current', b === beat));
  const cut = s.cut_in && frame - s.start_frame < plan.fps * 0.6;
  $('cut').hidden = !cut;
  if (cut) $('cut').textContent = 'CUT on ' + s.cut_in.on;
}
function pause() { playing = false; $('play').textContent = 'Play'; }
function play() {
  origin = frame >= last ? 0 : frame;
  t0 = performance.now(); playing = true; $('play').textContent = 'Pause';
  show(origin); requestAnimationFrame(tick);
}
function tick(now) {
  if (!playing) return;
  const f = origin + Math.max(0, Math.floor((now - t0) * plan.fps / 1000));
  if (f !== frame) show(f);
  if (f >= last) pause(); else requestAnimationFrame(tick);
}
const toggle = () => playing ? pause() : play();
const step = n => { pause(); show(frame + n); };
const jump = n => { pause(); const i = plan.shots.indexOf(current) + n; if (plan.shots[i]) show(plan.shots[i].start_frame); else show(n < 0 ? 0 : last); };
$('scrub').max = last;
$('scrub').oninput = e => { pause(); show(Number(e.target.value)); };
$('play').onclick = toggle;
$('back').onclick = () => step(-1);
$('fwd').onclick = () => step(1);
$('prev').onclick = () => jump(-1);
$('next').onclick = () => jump(1);
document.addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target.id === 'scrub' && e.key !== ' ') return;
  if (e.target.tagName === 'BUTTON' && (e.key === ' ' || e.key === 'Enter')) return;
  const act = {' ': toggle, ArrowLeft: () => step(-1), ArrowRight: () => step(1), Home: () => step(-frame), End: () => step(last - frame)}[e.key];
  if (act) { e.preventDefault(); act(); }
});
window.addEventListener('resize', () => show(frame));
show(0);
</script>
</body>
</html>
"""


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
