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

Read `examples/crossing_guard.json` for field names, nesting, units, and coordinates. Then skim the validation in `director.py` for required fields and allowed values.

- Follow that shape exactly and do not invent fields. If a decision below has no field, put it in the closest descriptive one or leave it out.
- Copy the structure, never the story, staging, or timings.
- If the example or a script is missing, stop and say which one. Do not guess the schema.

**Frame numbers** are absolute film frames, never relative to the shot:

- `start_frame`/`end_frame` and framing `from_frame`/`to_frame` are end-exclusive. A shot from 0 to 84 covers 0–83, and the next starts at 84.
- A beat's `frame` must be at or after `start_frame` and before `end_frame`. A `via` key's `frame` (blocking or camera) must fall strictly between them.
- `start` and `end` poses take no frame. `end` is the state at `end_frame`, so match it to the next shot's `start`.

**What the board can show:**

- Five poses: `stand`, `run`, `brake`, `signal` (right hand raised), `winded`. There is no walk, sit, reach, or hold.
- Three straight-line set shapes: `barrier`, `kerb`, `facade`. Actors cannot cross a barrier or facade, and facades always draw behind them.
- Framing checks cover head, chest, and minimum figure size only, not feet, hands, or occlusion.
- New hand props, designed shadows, and facial acting are notes only. Put them in `action`, beat notes, `lighting_note`, or `secondary_motion`; `state` values are not displayed.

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
- Use only the reference roles `character` (with a `cast` id), `location`, and `style` (both without one). `prop` and `light` build a board but fail export. Use every slot in at least one shot, and give each framed actor a character slot there.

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
6. **Body:** are weight, feet, travel speed, and silhouette believable?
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
