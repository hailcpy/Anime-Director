# Directing a fast anime fight in MiniMax H3

Here is what worked in our rooftop test on a 12 GB RTX 4070 SUPER. We adapted Acheng Infinite Flow V2 (1211) for a single reference-to-video clip. We did not use the 4Bunny continuation graph or extend a previous clip. The settings below come from our saved ComfyUI job. Anime Director helps plan the shots. Rendering happens separately in ComfyUI. For this 362-frame test we sent the prompt directly to ComfyUI. The prototype exporter has its own length limits.

## What made the fight feel faster?

Two takes used the same seed, pictures, model and sampling settings. We preferred the second take for camera variety and the way the fighters pursued each other after a hit. Only the prompt changed between renders. Several lines changed together, so this comparison cannot isolate any one phrase.

The most useful direction was to **give the next movement a cause**. A punch opens distance. The attacker rushes to close it. The defender recovers just in time to counter. We picked four important events and let H3 invent the exchanges in between.

Here is a reusable version. Replace the subjects and reference numbers to match your inputs.

```text
subject_definitions:
<Subject 1>: The unarmed fighter in <Picture 1>.
<Subject 2>: The swordsman in <Picture 2>. He carries the only sword, shown in <Picture 3>, in his right hand. His left hand is free to strike.

summary:
[reference generation] Two fighters battle across a rooftop parking deck at sunset.

retention_analysis:
<Subject 1>: Preserve face, build and costume from <Picture 1>.
<Subject 2>: Preserve face, build and costume from <Picture 2>. Use <Picture 3> for the sword alone. Poses and lighting adapt to the action.

detailed_description:
Hand-drawn 2D anime, crisp ink and flat cel shadows. Warm light sweeps over faces as they turn. Hair and sleeves whip past the body when a fighter brakes.

Invent the exchanges between major hits. Let the advantage change hands. A clean kick launches the opponent several feet. The attacker closes the gap while the other fighter regains his footing. The swordsman turns his hips through each cut, edge leading. The unarmed fighter slips just clear of the blade and counters inside its arc.

Vary depth and perspective. Chase from behind, race backwards ahead of a rush, swing around a turn, cut from wheel height to a plunging overhead view. Move in close for a near miss or a glance, pull wide to reveal distance travelled. Choose cuts freely and let the camera hold briefly when a hit reads best in still framing.

[Shot 1] Already mid-fight. <Subject 1> ducks a slash. The blade clips a car mirror. He steps inside the opening and punches <Subject 2> off balance.
[Shot 2] At 3.6s, <Subject 2> recovers and lands a left punch that sends <Subject 1> back-first onto a car hood. The hood buckles.
[Shot 3] At 7s, <Subject 1> spots a gap under the sword arm, springs off the dented hood and drives a kick through the opening.
[Shot 4] At 10s, <Subject 2> brakes in a skid, pivots and rushes back in. <Subject 1> leaps over a low cut. They land facing each other as the broken mirror hits the concrete.

overall_soundscape: Footfalls, blade swishes, body blows and buckling metal.
non_diegetic_music: N/A
```

The sample above uses three pictures for convenience. The preferred take used eight in this order: two faces, eye detail and body for the first fighter, two faces and body for the second, then a weapon reference. We also tested one sheet per fighter plus the weapon separately. Both approaches can work. Neither guarantees that the weapon stays in the right hand.

## Exact render settings for the preferred take

- MiniMaxH3ReferenceToVideo, 960 × 544, 362 frames, 24 fps, seed 21, reference size `match`. Raw output with no temporal upscale.
- Model: `minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors`
- Text encoder: `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors`
- Video VAE: `minimax_h3_video_vae_int8_convrot.safetensors`
- Audio VAE: `minimax_h3_audio_vae_fp32.safetensors`
- MiniMaxH3SigmaShift with video 12 and audio 3. Use BasicGuider and SamplerCustomAdvanced for both stages.

| Setting | First 12 steps | Last 3 steps |
|---|---|---|
| Sampler | er_sde | euler |
| Turbo LoRA | ref2v 8-step v1.1 at 0.30 | fl2v LightX2V 4-step v0.1 at 0.65 |
| H3_ANIME_JOKER141.safetensors | 0.65 | 0.30 |
| Motion_Repair_V2.safetensors | 0.45 | 0.30 |
| Noise | RandomNoise | DisableNoise |

Build two separate model branches from the shifted base. On each branch use LoraLoaderModelOnly in the order Turbo, Anime, Motion Repair. Feed the first sampler's output latent into the second. Split this single ManualSigmas schedule at step 12 with SplitSigmas.

```text
1.0, 0.996, 0.990, 0.981, 0.968, 0.951, 0.929, 0.912, 0.857, 0.761, 0.666, 0.569, 0.453, 0.32, 0.16, 0
```

The exact Turbo files were `minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors` and `minimax_h3_fl2v_lightx2v_turbo_4step_v0.1_comfy.safetensors`. Their filenames describe the weights. Our graph ran 15 steps total. It used no ActionLogic Bridge.

## What still breaks

Later takes asked for a kick, a back-first landing, a handspring, a car split and a lightning counter. The camera held an elevated angle through the ending, and the fighter sometimes landed on the wrong end of the car. Restoring the earlier camera paragraph alone did not fix it.

If you already have a working flow, try the direction paragraph first. Keep your seed and references fixed and compare whether you can see the hit, follow the flight and tell where the fighter lands. Then try another seed before drawing conclusions.
