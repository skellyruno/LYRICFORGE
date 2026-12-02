# R14: native rendering portability and interactive scene workflow

R13's existing three shader templates and independent animation-track format are unchanged. The native executable now supports a driver probe, UTF-8/Unicode-safe shader paths on Windows, exact binary I/O and actual completed-frame progress. Linux retains EGL/OpenGL. Windows builds the same desktop GLSL through a hidden WGL 3.3 core context and offscreen framebuffer using the system OpenGL driver; no new bundled graphics dependency.

## Windows development setup

From an x64 Visual Studio Developer Command Prompt:

    cinematic_scenes\build-windows.cmd
    cinematic_scenes\scene-renderer.exe --probe
    set SKELL_SCENE_RENDERER=%CD%\cinematic_scenes\scene-renderer.exe

Start Motion from that environment. A driver without WGL 3.3 support returns exit 78 and a diagnostic. This is not a software fallback; install a suitable vendor driver. CI builds the executable and checks its native protocol, runs real GPU/GL pixels if supported, and explicitly skips those tests when the runner reports missing WGL 3.3. The ordinary installer is unchanged.

## Scene Lab workflow

Scrub the scene's frame clock and inspect the selected curve value. Compile for exact native samples; add a key at the selected frame. Render jobs report completed native frames, then publication; cancellation uses the existing job cancellation endpoint. Prepare cutaway fills the existing layer editor with the selected immutable take and proposed placement, without committing a layer. Add layer and Undo remain explicit. Existing takes and timeline revisions are not overwritten.

The Linux CI gate now exercises actual compiled shader footage and the real Sequence Studio UI using Playwright, verifies placement/undo and cancellation, and records wide and compact screenshots. Tests use generated fixture footage only. Windows hardware/GPU performance and physical WebView2 still require validation. No private assets are included.

The follow-up layout uses responsive side-by-side curve editing and scene preview, theme-consistent number fields, explicit empty asset states and a frame scrubber linked to the matching rendered take. When the draft changes, the previous preview is clearly marked stale; it is not presented as a render of the new settings.
