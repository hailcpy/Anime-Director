# Research notes

Why the [anime-director skill](../skills/anime-director/SKILL.md) directs the way it does. The source summaries are paraphrased from the research team's findings; the pages were not re-read while writing this file. Check the linked source before relying on a detail.

## Evidence and the decisions it informed

| Source | What we take from it | Decision here |
|---|---|---|
| [Compositing practitioner, Anime Style](https://animestyle.jp/2016/02/22/9799/) | One practitioner's account connects layout with the storyboard, camera, and timing sheet. | Plan framing, camera, and timing together, and review them on one board before export. |
| [Continuity editing, AAAI](https://ojs.aaai.org/index.php/AAAI/article/view/9288) | Treats continuity in terms that include actors' screen positions and gaze. | Record screen position and eye target, then compare both sides of every cut. |
| [Traditional animation principles, SIGGRAPH Education](https://education.siggraph.org/static/HyperGraph/animation/character_animation/principles/prin_trad_anim.htm) | Covers timing, anticipation, and follow-through, among other principles. | Give preparation, action, and settling their own frames. Use secondary motion sparingly. |
| [MiniMax H3 prompt guide](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md) | Specifies six ordered sections. The first shot has no timestamp; later shots use timed cuts. | Keep the plan model-neutral and leave this format to `h3.py`. |

These sources inform the design. They do not show that it produces better scenes. In particular, one practitioner's account is not evidence of a studio-wide norm.

## Prior art

Concept only. No code or text was copied, and neither project is a dependency.

- [DirectorSKILL](https://github.com/wuwangzhang1216/DirectorSKILL): planning a scene through an agent skill.
- [Storyboarder](https://github.com/wonderunit/storyboarder): judging a sequence by playing its boards back.

## Our own choices

These are project judgment, not findings from the sources above:

- two actors, 24fps, and a default of 1 or 2 shots in one 8-second clip
- original characters by default, with user-supplied characters kept in private, git-ignored plans
- the frame ranges, walking and running speeds, and screen-percentage guides in the skill
- tracking what each actor knows, and ordering cause before reaction
- requiring a stated job for every shot
- a few stable actor identifiers instead of detailed physical descriptions
- fixing one directing decision per critique pass, for at most three passes
- rebuilding an existing plan before reviewing it
- explicit approval before prompt export, and no automatic rendering

## Proposed tests

None of these have been run.

| Question | Test | Supports the choice if |
|---|---|---|
| Is the turn clear? | Show the board without the premise and ask what changed. | Most viewers name the intended change. |
| Does cause-first ordering help? | Compare a plan with a variant whose reactions start before their causes. | Viewers explain the cause-first version more accurately. |
| Do position and gaze checks help? | Compare a plan with a variant that flips one screen side or eyeline. | Viewers report less confusion about where the actors are. |
| Are the frame ranges useful? | Play key reactions at the low, middle, and high end of each range. | Viewers prefer timings inside the range. Otherwise, revise it. |
| Do short descriptions hold up? | Generate manually from short and detailed actor descriptions. | Identity is at least as consistent, with no loss of action accuracy. |
| Is one fix at a time better? | Compare single-fix and batched revisions of the same flawed plan. | Fewer new faults appear for similar total effort. |

Use several unrelated premises, hide which variant is which, and record failures as well as wins.
