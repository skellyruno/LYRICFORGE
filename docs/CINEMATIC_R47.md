# R47 — production delivery and historical QA recovery

Baseline R46 7d31cdf: five exact-head workflows green. R47 preserves the current production board, reference role and version checks, Blender provider, lyric clock, timeline schema and rough-cut XML exporter. This batch does not change approved visuals or claim model inference.

- Generated ComfyUI takes now verify every output packet PTS against the 30fps edit clock (including B-frame decode order), reap FFmpeg on cancellation or timeout, and publish without clobbering an existing target or symlink. Temporary and destination files are on the same project filesystem; filesystems without hard-link support fail closed. Existing immutable registry and board attachment guards remain.
- Recovered the historical expressive voice input-validation test without enabling archived inference workflows.
- Restored historical Windows installed capture readiness and painted-content checks, with startup PID marker to reject previous-launch log lines. Native Windows execution and actual screenshot inspection are required; the pixel heuristic is not visual approval.
- Local helper tests: 4 passed using real FFmpeg/ffprobe fixtures, cancellation, timeout, process error and no-overwrite/symlink checks; dependency studio_media_probe blob matches R46. Full exact commit integration, Windows checks and native capture remain pending. No real ComfyUI/Blender model run, sustained physical GPU 4K, NLE import or end-to-end quality approval.

No private media, no new mandatory dependencies, no main merge.
