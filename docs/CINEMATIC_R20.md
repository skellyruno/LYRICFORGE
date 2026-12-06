# R20 music-directed native stage

Source references: joeljang/music2video at 561d107862022759809ddd4780c6404ee550dc77 (MIT); makevoid/motion-graphics-music-video-skill at 998f14454c8b1caf0b9c19878382de54fdd8fc6e (MIT). No old ML runtime, weights, datasets, paid provider code, API credentials or third-party media imported. Ten selected makevoid tools and their license are pinned in third_party/motion_graphics_music_video. They are optional operator-only reference tools; do not execute arbitrary specs or overwrite input media. They are not integrated or runtime-tested.

Native implementation: studio_director_r20.py uses R19 spectral envelopes and onsets; contiguous nominal three-second sections snap to nearby onset candidates, and four act profiles drive camera, light and rotation. This is heuristic and not actual song structure recognition or beat-grid inference. No random mutable frame state. Audio/text visual_rank combines cosine similarities of supplied embeddings in the same space, with deterministic ordering. No embedding model or generative model bundled or evaluated.

Run with an operator-selected local scene and audio:
```
python studio_director_r20.py cinematic_scenes/presets/crypt-overture.json track.wav output.mp4 --backend /path/to/scene-renderer --fps 30
python studio_production_review.py output.mp4 review.png
```
Source scene and audio remain untouched; existing export defaults and scene schemas unchanged. Stage duration must fit the R18 native limits; audio is trimmed to the stage, AAC-encoded without normalization, not used for a full-song edit. Only user-approved local files. Explicit output clock and no overwrite. No GUI or asset-registry wiring in this pass.

Local proof: three focused pytest tests passed using exact new director/cinema/test blobs and locally recovered R18 stage/native renderer with the scene-kit constants shim. A nine-second original procedural preset rendered on Linux software GL at 640x360, 30 fps, two shutter samples, with synthetic music; 270 video frames and 9 s soundtrack, zero sampled black/still flags and no review errors. Inspected contact sheet, widened camera and recaptured. No professional art or lip-sync validation. New CI includes test_director_r20.py; physical GPU, Blender, Windows runtime, sustained UHD60, actual song/lyric semantics, editor integration, full film production and imported tool execution remain open.
