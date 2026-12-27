# Anime Director

When the user asks in plain language to direct, stage, storyboard, review, or revise an anime scene, read `skills/anime-director/SKILL.md` in full and follow it. A one-line premise or a path to an existing plan is enough to start.

- Do not export prompts until the user approves the current board.
- Never render video or call a generation service.
- Direct hands, eyes, blinks, and the crane handoff with the plan's `acting` and `offering` fields. Do not edit `director.py` to stage a scene.
- Keep user scenes in `plans/`, which git ignores. Do not copy them into tracked files.

For other work in this repo, such as code or docs, the skill is not needed.
