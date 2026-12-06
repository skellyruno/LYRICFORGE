# After Dark R03 — eighth direction, opt-in offline proof

Preserves the seven direction baselines and original performance clock. This is the exact source-specific offline revision of the R02 hybrid, not the production timeline or an automatic editor. Do not apply this recipe to other footage. Supply the original private performance, matching 59.5s R02 hybrid and original transparent emblem PNG yourself. Use a **new output path** (never source, R02 or other existing media); the renderer writes a temporary silent MP4 and stream-copies source audio. Requires Python, NumPy, OpenCV, Pillow, FFmpeg, and local DejaVu fonts. No model downloads.

From this directory:
- python -m unittest -v test_after_dark
- python render_after_dark.py original.mov hybrid-r02.mp4 emblem.png new-r03.mp4 --intro-color white
- Use --intro-color green for the alternative intro.

## Revision
- Always show the original emblem and understated bottom-left title at the opening.
- Seven ghost sections become five selected sections (28.6% fewer planned events), with intermittent low-opacity apparition behavior, not full-screen strobing.
- Four collage sections become three differentiated moving photographic treatments: portrait, contact print, triptych.
- Preserve the pre-drop emblem and unchanged R02 moments. Rebuild the 22s background emblem using separate interpolated hand-authored foreground contours rather than one overfilled hull. Final center (225,235) at 960x540 and size 430: moved left of the original placement for greater legibility, keeping the same background moment. Partial physical overlap and rough low-light edges remain.
- No private recordings, renders, source artwork, or audio committed. Preserve the installer and main branch.

## Verification
Local 8 new deterministic tests passed. Existing recovered standalone editorial/surreal suite 33/33 and depth suite 14/14 passed separately (not production CI). Three full-song R03 renders inspected; final 960x540, 24 fps, 1428 frames, 59.5 seconds, full FFmpeg decode with -xerror successful; first 59.4 seconds of decoded audio exactly matched original (SHA256 d6ed38be21cb5e1abbbc75bddea97b086aad277f9b5e08a5f6c068270a316745). Final MP4 SHA256 93669ada83f66560329ef7e07dc979e42ae07f71803c8f6e32e9c3b6410375c8. 71 active ghost frames, 35 background-mark frames, 79 collage frames reported by the renderer. Counts are schedule/activation counts, not segmentation precision. Offline Quick4 kit hash verified; this is video rendering, not a JUCE editor, and no UI was changed.

Limitations: manual shot-specific 2D matte; no general semantic segmentation, true depth or physical interaction. R02 is a required private input; this is a refinement tool rather than the complete seven-direction generator. Output is a 540p review draft; Windows/native timeline, general footage, and full exact-branch CI not validated locally. Do not merge as a release.

## R04 — legibility, composition and ghost refinement

R04 supersedes R03 in this offline proof only. Same original performance and R02 baseline are required. The previous R03 commit remains available. Run the same CLI using a fresh output filename ending in R04.mp4.

- Enlarged lower-left title typography, with font fallback; intro emblem remains white or green by setting.
- The large background emblem stays in the same shot at the same 430-pixel scale, but the fixed center shifts left from (225,235) to (175,235). Candidate selection uses 30 authored matte samples and a bounded placement grid, prioritizing worst-case retained alpha while preserving scale. This is a composition heuristic, not measured semantic segmentation accuracy. The moving arm still occludes part of the symbol.
- Three collage layouts use aspect-ratio-preserving crops, a prominent main image, a smaller independent detail and narrow photographic borders. Ghost sequences remain five instead of seven; lower blend strength and a more selective difference mask reduce texture bleed without removing intermittent apparition timing.
- Ten local deterministic tests passed, including new crop aspect and placement checks. Actual full-song 960x540 H.264 review render, 24 fps, 1428 frames, 59.5s video; full FFmpeg decode produced no error output. Decoded PCM for first 59.4s matched original exactly (SHA256 d6ed38be21cb5e1abbbc75bddea97b086aad277f9b5e08a5f6c068270a316745). Actual R03/R04 frame comparison inspected. Selected matte visibility minimum 79.6865%, mean 91.7442%; 71 ghost-active, 35 background-emblem, and 79 collage activation frames. These are not perceptual or segmentation accuracy measurements.
- Source and test blobs match the locally tested files. No footage, audio, emblem asset or render committed. No production editor integration, native Windows or generalization claim; draft only. Quick4 archive reused and checksum verified; this offline renderer does not use JUCE.
