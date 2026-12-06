# R18: native editable-stage footage

The existing R17 WebGL2 stage now serializes its bounded draft as scene schema 3. Python validates every object, material, camera and light value and computes the same per-frame uniform values as the live viewport. The native renderer supports a fixed 109-float stage-v1 payload with explicit capability probe; original six-float and stream-v1 protocols are unchanged. The stage shader is the R17 shader with only the desktop GLSL version/precision declaration adapted.

Open Sequence Studio → 3D Scene Stage → Native footage & timeline. Choose resolution and 24 or 30 fps, then Render native take. The existing job lifecycle supplies progress/cancel. A rendered silent MP4 is verified for resolution and frame clock before being registered as an immutable picture asset, with its editable settings retained. Load editable copy restores the draft; Prepare cutaway fills the ordinary layer editor. Add layer and Undo are explicit. Project revision is not changed by rendering or loading. Stage takes are filtered out of the old curve editor.

R18 or newer native executable is required for stage export; older executables remain valid for template scenes. Full 4K is subject to the existing pixel budget (180 UHD frames maximum). No user shader or executable paths, no private media, no schema migration. This is still an analytic primitive renderer, not imported mesh support or photorealism. Windows WGL hardware driver and physical WebView2 still need verification.

CI includes native stage payload validation, exact clocks, UHD render, cancellation, immutable media, browser/native pixel comparison, and actual Sequence compositing/undo.
