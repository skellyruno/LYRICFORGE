# R35 — review-first local production campaign

Maestro v4.3.1 (https://github.com/Blizaine/Maestro, tree a1b152440326139b1589b497168991a3f9f47741) informed this independent implementation of bounded queues, reference ordering and resume. No upstream source or weights copied.

Extends R34's global coverage optimizer. Queue up to six unresolved shots with a reviewed digest, pinned recipe hash, ordered authored reference versions, deterministic seeds, exact native frame demand, explicit 900-frame and 600 720p-equivalent workload ceilings. Pixel-frames are not a VRAM estimate. Existing selections and protected edits remain untouched. Serial local ComfyUI generation preserves immutable assets and registered takes; after a failed batch replan to skip existing matching renders. Unattached assets can be registered manually. No automatic selection, model installation, remote API or timeline overwrite.

Existing board gains a campaign panel and preview/run controls. New unit tests cover determinism, ordering, limits, preservation, version invalidation, and resume. Exact combined CI and browser capture required. Actual GPU model inference, lip sync, physical continuity, WanGP integration, model management, native Windows editor, sustained UHD and full release remain outstanding. No main merge or installer changes.
