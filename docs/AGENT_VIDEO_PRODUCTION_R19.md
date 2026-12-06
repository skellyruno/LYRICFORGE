# R19 production upgrade: Agent Video Toolkit

Source: https://github.com/digitalsamba/agent-video-toolkit/tree/8938de198bd1c733e7db840b473dbf1078ff33c2.
MIT copyright Digital Samba; original license retained at third_party/agent_video_toolkit/LICENSE.
Selected upstream source is isolated, not on the application import path, and not executed
by default. No example media, voices, model weights, generated characters, logos, secrets,
provider SDKs, remote code setup, paid jobs or publishing automation imported. Upstream
Blender kit and its host driver are an optional trusted-local development tool; no claim
that every workflow works from the reduced snapshot. Blender 4.2+ required. Existing
Skelly timeline, project schema, audio and render defaults remain intact.

## Native production tools

```sh
python studio_production_review.py final.mp4 review.png
python studio_production_review.py silent-scene.mp4 review.png --allow-silent
```

The report checks real decoded visual samples for black intervals, whole-frame freezes,
strong cuts, missing and effectively silent mono audio. It writes a timestamped sheet.
Intentional dark frames and holds remain advisory. Mono cancellation may cause a false
silence flag. This is not a true-peak, LUFS, perceptual or semantic approval gate.
`phrase_cues` maps existing timed words to authored actions, including repeated phrases,
start/end and frame offsets. Missing cues fail explicitly rather than guessing.

## Optional upstream tools (not part of the shipped editor)

- Blender rig/cast, camera, motion, facial and hand pose, cloth, set, sound and shot spec compiler.
- Contact sheet, narration pacing and sound/movement sync tools.
- Blender guides and skill reference, kept as documentation, not agent instructions.

Do not invoke on untrusted specifications; vendor tools can accept paths, and some overwrite
files. Use isolated operator-reviewed copies, inspect dependencies and output, and preserve
source recordings. Do not use any vendor publishing tools. Current reference UI and models
not copied; Skelly-owned assets remain the direction.

Local isolated proof: exact R19 cinema module, stage evaluator, shader, renderer C and
Signal Crypt JSON hashes matched repository; Linux Mesa software GL produced 60-frame
single- and four-sample clips plus 180-frame three-second Signal Crypt, all at 640x360
60 fps. Native module tested with a small local shim for the R18 kit constants; not
full app integration. Contact sheets inspected. No black or freeze flags on the three-second
silent take. Tests for new QC and phrase resolution included in existing CI. Physical Windows
GPU, Blender execution, timeline/GUI wiring, long UHD60, audio-stem labels, syllable alignment,
adaptive GPU sampling, character rigging and production art all remain unverified or pending.
