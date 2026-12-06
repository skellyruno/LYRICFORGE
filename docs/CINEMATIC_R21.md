# R21: editor-connected music direction

R20 baseline: all three pull-request workflows succeeded at a74a4456a6132c4005cfaec1a0340b15ac94990e.
The existing Scene Stage now has an optional soundtrack layer selector and a Crypt Overture
preset. Choose a non-muted saved music/stem layer covering the full stage, set Timeline start,
render a take and prepare its picture cutaway. The native job uses the exact audible source
offset and authored fade intervals. It deliberately excludes mix-dependent ducking. The
director uses normalized spectral analysis rather than actual lyrical semantics. It leaves
the existing soundtrack in the timeline, publishes silent footage, and does not edit the
sequence until explicit Add layer. The draft WebGL viewport remains unreactive; inspect the
rendered take to see music direction. The current editor supports 24/30fps using the existing
cancellable native renderer; the R19 60fps shutter CLI remains separate.

Directed take identity includes the base stage render identity, exact native animation
payload digest, source asset/layer identifiers and timeline/source offsets. Old take schema 1
remains readable; directed takes use registry schema 2, with no changes to the saved
Sequence or stage schema. Source selection is project scoped, no client-supplied filesystem
paths or shader code. Source stat and revision checks, bounded cancellable FFmpeg analysis,
atomic publication and original no-overwrite behavior. UI refuses prepare-cutaway after
moving the start or selected source range; manual timeline edits and changed fades/mix after
render may still desynchronize the take and should be reviewed. R20 preset uses only original
analytic primitives; not production character art.

Tests cover selection offsets, deterministic payload, cancellation, invalid/muted ranges,
native silent video and distinct legacy/directed registry entries. Existing browser test
extends to actual music upload fixture, render, compact/wide screenshots and explicit
timeline placement. These are authored tests, not proof until executed.
No neural model or Blender execution, sustained UHD60 or physical Windows GPU verification
in this pass. Quick4 archive not recovered. Keep draft until actual CI and visual review.

## Runtime and visual review
The corrected implementation at 79e15ea745bc793f43464bda332c47aa86a3ccc2 passed the native renderer and actual
Chromium browser end-to-end workflow, after fixing an API source-write syntax
defect and a shadowed Python time module. The final controls move timeline start
ahead of the render action, display a context-aware action label, and capture
a decoded frame rather than a loading spinner. Re-run exact final CI.
Recovered Quick4 November 26 and December 1 source cache archives and Blender
4.5.17 LTS archive from Library; verified SHA-256 against recovery records.
Blender now executes locally, but is not yet a direct editor render backend.
The original procedural Blender asset is in tools/blender/crypt_relic.py;
it was executed on CPU Cycles at 960x540, 24 samples, final frame 36 in
20.92 seconds (106 scene objects, 96-frame authored animation at 24fps).
Three actual renders reviewed: widened the camera, reduced eye glare,
unified cranium/jaw surfaces and removed detached face geometry. Still a
stylized prop, not a production character rig. No imported media or models.
Use the existing footage import after rendering a Blender clip separately.
No claim of a full 96-frame render, shader parity, or physical GPU validation.
