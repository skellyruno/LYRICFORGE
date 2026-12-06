# R13: cinematic consolidation candidate

R12's independent six-track sampler and soundtrack review are now connected to the recovered Linux EGL/OpenGL scene renderer. The chamber, bronze mechanism and engraved seal shaders preserve the exact R12 source. No private recordings, video plates, binaries or external media are included.

## Local opt-in
Install an EGL 1.5/OpenGL 3.3-compatible Mesa or vendor runtime and FFmpeg, then run:

    bash cinematic_scenes/build-linux.sh /absolute/path/to/scene-renderer
    export SKELL_SCENE_RENDERER=/absolute/path/to/scene-renderer

Start Motion normally. In Sequence Studio, load a project and open Cinematic Scene Lab. Set a template and length, edit the six tracks, compile native curves, optionally review soundtrack alignment, then explicitly render. Rendered takes are immutable project-local assets. The editor does not replace existing timeline footage automatically. Use Picture cutaway to place a take. A configured renderer path is an operator setting, not a project-supplied executable.

Cinematic titles, source-clock camera curves, overlapping non-ducked audio stems, advisory music cut review and a 2160p sequence option are additive. Existing tracking, participant and editorial code is retained. 2160p with tracking/participant/editorial layers is deliberately rejected pending validation. The general-purpose 3D mesh editor, native Windows GPU backend and desktop interaction are not yet verified. Original procedural shaders are not claimed to be photorealistic.

## Verification gates
The recovered source was compiled locally and its 22 selected regression tests passed (including all three actual scene renders). The exact combined repository commit requires its own CI verification. The new workflow compiles the renderer, renders real templates, checks source-anchor edits and titles, tests stem exports, and preserves render-frame evidence. Existing tracked-timeline tests remain intact. Browser/Windows interaction must still be exercised before merge.
