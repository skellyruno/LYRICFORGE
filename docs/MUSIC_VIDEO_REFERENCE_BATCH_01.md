# Music-video reference study — Batch 01
Two user-supplied videos reviewed locally. No reference media, audio or frames in Git. Frame-change candidates include effects, flashes and motion; not exact cut counts. Tempo and onset proximity are provisional.

| Measure | Ref 01 | Ref 02 |
|---|---:|---:|
| Duration | 129.21 s | 104.65 s |
| FPS | 23.976 | 23.976 |
| Decoded frames | 3098 | 2509 |
| Candidate visual changes | 137 | 162 |
| Median candidate interval | ~0.75 s | ~0.58 s |
| Median luma (0–255) | 60.35 | 25.16 |
| Candidate changes near audio onset | 75.2% | 80.2% |

## Golden Hour Cinema
Beach silhouettes at sunset, night skyline and moving vehicle/tunnel shots; recurring locations, wide/medium/close coverage, dutch angles, foreground silhouettes, warm highlights, consistent low-key grade. Examples near 0:04 moving roadside, 0:06–0:18 tunnel/vehicle, 0:22–0:24 beach full-body, 0:30 backlit profile.

## Underground Noir
Dark street performance, magenta and blue lighting, spotlight and cast shadow, abrupt black/logo inserts, grayscale depth-like performer/hand silhouettes (0:14, 0:38, 0:46, 0:52), aggressive close shots. Grayscale appearance is not proof of a particular depth model. Prioritize temporal semantic masks, body/hand tracking, scene lighting and short beat accents.

## Direction mixer
Original, Golden Hour Cinema, Underground Noir, Clean Performance and Kinetic Performance. The last two are authored general-purpose modes, not additional analyzed references. Primary/secondary percentage blends numeric pacing, crop strength, grade and restrained accents. Independent camera, grade, accents and cut-speed overrides; project options persist. Legacy Original retains existing renderer. These are 2D crops and color effects, not body tracking, actual depth or physical spotlight reconstruction.

Subsecond tracking accepts 6–900 normalized frames (0.2–30s). Automatic screening checks the available portion of the requested shot up to 45 frames. The full export still validates every frame. Existing saved layers are unchanged.

The first combined run passed 37 of 38 tests (including real FFmpeg blend, browser controls and subsecond render); the compatibility test fixture omitted the existing beat analyzer's first_beat field. Fixed the fixture without changing the assertion. Improved the blend control to a live percentage slider after inspecting both actual browser captures. Baseline strict V3 tracking on 12 manually sampled reference timestamps: 3 performer proposals, 0 successful 1-second performer tracks; surface candidates on all 12, but only one sample had a passing top-two candidate. These are representative exploratory samples, not ground-truth detection statistics. This motivates pose and semantic/depth models, not an unverified claim of improved tracking on the supplied footage.
