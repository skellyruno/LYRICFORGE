# R32 — production evidence and preview reliability

Baseline R31 `ea8dddd1`: all three PR workflows succeeded. Cinematic suite 119 passed, one warning. Exact artifact 15795481212 SHA256 `2b8c7f56b46a3559bc30a75dee6cd15e7610fd8648029e2ae04cfac69b2d9cf0` downloaded and verified. Actual alternate-take screenshots showed a contact sheet collapsed by the inherited 144px image cap. Sustained fixture metadata verified 5400 frames at 30fps / 180 seconds (160x90).

- Remove thumbnail height cap only for comparison evidence; retain responsive natural aspect and increase embedded labels with the bundled Pillow default font (older Pillow fallback). Existing editor design retained.
- Calculate still ranges from the actual contiguous run of frames, including its first frame; exactly three-second holds are now flagged. Clip flags to sampled/known media coverage in full review and take comparison, preserve advisory classification.
- Serialized base-preview requests now clear stale results and restore the current project's controls after a previous-project response or error. No overlapping decodes or saved timeline changes.
- Local exact recovered review and take-comparison modules passed 8 focused tests including real FFmpeg takes. Node delayed request harness passed. Chromium isolated component rendered the real decoded contact sheet at 1280, 860 and 480px widths without aspect distortion or overflow; full app capture requires exact-commit CI. No native desktop/physical GPU or model inference claims; Quick4 archive not recovered this session, no new dependencies.

Keep draft until exact CI and full application screenshots are reviewed. No production or installer changes, no private media.
