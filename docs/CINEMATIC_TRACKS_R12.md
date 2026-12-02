# R12 cinematic tracks (development candidate)

R11's camera, angle, mechanical phase, exposure, key light and atmosphere shared a single keyframe clock. This additive backend introduces schema 2 with independent bounded tracks, monotone cubic spline easing, intentional hold boundaries and explicit locked keys. Legacy scene values can be converted without changing sampled linear/smooth/hold motion. The binary payload is compatible with the local R11 EGL scene renderer. No existing saved sequence is migrated or overwritten.

## API

POST /api/projects/{pid}/sequence/cinematic-tracks/compile with revision and scene returns the normalized draft, ordered fields, and sampled values. POST /api/projects/{pid}/sequence/cinematic-tracks/review additionally takes music_layer (existing timeline layer ID), at (30 fps sequence frame), channels (selected property names) and radius (scene frames). The review decodes the overlapping portion of registered local music, taking the source trim into account. It returns a proposal, not a mutation. Locks and holds are protected; stale revisions are rejected. Neither endpoint accepts filesystem paths or user shaders.

## Validation and limitations

The curve engine and soundtrack-review helper were locally regression-tested against the recovered R11 source candidate; the GitHub branch is based on the existing tracked-timeline PR. Exact-commit CI remains required. The R11 template GLSL backend, existing local campaign assets, camera/title/stem editor UI, and desktop integration are not included in this initial port. No private audio or video is committed. This is not a photorealistic general-purpose 3D scene editor. Native Windows interaction remains unverified.
