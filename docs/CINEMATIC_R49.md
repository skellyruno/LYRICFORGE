# R49 — cinematic packaging and release test admission

R48 follow-up confirmed both OS JavaScript smoke gates passed. The full application and Windows packaging then failed during Python collection: three geometry suites needed OpenCV and two native suites assumed a renderer configuration. Include OpenCV in runtime requirements, run native-only checks when the dedicated backend is configured, and retain the real-render CI job. Fix malformed path filters and explicitly execute sparse/multiview/calibrated depth/horror suites in cinematic CI.

Source audit found the Windows packaging previously omitted FFprobe, native scene renderer, shader resources and Python sources used for immutable scene identity. Build and ship these resources; configure the bundled renderer by default without overriding operator settings. Frozen self-test verifies native protocol, graphics availability, FFprobe and OpenCV. Missing WGL is reported, not treated as GPU evidence.

Use a current-payload installer verification mode independent of the fixed historical baseline: hash every file, verify producer revision and installed identity, check workspace preservation, capture the actual installed window. Preserve canonical installer verification unchanged.

No-clobber publication now uses same-volume Windows rename (which refuses existing targets), removing the Windows hard-link requirement for staged takes, scene media, board archives and export bundles. POSIX still uses atomic hard links and fails closed if unsupported. Package size may grow due to FFprobe/OpenCV; existing file-size/model guards remain active.

Exact-head CI and real UI inspection required. No claimed live model inference, production GPU benchmark or NLE import. No schema migration or main merge.

Baseline R48 real-render CI passed. Downloaded actual editor evidence; production-board element screenshot was clipped by the fixed header and scroll viewport, so R49 captures the real viewport at both top and action row (no editor redesign). Local 10/10 regression tests passed for publication, real FFmpeg conform, cancellation and runtime admission (mock native probes); exact committed blob hashes matched. R48 archive ffprobe: 90-frame 720p/30fps assembly with 3.000s audio and video; 24-frame 360p/30fps Blender preview; 24-frame 3840x2160/24fps native stage; 5400-frame 160x90/30fps 180s sustained fixture. These are not physical-GPU or production-model proofs. R49 Windows installer and screenshots remain to be verified.
