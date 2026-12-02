# R15: direct native scene preview and draft camera workflow

The Scene Lab can render an exact sampled frame directly from its validated shader and animation state. Fast (320x180) and Detail (640x360) previews use the existing native renderer, PNG output, and bounded in-memory caching. They do not encode a movie, create a registered take, or change timeline revision. Requests are serialized with a nonblocking process gate; cached results are keyed by renderer/shader identity and sampled parameters. The API validates the project revision before and after rendering.

Automatic preview is opt-in, debounced and latest-request-aware. Manual preview is available independently. The video player remains available for previously rendered takes; previewing a draft cannot mislabel the existing video as a new render.

Four camera presets alter only camera travel and angle. Draft undo is local, bounded, and independent from timeline history. Applying a preset explicitly replaces those two draft curves; other properties and saved media are untouched. Existing native shader formats and saved projects are unchanged.

Verification includes pixel-for-pixel native-frame comparisons, quality bounds, cache invalidation, contention rejection and real browser interactions. Windows requires a compatible OpenGL driver; the native renderer itself is unchanged from R14.
The responsive follow-up collapses optional camera presets to preserve space for the curve and keyframe table. Browser curves now use the same monotone Hermite interpolation as the native engine, including hold and smooth segments. The real browser test compares all 24 displayed frame samples against the compiled native curve.