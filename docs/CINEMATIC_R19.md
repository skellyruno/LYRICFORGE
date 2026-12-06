# R19: PDoom-inspired native cinema foundation

Opt-in CLI, not a change to default editor export. Uses the R18 stage shader and
native protocol unchanged, with fractional stage evaluation, 24/30/60 fps
output clocks, 1/2/4/8 fixed shutter samples, gamma-2.2-correct accumulation of
tone-mapped RGB, bounded encoder streaming and sample-pixel budget, timeout and atomic
no-overwrite publication. No preview or saved timeline schema changes.

```sh
python studio_cinema_r19.py render stage.json take.mp4 --backend /path/to/native --size 640x360 --fps 60 --samples 4 --shutter .5
python studio_cinema_r19.py audio user-track.wav features.json
```

Audio maps expose 100 Hz RMS and three spectral activity envelopes plus
onset strengths from the mix or a separately supplied stem. These are not
instrument labels; leakage, singing, legato and musical tempo accuracy require
real-song evaluation. 180 seconds max for analysis. The native export is silent
and capped by output and sub-frame pixel budgets; suitable for short takes,
not sustained UHD60. A future integration must add cancellable scene jobs,
cache keys including shutter settings and edit/preview parity. No new fonts, songs, lyrics, scene assets or upstream code copied.

References (independent implementation):
- https://github.com/mexicat/pdoom-video/blob/main/docs/ENGINE.md (MIT,
  deterministic scene timing, adaptive sample concept)
- https://github.com/mexicat/pdoom-video/blob/main/app/src/engine/audio.ts
  (MIT, time-addressable audio envelopes)
- https://github.com/JohnHeibel/PDoomVideo/blob/main/ANIMATION_GUIDE.md
  (no explicit license; ideas only)

Not yet implemented: per-tile GPU early rejection/adaptive sampling, true
instrument separation, multi-model syllable alignment, scene choreography,
new character assets, post processing and direct editor integration. Preserve
R18's native/legacy regression and review real rendered frame evidence.

Original procedural stage: `cinematic_scenes/presets/signal_crypt.json` (analytic primitives, not a skeleton mesh or finished shot). Render with the CLI; no borrowed media.
