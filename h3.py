"""Draft a MiniMax H3 reference-generation prompt from an approved plan. Offline, never renders."""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DIRECTOR = Path(__file__).resolve().with_name("director.py")
ROLES = {  # role: (noun for non-actors, what is retained)
    "character": ("", "identity, outfit, and proportions stay as referenced"),
    "location": ("the location", "layout, props, and light sources stay as referenced"),
    "prop": ("the prop", "shape, material, color, and markings stay as referenced"),
    "style": ("the visual style", "line, palette, and shading stay as referenced"),
    "light": ("the lighting", "direction, color, and contrast stay as referenced"),
}
LABEL = re.compile(
    r"[<>\[\]]|\b(?:subject|picture|shot)\s*\d+\b|\b\d{1,2}:\d{2}\.\d"
    r"|\b(?:subject_definitions|summary|retention_analysis|detailed_description"
    r"|overall_soundscape|non_diegetic_music)\s*:", re.I)
MATH = re.compile(
    r"\bframes?\s+\d+"
    r"|\b(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|twelve|few|several)[\s-]+frames?\b"
    r"|\b\d+(?:\.\d+)?\s*(?:m/s|m|cm|met(?:er|re)s?|fps|degrees?|°|kelvin)(?!\w)", re.I)
AT_FRAME = re.compile(
    r"\s+(?:by|at|on|from|until|after|before|around)\s+frames?\s+\d+(?:\s*(?:-|–|to)\s*\d+)?", re.I)


def need(ok, message):
    if not ok:
        raise ValueError(message)


def clean(text, where):
    need(isinstance(text, str) and text.strip(), f"{where} must be non-empty text")
    text = " ".join(text.split())
    found = LABEL.search(text)
    need(not found, f"{where} contains reserved prompt syntax: {found and found[0]!r}")
    return text


def stop(text):
    return text if text[-1] in ".!?" else text + "."


def plain(text):
    """Drop frame numbers and measurements from a note, one comma clause at a time."""
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", AT_FRAME.sub("", text)):
        line = ", ".join(c for c in sentence.rstrip(".").split(", ") if c and not MATH.search(c))
        if line:
            kept.append(stop(line[0].upper() + line[1:]))
    return " ".join(kept)


def bind(text, names, labels, where):
    """Attach <Subject N> to every cast name in the text."""
    # ponytail: matches the literal cast name, so "guard rail" binds a Guard. Reword the plan if it bites.
    def swap(match):
        actor = names[match["name"].lower()]
        need(actor in labels, f"{where} names {match['name']!r} without a character reference")
        before, own = text[:match.start()].rstrip(), match["own"] or ""
        if match["the"] or not before or before[-1] in ".!?":
            return labels[actor] + own
        return f"{match['name']}{own} ({labels[actor]})"

    options = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
    return re.sub(rf"(?<!\w)(?P<the>the\s+)?(?P<name>{options})(?!\w)(?P<own>['’]s)?", swap, text, flags=re.I)


def check_timing(plan):
    total, cursor = plan["total_frames"], 0
    need(plan["fps"] == 24, "fps must be 24")
    need(type(total) is int and 96 <= total <= 360 and total % 17 == 5,
         "total_frames must be 17k+5 within 4-15 s at 24fps (107, 124, ... 345)")
    need(abs(plan.get("duration_seconds", total / 24) * 24 - total) < 0.5,
         "duration_seconds does not match total_frames")
    for shot in plan["shots"]:
        start, end = shot["start_frame"], shot["end_frame"]
        need(type(start) is int and type(end) is int and start == cursor < end,
             f"shot {shot['id']} must start at frame {cursor} and end later")
        cursor = end
    need(cursor == total, "shots must end at total_frames")


def stamp(frame):
    ms = round(frame * 1000 / 24)
    return f"{ms // 60000:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


def compile_plan(plan):
    """Return (prompt text, manifest dict), or raise ValueError."""
    check_timing(plan)
    cast, slots, shots = plan["cast"], plan["reference_slots"], plan["shots"]
    names = {clean(c["name"], f"cast {k} name").lower(): k for k, c in cast.items()}
    need(names and len(names) == len(cast), "cast names must be present and unique")
    need(len({s["id"] for s in slots}) == len(slots), "reference slot ids must be unique")
    need(len({s["id"] for s in shots}) == len(shots), "shot ids must be unique")

    subjects, key_of, references = {}, {}, []
    for number, slot in enumerate(slots, 1):
        role, actor, where = slot["role"], slot.get("cast"), f"reference slot {slot['id']}"
        need(role in ROLES, f"{where} has unknown role {role!r}")
        need(actor in cast if role == "character" else actor is None,
             f"{where}: characters need a known cast id, other roles must not have one")
        brief = clean(slot["brief"], f"{where} brief")
        who, detail = ROLES[role][0], brief
        if actor:  # several sheets of one actor share a single Subject
            who = clean(cast[actor]["name"], f"cast {actor} name")
            detail = clean(cast[actor]["description"], f"cast {actor} description")
        key = key_of[slot["id"]] = (role, actor or slot["id"])
        subject = subjects.setdefault(key, {
            "label": f"<Subject {len(subjects) + 1}>", "is": f"{who} ({detail.rstrip('.')})",
            "pictures": [], "shots": []})
        subject["pictures"].append(f"<Picture {number}>")
        references.append({
            "picture": f"<Picture {number}>", "subject": subject["label"], "slot": slot["id"], "role": role,
            "cast": actor, "brief": brief, "file": slot.get("file"), "bound": slot.get("file") is not None})

    def labels(role, keys):
        return {key[1]: s["label"] for key, s in subjects.items() if key[0] == role and key in keys}

    lines, seen = [], set()
    for number, shot in enumerate(shots, 1):
        where, refs = f"shot {shot['id']}", shot["references"]
        unknown = [r for r in refs if r not in key_of]
        need(not unknown, f"{where} uses unknown reference slots: {unknown}")
        need(len(set(refs)) == len(refs), f"{where} repeats a reference slot")
        seen.update(refs)
        used = {key_of[r] for r in refs}
        for key in used:
            subjects[key]["shots"].append(f"[Shot {number}]")
        actors = labels("character", used)
        missing = sorted({f["cast"] for f in shot.get("framing", [])} - set(actors))
        need(not missing, f"{where} frames cast without a character reference: {missing}")

        prompt = clean(shot["prompt"], f"{where} prompt")
        need(not MATH.search(prompt), f"{where} prompt contains frame numbers or measurements")
        parts = [stop(bind(prompt, names, actors, where))]
        for actor, label in actors.items():
            need(label in parts[0], f"{where} prompt never names {cast[actor]['name']!r}")
        for title, role in (("Location", "location"), ("Prop", "prop"), ("Lighting reference", "light")):
            parts += [f"{title}: {label}." for label in labels(role, used).values()]
        light = shot.get("lighting_note")
        motion = shot.get("secondary_motion") or []
        for title, notes in (("Lighting", [light] if light else []), ("Secondary motion", motion)):
            text = " ".join(filter(None, (plain(clean(n, f"{where} {title.lower()}")) for n in notes)))
            if text:
                parts.append(f"{title}: {bind(text, names, actors, where)}")
        cut = "" if number == 1 else f"At {stamp(shot['start_frame'])}, "
        lines.append(f"[Shot {number}] {cut}{' '.join(parts)}")
    unused = [s["id"] for s in slots if s["id"] not in seen]
    need(not unused, f"unused reference slots: {unused}")

    everyone = labels("character", subjects)
    styles = " and ".join(labels("style", subjects).values())
    sound = plan.get("x_overall_soundscape")  # director.py only lets extra keys through with x_
    sections = {
        "subject_definitions": "\n".join(
            f"{s['label']} is {s['is']} from {' and '.join(s['pictures'])}." for s in subjects.values()),
        "summary": "[reference generation] " + stop(
            bind(clean(plan["logline"], "logline"), names, everyone, "logline")),
        "retention_analysis": "\n".join(
            f"{s['label']} (appears in {', '.join(s['shots'])}): fully_preserved - {ROLES[key[0]][1]}."
            for key, s in subjects.items()),
        "detailed_description": "\n".join(
            [f"2D anime in the style of {styles}." if styles else "2D anime.", *lines]),
        "overall_soundscape": "N/A" if sound is None else stop(
            bind(clean(sound, "x_overall_soundscape"), names, everyone, "x_overall_soundscape")),
        "non_diegetic_music": "N/A",
    }
    manifest = {"status": "draft", "rendered": False, "title": plan.get("title"), "fps": 24,
                "total_frames": plan["total_frames"], "aspect": plan.get("aspect"), "references": references}
    return "\n\n".join(f"{k}: {v}" for k, v in sections.items()) + "\n", manifest


def export(plan_path, out):
    """Validate with director.py, then write prompt.txt and references.json. Returns the manifest."""
    plan_path, out = Path(plan_path).resolve(), Path(out)
    with tempfile.TemporaryDirectory() as scratch:  # keeps the approved board in --out untouched
        run = subprocess.run([sys.executable, str(DIRECTOR), str(plan_path), "--out", scratch],
                             capture_output=True, text=True, errors="replace")
    need(run.returncode == 0, "director.py rejected the plan:\n" + (run.stderr or run.stdout).strip())
    prompt, manifest = compile_plan(json.loads(plan_path.read_text(encoding="utf-8-sig")))
    for ref in manifest["references"]:
        need(not ref["bound"] or any((base / ref["file"]).is_file() for base in (plan_path.parent, Path.cwd())),
             f"reference slot {ref['slot']}: file not found: {ref['file']}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "prompt.txt").write_text(prompt, encoding="utf-8", newline="\n")
    (out / "references.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Export a draft H3 prompt. Run only after a human approves the current board. Never renders.")
    parser.add_argument("plan")
    parser.add_argument("--out", default="build")
    args = parser.parse_args(argv)
    try:
        manifest = export(args.plan, args.out)
    except (OSError, ValueError) as error:
        parser.exit(1, f"error: {error}\n")
    except (KeyError, TypeError, AttributeError) as error:
        parser.exit(1, f"error: malformed plan ({type(error).__name__}: {error})\n")
    unbound = [r["picture"] for r in manifest["references"] if not r["bound"]]
    print("STATUS: DRAFT. Nothing was rendered.")
    print(f"Wrote prompt.txt and references.json to {args.out}")
    print(f"Unbound references: {', '.join(unbound) or 'none'}")


if __name__ == "__main__":
    main()
