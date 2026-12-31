# Anime Director

Plan a short anime scene as a JSON file, review it as a silent storyboard, then export a draft video prompt once you approve it.

This is a first prototype, designed for two actors at 24 fps. The recommended length is 192 frames (8 seconds), as in the example. It does not render video.

For action scenes, see [Directing a fast anime fight in MiniMax H3](docs/h3-fight-recipe.md) for a sample prompt and the ComfyUI settings we used.

## Try it

You need Python 3.10 or newer. There is nothing to install, and the board needs no network. From the repo root:

```
python director.py examples/crossing_guard.json --out build
```

Then open `build/board.html` in your browser.

For hands, eyes, and a handoff, build the second example and open `build/crane/board.html`:

```
python director.py examples/paper_crane.json --out build/crane
```

## Direct your own scene

Open this repo in [Claude Code](https://claude.com/claude-code) and describe a scene in one line:

> Direct a scene: a baker closing for the night spots a soaked cyclist outside and flips the sign back to open.

[`CLAUDE.md`](CLAUDE.md) points Claude to the [directing skill](skills/anime-director/SKILL.md). Claude writes a plan in `plans/`, builds the board, and stops for your notes. Git ignores `plans/`, so your scenes stay out of commits.

You can also skip Claude: copy the [example plan](examples/crossing_guard.json), edit it, and run `director.py` on your copy.

## How a plan reads

In *Crossing Guard*, a courier at full run meets one raised white glove. It has two shots:

```
frame  0                    84                         192
       | s01 wide     3.5 s | s02 closer        4.5 s  |
time   0.0 s                3.5 s                      8.0 s
```

| Frame | Shot | What happens |
|---:|---|---|
| 0 | s01 | The courier runs left to right. |
| 62 | s01 | The guard notices the courier. |
| 66 | s01 | The guard starts to raise a gloved hand. |
| **84** | **cut** | **The hand peaks as we cut closer.** |
| 92 | s02 | The courier sees the hand. |
| 96 | s02 | The courier brakes. |
| 132 | s02 | The courier stops, 1.5 m short of the barrier. |
| 148 | s02 | The courier looks up at the guard. Hold to the end. |

The cut is meant to read clearly because the raised hand carries across it, both actors keep their screen sides, and the courier reacts only after the signal is visible.

Every frame number in a plan counts from the start of the film, not the start of the shot:

| Field | Meaning |
|---|---|
| `start_frame`, `end_frame` | The end is exclusive: 0 to 84 covers frames 0–83, and the next shot starts at 84. |
| `framing` `from_frame`, `to_frame` | The end is exclusive here too. |
| `beats` `frame` | One frame inside the shot, before `end_frame`. |
| `via` `frame` (blocking and camera) | A key strictly between the shot's start and end. |
| `acting` and `offering` frames | Any frame from 0 to `total_frames` − 1. These tracks run across cuts. |

The `start` and `end` poses take no frame number. `end` is the state at `end_frame`, the moment of the cut, so it should match the next shot's `start`.

## What the board can show

- **Poses:** `stand`, `run`, `brake`, `signal` (right hand raised), and `winded`, blended between keys. A `stand` that changes position walks by itself. There is no sitting or kneeling.
- **Hands and eyes:** the optional `acting` field moves each hand to a point in the set with an `open`, `hold`, or `relax` grip, aims the pupils separately from the head, and adds blinks.
- **One handoff:** the optional `offering` field draws a paper crane passing from one right palm to the other, plus its shadow on a door. Other hand props are not drawn.
- **Set shapes:** `barrier`, `kerb`, and `facade`, each a straight line between two points. Actors can't cross a barrier or facade. Facades always draw behind the actors.
- **Framing check:** only the head and chest must stay in the safe frame, and the figure must not be tiny. Feet, hands, arm reach, and anything blocking the view are not checked.
- **Notes only:** other hand props, other designed shadows, and facial expressions beyond gaze and blinks. These are text you have to imagine.

The [directing skill](skills/anime-director/SKILL.md) shows the `acting` and `offering` format.

If a story beat depends on something the board can't draw, make a separate key drawing and review it alongside the board.

## Review the board

Review is a human job. A board that builds has passed the automatic checks, but nobody has approved it. The board shows staging and timing, not finished animation. There is no sound, and it can't tell you how a video model will interpret the prompt. Ask:

1. Is it clear what changes by the end?
2. Does every reaction come after something the actor could see or hear?
3. Do positions, eyelines, and props match across the cut?
4. Is there time to read each important pose?
5. Do feet step rather than slide, arms move with the body, and eyes land on something specific?

Change the plan, rebuild, and look again until you are happy with it.

## Export a draft prompt

After a person has approved the board, run this with your plan's path in place of `PLAN`:

```
python h3.py PLAN --out build
```

**The command does not enforce approval.** It will export any plan that passes its checks, so waiting for a yes is up to you.

The exporter is stricter than the board:

- **Length:** 24 fps and 17k+5 frames, from 107 to 345. 192 fits (17 × 11 + 5). Other lengths that are exact in seconds are 141 (5.875 s), 243 (10.125 s), 294 (12.25 s), and 345 (14.375 s).
- **Reference roles:** `character` needs a `cast` id; `location`, `prop`, `style`, and `light` must not have one. Each slot must be used by a shot, and each framed actor needs a character slot in that shot.
- **Shot prompts:** use the exact cast `name`, such as "Courier", for every character the shot references. Leave out frame numbers and measurements; the exporter adds cut times itself.
- **Acting:** `acting` and `offering` only drive the board. Describe the same hand, eye, and prop actions in the shot prompt.

It writes a draft `prompt.txt`, laid out for MiniMax H3, and `references.json`, a manifest of the reference images the plan calls for. The manifest only lists them: you supply the actual images. You also run any video generation yourself, as there is no ComfyUI automation.

## Run the tests

```
python -m unittest discover -s tests
```

## Contribute

1. Find a plan that fails to build or stages something wrongly.
2. Cut it down to the smallest original plan that still shows the problem.
3. Open an issue with the plan, the command you ran, what you expected, and what happened.
4. If you have a fix, send it with a test that fails without it.

Please share only original scenes. Leave out private reference images, personal file paths, and other people's characters.

## Background and license

The [research notes](docs/research.md) list the sources, which choices are our own, and what is still untested.

Licensed under [Apache 2.0](LICENSE).
