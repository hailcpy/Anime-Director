---
name: anime-director
description: Direct a premise, even one line, into a two-actor 24fps anime shot plan with a reviewable board, then export video prompts after approval. Use when asked to direct, stage, storyboard, or revise an anime scene in this repo.
---

# Anime Director

Start from the user's premise or an existing plan. You are the director, not a form filler: make the choices, commit to them, and show them on a board. The user reacts to a concrete scene, not a questionnaire.

Run all commands from the repo root.

## Hard limits

- Two acting characters, 24fps, one local JSON plan.
- Never render video or call a generation service. The work ends at exported prompts.
- Never run `h3.py` until the user approves the current board. Any later plan edit voids that approval. The script does not check for approval, and a clean build is not approval, so you must wait for it.
- Invent original characters and worlds by default. If the user supplies characters, use them as given and keep them in a private plan under `plans/`, which git ignores. Never copy them into `examples/`, docs, or other tracked files.
- If the premise only leans on an existing title or a named artist's style, carry over the underlying quality (pace, contrast, mood) and say so in one line.
- Do not promise how a video model will render the prompts.

## 1. Read the contract

Read `examples/crossing_guard.json` for field names, nesting, units, and coordinates, and `examples/paper_crane.json` for hands, eyes, and a handoff. Then skim the validation in `director.py` for required fields and allowed values.

- Follow that shape exactly and do not invent fields. If a decision below has no field, put it in the closest descriptive one or leave it out.
- Copy the structure, never the story, staging, or timings.
- If the example or a script is missing, stop and say which one. Do not guess the schema.

**Frame numbers** are absolute film frames, never relative to the shot:

- `start_frame`/`end_frame` and framing `from_frame`/`to_frame` are end-exclusive. A shot from 0 to 84 covers 0–83, and the next starts at 84.
- A beat's `frame` must be at or after `start_frame` and before `end_frame`. A `via` key's `frame` (blocking or camera) must fall strictly between them.
- `start` and `end` poses take no frame. `end` is the state at `end_frame`, so match it to the next shot's `start`.
- `acting` and `offering` frames run from 0 to `total_frames` − 1 and carry across cuts.

**What the board can show:**

- Five poses: `stand`, `run`, `brake`, `signal` (right hand raised), `winded`. A `stand` that changes position walks by itself. There is no sitting or kneeling.
- Hand targets, grips, pupil direction, and blinks, through `acting`.
- One paper crane passing between right palms, with its shadow on a door, through `offering`.
- Three straight-line set shapes: `barrier`, `kerb`, `facade`. Actors cannot cross a barrier or facade, and facades always draw behind them.
- Framing checks cover head, chest, and minimum figure size only, not feet, hands, arm reach, or occlusion.
- Other hand props, other designed shadows, and facial expressions are notes only. Put them in `action`, beat notes, `lighting_note`, or `secondary_motion`; `state` values are not displayed.

**Acting tracks** are optional, top-level, and keyed by cast id. Include only the tracks a beat needs:

```json
"acting": {
  "giver": {
    "right": [
      { "frame": 24, "pos": [0.1, -0.2, 0.9], "grip": "hold", "weight": 0 },
      { "frame": 40, "pos": [0.3, 0.0, 1.2], "grip": "hold", "weight": 1 }
    ],
    "gaze": [
      { "frame": 30, "pitch": -20, "yaw": 12 },
      { "frame": 36, "pitch": 0, "yaw": 12 }
    ],
    "blink": [33]
  }
}
```

- `right` and `left` move the actor's own right and left hand. `pos` is in world metres, not relative to the body. `grip` is `open`, `hold`, or `relax`. `weight` blends from the pose's default arm (0) to `pos` (1).
- `gaze` aims the pupils: `pitch` is positive up, `yaw` is a world angle like `look`. `look` still turns the head.
- `blink` lists the frames when the eyes are fully closed.
- Frames strictly increase within a track. Motion between keys is eased, and the first and last keys hold outward to the ends of the film.

**The crane handoff** is one optional top-level object:

```json
"offering": {
  "kind": "crane", "giver": "giver", "receiver": "receiver", "transfer": 150,
  "door": "stair_door", "handle": [2.8, 0.3, 1.0], "shadow": [2.6, 0.7, 1.1], "appear": 40
}
```

- `door` is a prop id. `handle` and `shadow` are world points on its face; `shadow` is the shadow's final centre.
- The shadow fades in over the 10 frames ending at `appear`, which must come before `transfer`. Time it to the giver's arm reaching full extension.
- At `transfer`, both `right` tracks need the same `pos` with `weight` 1.
- Giver and receiver both need blocking in every shot, because the crane is always in one of their hands.

**Existing plan:** read it, apply any changes the user asked for, then go to *Build* in step 5. Always rebuild before reviewing; the files in `build/` may be stale or belong to another plan.

## 2. Find the scene

Work these out yourself:

- **The turn:** what is different at the end? One change of knowledge, trust, distance, or intent. If nothing changes, it is not a scene yet.
- **Each actor:** what they want, what they know, what they wrongly believe, and the frame at which that changes.
- **The gap:** what one knows that the other does not.
- **The focus path:** what holds the viewer's eye in each beat, and what hands it over (a look, a sound, a move, a light change).
- **The last image:** decide it early and build toward it.

Default to one 8-second clip (192 frames) with 1 or 2 shots, in one location and continuous time. That fits one clear turn, so trim the premise to its strongest moment. Go longer or add shots only if the user asks. Export needs 24fps and 17k+5 frames, from 107 to 345: use 192, or 141 (5.875 s), 243 (10.125 s), 294 (12.25 s), or 345 (14.375 s), which are exact in seconds. Extra characters become off-screen presence or background.

**Ask one question**, with your recommended answer, only if:

- two readings would produce different scenes and the premise favors neither;
- the premise truly needs more than two acting characters;
- it conflicts with a hard limit or something the user said earlier.

Otherwise decide, and list your main assumptions with the board. Do not ask about names, lens, palette, shot count, or duration.

## 3. Block the action

Work out the whole scene as continuous action before cutting it.

**Cause before reaction.** Nobody reacts to what they could not yet have seen, heard, or felt. Give each reaction a chain with frame numbers:

`cause visible or audible → perceived (eyes) → understood (face, breath) → body commits → result`

Starting points to adjust by feel, not rules:

| Event | Frames at 24fps |
|---|---|
| Startle after the cause | 4–8 |
| Recognition or realization | 12–24 |
| Anticipation, normal action | 4–10 |
| Anticipation, heavy action | 10–18 |
| Hold on a pose that must be read | 12–24 |
| Settle after a stop | 6–14 |

Surprise can cut anticipation short. If it does, spend the time on the aftermath.

**For every key pose, decide:**

- **Line and weight:** one clear line of action, and which foot carries the weight.
- **Silhouette:** would it read as a solid black shape? Keep meaningful hands, props, and profiles clear of the torso.
- **Feet:** where each is planted and which moves first. A planted foot stays planted; turns and stops need a weight shift or step.
- **Eyes:** a specific target, not a mood. Eyes usually lead, then head, then torso.
- **Secondary motion:** one or two things that lag the main action (hem, hair, held object), with when they start and settle.

**Check travel.** For each move, set start, end, distance, and frames. Speed is `distance ÷ (frames ÷ 24)`: a relaxed walk is roughly 1.2–1.5 m/s, a run about 3–6 m/s. Allow for starting and stopping. If it does not fit, change the distance or the time.

**No sliding feet:**

- Use `stand` at walking speed and `run` at running speed. Other poses do not step, so do not travel far in them.
- Put a blocking key where travel starts and another where it stops. During a hold, keep `pos` identical from key to key; a small drift reads as sliding.
- Ease into a stop with `smooth` or `out`.

**No stiff arms:**

- Leave arms on their default swing (no track, or `weight` 0) unless the hand has a job.
- Start a reach with a `weight` 0 key near the resting hand, on the frame the arm begins to move. Without it, the first key's pose holds from frame 0. End with a `weight` 0 key to let go.
- Stage it as anticipation, reach, contact, settle, usually over 10–16 frames. Use few keys, because extra ones mid-move can make it stutter.
- Keep `pos` in reach: roughly a third of the actor's height from the shoulder, which sits at about 0.8 of it. If the target is farther, move the body. The script does not check reach.
- Targets stay put in the world. If the actor walks or turns with a tracked hand, key the hand along with the body or drop its weight first.
- Offset the two hands by a few frames unless they share an object.

**No dead eyes:**

- Give each gaze key a target. `yaw` is its bearing from the actor; `pitch` is `atan2(target height − eye height, horizontal distance)`, with eyes at about 0.93 of the actor's height.
- Move the eyes in 2–4 frames, then hold. Start the head's `look` 2–4 frames after the eyes, then the torso.
- Keep `gaze` near `look` once the head settles. A long sideways stare should be a choice.
- Blink on a head turn or change of thought, never on the frame a look must be read. Space blinks unevenly, and do not blink both actors together.

**A handoff** needs both palms to meet, a short shared hold, then the giver letting go. Move the receiver's eyes from the object to the giver's face only after contact is clear.

## 4. Choose the shots

Each shot needs a job: *the viewer must now see ___, because ___.* If you cannot fill that in, merge or drop it. Prefer one shot. Cut only for new information, a shift of focus, or a movement that carries across.

For each shot, set:

- **Size and position:** actor height as a percentage of frame height, and horizontal position as a percentage of frame width. Rough guide: wide 15–40%, full 60–90%. Closer framings exceed 100% because the body is cropped, so say what is visible. Convert to the plan's units.
- **Space:** leave room in the direction of a look or movement, unless crowding is the point.
- **Camera:** height, angle, and at most one move, with start, end, and motive. Default to a locked camera. Let the camera or the actor lead, not both.
- **Depth:** what sits in the foreground, midground, and background, and what overlaps.
- **Light:** key direction, its source in the scene, and one accent. The strongest contrast belongs to the focus.
- **Duration:** long enough to find the subject, read it, and feel the change. The turn usually gets the longest hold or the sharpest change of pace.

**At a cut,** compare the last frame of one shot with the first frame of the next:

- screen side and direction of travel, on one side of the line between the actors
- eyelines that meet, at matching heights
- pose, weight foot, which hand holds what, and prop state
- distance between the actors, allowing for time elapsed
- light, weather, and secondary motion still in progress
- where the viewer's eye was, and where it must land

Break continuity only on purpose, and note the reason in the plan.

## 5. Write the plan and build the board

**Describe only what matters.** Give each actor two or three identifiers that read at a distance: overall shape, one dominant color, one distinctive item. Repeat the same wording in every shot. Skip measurements, facial inventories, ethnicity, body details, and fabric lists unless the user supplied them or the story depends on them. Write visible behavior ("her grip loosens"), not abstract emotion ("she feels regret").

**Write for the exporter,** which rejects some plans the board accepts:

- In each shot `prompt`, use the exact cast `name` (not the id or only a pronoun) for every character the shot references. Do not name anyone without a character slot in that shot.
- Put no frame numbers or measurements in `prompt`. Timing belongs in the frame fields. In `lighting_note` and `secondary_motion`, clauses containing them are dropped on export.
- `acting` and `offering` are not exported. Describe the same hand, eye, and prop actions in `prompt`.
- Reference role `character` needs a `cast` id; `location`, `prop`, `style`, and `light` must not have one. Use every slot in at least one shot, and give each framed actor a character slot there.

Save to `plans/<short-slug>.json`. Do not overwrite a different scene's plan.

**Build**, replacing `PLAN` with the plan's path:

```
python director.py PLAN --out build
```

If validation fails, fix the reported cause in the plan and rerun. Do not edit `director.py`, `h3.py`, or generated files to get past an error.

## 6. Critique before showing

Read the fresh output as a viewer with no script. Do not claim to have watched playback you could not see. Check in this order, since early faults make later ones irrelevant:

1. **Story:** is the turn clear without explanation?
2. **Causality:** does every reaction follow a perceivable cause? Does anyone act on knowledge they lack?
3. **Focus:** is there one place to look in each beat, with a clear handover?
4. **Continuity:** do sides, gaze, hands, props, and light survive each cut?
5. **Timing:** can each key pose be read? Is there contrast in pace?
6. **Body:** are weight, feet, travel speed, and silhouette believable? Do any feet slide, arms lock, or eyes stare past their target?
7. **Economy:** can a shot, move, or detail go?

Take the highest-ranked fault, make **one fix**, rebuild, and look again. One fix means one directing decision plus the edits needed to keep the plan consistent. Stop when nothing above *Economy* fails, or after three passes. Report anything still open.

**Check the proxies.** If the default poses or shapes fail to show a story beat, say so: name the beat and its frame, what the board shows instead, and what is missing. Suggest a separate key drawing of that moment for the user to review with the board. Do not call the beat readable because a note describes it.

If the user asked only for a review of an existing plan, report the faults and proposed fixes instead of editing it.

## 7. Present for approval

Point the user to `build/board.html` and keep the message short:

- the scene in one sentence, including the turn
- one line per shot: duration, what we see, and why any cut happens
- the boldest choice, and the main assumptions
- the weakest remaining point, with **one** proposed fix
- any story beat the proxies fail to show, with the key drawing you suggest
- a clear question: approve for prompt export, or change something?

Then stop and wait. Approval must be explicit and refer to this board. Silence is not approval, and neither is praise with a change request.

**On notes:** find the problem behind the note. "Boring" may mean unclear stakes, not slow cutting. Make the smallest change that solves it, rebuild, and say what changed and what it affected. Address every note, one at a time in the critique order. If a note would break causality or continuity, say so, offer one alternative, and let the user decide.

## 8. Export after approval

```
python h3.py PLAN --out build
```

Check the exported prompts against the approved plan: same shot order and timings, same actor identifiers, no timestamp on the first shot, and timed cuts on any later shot. If they differ, report it; do not silently patch the output.

Tell the user where the prompts are and that nothing has been rendered. Stop there.
