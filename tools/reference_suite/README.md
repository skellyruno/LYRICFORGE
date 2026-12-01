# Reference suite / After Dark R05 native review

R04 remains the approved creative baseline; this opt-in offline candidate is intended to beat it without overwriting it. All eleven references were re-reviewed, with 36,316 decoded frames and approximately 24m14s of footage. Image-change candidates are not verified cuts.

New reference_fx.py includes six independent color treatments, selective darkness, negative pulse, smear, mirror, deterministic film texture, aspect-preserving moving portal, pulsed masked ghost, premultiplied scaled artwork with explicit foreground/surface masks and constrained contact shadow, and sparse seeded emblem cues. The inputs require trusted anchors/mattes; these are compositing primitives, not automatic 3D, semantic recognition or full lyric inference.

Reference priorities: 01 warm exterior/moving-camera continuity; 02 spotlights and depth silhouettes; 03 emerald and analog interference/typography; 04 restrained natural cinematic narrative; 05 monochrome and negative pulse; 06 recurring ritual imagery; 07 radial duplicates and miniature participants; 08 physical contact and recurring characters; 09 blinking ghosts and anatomical effects; 10 restrained editorial branding and perspective decals; 11 architecture collage, scale and moving foreground occlusion. Existing scene, surreal, tracking and depth modules remain unchanged. No claim that all advanced effects are complete or wired into the production timeline.

## Reproduce the verified 1080p review
Run from tools/reference_suite with Python, OpenCV, NumPy, Pillow, FFmpeg and DejaVu fonts:
- python -m unittest -v test_reference_fx
- python render_native_first.py ORIGINAL.mov EMBLEM.png R05-first.mp4 --intro-color white
- python patch_hd.py R05-first.mp4 R05-refined.mp4

Input is the original private 1920x1080 performance, with the same 59.5s clock and explicit authored shot masks. Use fresh output paths. Green intro also available. Do not apply these specific anchors to other footage. render_native.py contains the refined late-ghost helper, but its direct full render hit decoder EOF; use the verified two-pass path. A second encode is an acknowledged quality tradeoff.

Native 1080p 24 fps, 1428 frames, 59.5s; full -xerror decode of refined candidate passed. First 59.4s decoded PCM matches R04 exactly, SHA256 d6ed38be21cb5e1abbbc75bddea97b086aad277f9b5e08a5f6c068270a316745. Refined MP4 SHA256 b1fbe2eedacc6fef2dc3d2e6a08e97b6fccc89c734782fa3d3628a38f3adedd2. Rebuilt native-source imagery, title, emblems, sparse color accents and ghost matte, no 540p upscaling as master. Five ghost and three collage windows. Actual comparison inspected; original source remains noisy and hand-authored boundaries imperfect. Creative superiority requires owner review.

18 new local regressions, 33 recovered standalone editorial/surreal tests and 14 recovered depth tests passed. Prior R04 exact commit passed all three CI workflows. New source blobs match local tested bytes. Quick4 offline kit hash verified; this renderer is not a JUCE UI. No private media, audio or artwork included. No production editor integration, physical contact, semantic hand/face/hair tracking, genuine temporal 3D, automatic lyrics, sustained real-time HD, Windows or stable installer claim. No merge.