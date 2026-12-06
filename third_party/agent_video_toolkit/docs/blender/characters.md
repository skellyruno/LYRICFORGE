# Characters

Part of [Blender in the toolkit](../blender.md), which has the setup, the timings and the list of pages.

A cast member is a description in JSON, not a model file: a build, a face, hair, clothes and accessories, each a
named choice or a hex colour. An agent can write one from a sentence or a photo.

```json
{"id": "maya", "seed": 12,
 "body":    {"build": "slim", "skin": "brown"},
 "face":    {"shape": "oval", "eyes": "brown", "brows": "thin", "nose": "small", "beard": "none"},
 "hair":    {"style": "bob", "color": "grey"},
 "clothes": {"top": "shirt", "top_color": "#2E7D5B"},
 "accessories": ["glasses"]}
```

- Whatever is left out takes the default character's look, or, with a `seed`, is drawn from the seed: `{"id":
  "extra", "seed": 41}` is a whole person, and the same person on every machine.
- A character can live in its own file and be named with `"from"`; fields beside it override the file, so one
  video can change the costume and keep the person. A kit keeps its cast in `kits/<name>/cast/`
  (`kits/example/cast/maya.json`).
- A field that isn't one of its choices is a spec error that lists the choices.
- Every character is built on one rig, so every acting verb works on every character. They are caricatures in one
  cartoon style, not likenesses.

The full table of choices is in the skill.

## On their feet

A character sits at the desk unless the cast entry says `"posture": "stand"`, with `"at": [x, y]` and `"facing"`.
From there the verbs are `walk` (to a spot, turning into it and out of it), `turn`, `sit_down`, `stand_up`, and for
the set `open_door` and `pull_in`. The feet are planted: a foot on the floor stays where it is while the body
moves over it, and the report's `ik_max_error_m` says so (under a centimetre), naming the limb and the second if
a step was too far. Three shot types film someone standing: `full`, `feet` and `tilt_up`; `"follow": true` makes
any character shot travel with a walk (the camera glides: its path is the walker's, smoothed over about a second).
A walk is a straight line with a turn at each end unless it has `"curve": true`, which walks one bend, the body
leaning into it; `"heading"` is the way they are going as they arrive.
The clay cast gets its leg controls only when a spec uses one of these, so a desk-only spec renders exactly as it
did before they existed.

The posture verbs are built from the same few pieces, so they move alike: the eyes and head lead, the weight
shifts before a foot lifts, the chest follows the pelvis and the hands follow the chest, a move lands a little
past its mark and settles, and one side goes before the other. Hands are put on things (the knees, the desk's
edge, a door handle with `"by"` on `open_door`) and stay on them while the body moves.

Contact is measured on every frame and fails the check: a foot under the floor, a hand inside the body, the body
through furniture, a planted foot sliding, a hand off what it holds. The report says which, how far and when
(`body_problems`), and `moves` gives each posture verb's timing spread. The table is in the skill.

Two checks look for flicker. `check` fails a set where two objects of different materials have faces in one
plane that a camera sees (`set_problems`): the renderer draws one or the other from frame to frame. And `render`
reads the finished frames at points of the set that stand still: one that jumps for a frame and comes back, five
times on one object in a shot, fails the render (`render_checks.json`). The level is read at the point's exact
place in the frame, between pixels. Read at the nearest whole pixel, a slow push-in over a board with writing
on it stepped the reading a pixel at a time across the letters, and the lecture hall's board was reported as
flickering on 104 frames with nothing to see; a surface with a picture on it is now read as smoothly as a
plain one, and two faces in one plane are caught as before.

Lights coming on are a jump that comes back: exactly what the render check looks for. The frames where a `lights`
beat changes the light are written beside the still points (`light_changes`), and only those frames, with one
either side, are not read; `render_checks.json` lists them under `not_read`. Everywhere else a stutter still
fails, and a fight between two faces beside them is still caught (`tests/python/test_blender_spec.py`).

A still point is read only where the flat patch round it covers enough of the picture, and from the back of the
lecture hall (16 m, a 26 mm lens) the 2 cm patches cover a fraction of a pixel: the first 203 frames of the
opening had no points at all, lit or dark, so nothing in the wide part was ever read. Big surfaces (half a metre
or more) now also carry far points with a 12 cm patch. Proven on the room shot as rendered: a patch of wall made
to flicker on frames 31 to 91 now fails (it passed before), and the lit opening still passes. They found a real
fault at once (below, the shadow pool).

## A character from a generated 3D model (experimental)

The clay cast is built from a description. A fitted model is a 3D character made elsewhere, put on the same
rig, so the same verbs and shots work on it. The pattern, one step each:

1. **A character sheet.** One front view of the character standing in an A-pose (arms away from the body, legs
   apart), plain background. Draw it, or generate it: `flux2.py` for an invented character, `image_edit.py` then
   `flux2.py --input` to stylise a photo. For a character of a real person, take the photos with
   `uv run tools/reference_capture.py --out projects/my-character/reference`: a local page talks the sitter
   through eight poses (front, both three-quarters, both profiles, a smile, glasses off, full body), counts down
   aloud so they can look away from the screen, and keeps the sharpest frame of a short burst. It needs a browser
   and a camera, the photos stay on the machine, and the person in them decides where they go next: keep them
   out of a public repository.
   To choose a style, make a few first: `image_edit.py` with the full-body photo and a front photo as its two
   inputs (`--input full-body.jpg front.jpg`), one prompt that says "image 2 for the face" and describes the
   person, the clothes and the A-pose, and only the style line changed between runs (an animated feature, a clay
   puppet, a game hero, toon shading), all at one seed. Lay them side by side and let the person pick. Then make
   the side, back and open-hands views from the one they picked with `flux2.py --input picked.png`:
   Qwen-Image-Edit restyles well but cannot turn a figure round. Ask for the feet under the hips, not wide apart:
   a wide stance spreads wide trousers or a skirt with the legs. The rig measures how far a hanging arm has to
   clear the hip with each leg swung in under its hip, as the character stands, but cloth that was generated
   spread out stays wider than it would hang.
2. **A model.** Any image-to-3D service that returns one textured GLB. Through the Blender MCP server's
   `generate_3d` it is one generation, a minute or three, and may cost a credit on that service: check before
   you run it. With MCP for Blender Premium, Premium being on is not enough: tick **Meshy** in its sidebar (N in
   the 3D viewport). Until then `get_addon_status` lists every generator as off and a generation is refused,
   which costs nothing. Start the body and the open-hands model one after the other: they generate side by side.
3. **Fit it.** `uv run tools/blender_render.py fit --model lead.glb --fit fit.json --out lead.blend --preview fit/`
   binds the model to the rig in its own A-pose: nothing is re-posed or stretched. `fit.json`
   holds what the fit can't yet see by itself: the joints (shoulder, elbow, wrist, hip, knee, ankle...), where the
   clothes end and the head starts, and the eyes, brows and mouth, all in metres read off a front view. The
   painted eyes and brows are erased, because the rig's own are placed there and move (unless the painted
   face is kept, below). The face also takes
   `mouth` (where the lips meet: under a moustache, its lower edge), `mouth_width` (corner to corner; under 18%
   of the face's width fails the check as too small to read), `moustache` (true when the upper lip is under
   hair) and `chin` (the height of the chin's underside). From these the fit builds a lower lip, teeth and the
   dark of an open mouth on the model's own lip line, smile, frown and jaw shapes in the head's surface, and
   skin-coloured lids that close for a blink or a wink. A brow hidden under a fringe goes in `brows_hidden` (its
   index in `brows`, the character's right first): the rig still gives it a brow, and nothing is erased there.
   **The painted face.** Before anything is erased the fit reads the face that came painted on the model and
   prints it: each eye's opening, its iris and pupil, how much of the iris the upper lid covers, the lash line,
   the lips. `check` then holds the rig's eyes against the painted ones (`face` in `checks.json`:
   `painted_eye_m`, `painted_lid_over_iris`, `eye_tall`) and fails when the rig's are over 1.5 times as tall,
   which is a stare. A cartoon model passes: its painted eyes are round, wide open and the size the rig makes
   them (two came in at 0.98 and 1.26). A model painted nearer to life does not: one had eyes 32 by 15 mm with
   the lid over 13% of the iris, and the rig put 40 by 30 mm white ovals with a bare iris over them (2.0).
   For that kind of face put `"paint": "keep"` in the fit's `face`. Nothing is erased, so at rest the face is
   the model's own, texel for texel, and only what has to move is cut from the paint:
   - each eye is a thin patch 0.6 mm over the painted one, shaded with the body's own normals. It draws the
     white with the iris painted out, the painted iris as a disc that slides inside the opening for a glance,
     and a lid in the skin's colour that comes down from the painted lid line for a blink or a wink, its lash
     line ending along the whole of the lower lid. The same controls move it that move the rig's eyes, so no
     verb changes;
   - the brows stay painted and ride the skin: two shapes in the head for each lift and tilt the forehead over
     the eye, driven by the brow control;
   - the lips stay painted and smile shut (the head's smile and frown shapes move them), and they are the lips
     of the open mouth too. The fit reads the line where they meet as a curve across the mouth, and the jaw
     takes the whole lower lip down from just under that line, so the painted lips part. Behind them goes only
     the dark of the mouth and a band of upper teeth, lying on the strip of skin the jaw stretches and moved by
     the same shapes as the head, so it covers that strip from any side. `happy` is a closed smile on such a
     face; teeth come into sight once the lips are well apart (`grin`, `shocked`, speech). A round mouth
     (`shocked`, an o in speech) draws the painted lips in with a `pucker` shape in the head.
   What it cannot do: the eyes open no wider than they were painted (`shocked` is brows and mouth); the shut
   lid is one flat skin colour, right for a blink and plain in a held close-up; a soft painted brow cannot be
   lifted off its skin as a part of its own (cut out by colour it took the lid's crease with it on one face
   and half the brow on another), so a brow moves a few millimetres with its skin, not across it. Each brow's
   skin is its own half of the forehead: where the two reached across the middle they added up and the skin
   between the brows moved further than either brow. `face` in `checks.json` has `brow_squeeze`, the shortest
   the brows' furthest tilt makes an edge of the forehead against its length at rest (0.75 on one face; under
   0.5 fails as a crease). The iris is found by the first strong step in brightness going out from its middle,
   not the sharpest: a black liner's outer edge against skin is a sharper step than a brown iris against the
   white, and read by the sharpest an iris came out twice its size. A coloured iris painted in rings (a dark
   rim, a paler band, a dark ring round the pupil) has steps inside it as sharp as its rim: one was read as a
   disc the size of its pupil, a radius too high, with the lid over 68 to 83% of it, and the eye at rest showed
   a crescent of the wrong iris. Where an iris's sides show against the white, the iris is now the circle
   through those points (41% on that eye, and clean). Three more things a hooded eye and a kept mouth showed:
   - **A shut lid is measured column by column.** Against the tallest column alone, the shutting edge kept the
     upper lid's curve all the way down and met the lower lid in the middle only: a blink left the corners open.
   - **Under a hooded lid a patch needs finer cells and more room.** At 1 mm cells and 0.3 mm off the skin, the
     lid's sharp edge came through the shut eye as a row of dark dashes; 0.5 mm cells at 0.6 mm do not.
   - **A wink's brow dips less on a painted face.** The brow is the skin over the eye and the eye's patch does
     not move with it: dipped as far as a separate brow, the skin came down through the shut lid.
   - **A second pair of lips reads as a sticker.** The rig's own lip tubes and a full-width band of white teeth
     over painted lips were a white bar in a grin on one face and pink tubes on another. Opening the painted
     lips themselves, with matt teeth in the mouth's shade, reads as a mouth on both.
   - **The review sheet has to catch a blink shut.** `sheet` took its blink and wink stills 0.3 s after the
     lid shut, half open again, and a blink that closed read as one that did not. A beat's `at` is the moment
     the lid is down.
   For a face you are working on, a loop faster than the whole sheet helps: a 10 s spec of the faces alone,
   `check` to build it, then `lib/blender/sheet.py` on the built `scene.blend` with your own `views.json` of
   close stills (about 20 s a turn; `projects/ireland-in-the-telling/characters/cessair/work/v4/face/loop.sh`
   is one, and it takes any character file, so the same turn runs on a second character). Keep the rig's
   face for cartoon eyes with long painted lashes: the lid line is read between the lashes and a blink comes
   out ragged. The fit refuses `keep` when it finds no painted eye (white beside an iris) where `eyes` says.
   **Hands with fingers** are optional: `"hands": {"model": "lead_open.glb"}` names a second model made from
   the same sheet with the hands open and the fingers apart (one more generation). Only its hands are used.
   The fit finds each by its skin colour up to the cuff, finds the fingers and thumb, uses the better formed
   hand for both arms (mirrored for the other), seats it in the cuff with the palm toward the leg, and gives
   every finger two bones. A generated thumb stands off the palm on a thick wedge (its root about 40% of the
   hand's length out of the palm), so the fit presses what stands in front of the palm in towards it, until the
   thumb's root is 8% of the hand's length out: the wedge thins evenly, the cuff ring and the fingers do not
   move. The fit prints the depth before and after and how far any edge was stretched, and fails if the root
   still stands over 20% out (a hand like that rests on its thumb), or if an edge was stretched over 3x (two
   bodies came in at 1.2x and 1.6x). A thumb that was made near the palm already (16% out) has a thin web and
   no wedge to thin: moved whole, with the skin beside its root hardly moving, it stretched the edges between
   them 5.2x and the web folded over itself, a torn patch at the thumb's root in a close shot. So when any edge
   passes 2x the move is spread over the skin round the thumb, each vertex taking the mean of its neighbours,
   until none does (one round took that hand to 1.5x; the fit prints the rounds). The fingers are listed thumb,
   index, middle, ring, little on either hand.
   **Sleeves near skin's colour.** A hand is found by flooding out from the fingertips over vertices whose hue
   is within 0.1 of theirs, and it stops at the cuff. Brown or tan wool is nearer than that (a peat-brown tunic
   was 0.07 from the skin), so the flood runs up the sleeve: the fit reads the body's hand as 25 cm long, puts
   the wrist joint up the forearm and leaves the model's own hands on the arms beside the new ones. Watch for a
   body's hand over 21 cm in the fit's output. `"hue": 0.05` in `hands` tightens it for both models,
   `"donor_hue"` for the open-hands model alone. A hand read wrongly also reads its skin's colour off the sleeve,
   and the donor's hands are tinted to the body's skin by that colour: a tint over 1.5x on any channel turned one
   pair of hands white, so the fit now refuses a tint that big (`WARN hands`) and leaves the hands as made.
   **Make the open-hands picture close.** In a full-length picture a hand is about 60 pixels long, and the model
   comes back with fingers joined (one came back with four). Crop the front view to the hips up before the edit
   that opens the hands, and ask for the fingers pointing along the arm with the thumb beside the palm: a thumb
   that sticks out sideways is the furthest point of the arm, and the hand is then measured from it. A model
   made from a half figure comes back sized as if it were a whole one (1.8 times the body), so the fit scales a
   hands model to the body's arm span before it looks for the hands, and says so. Keep only the arms of it in a
   repository, cut well above the elbow: a cut inside the forearm is the narrowest slice of the arm, and is
   taken for the wrist.
   A model made from a picture of open hands has the picture's background baked into the sides of the fingers
   and the webbing between them, grey streaks down every finger once the hand is on an arm. The fit paints
   every texel of the hands that is nearer grey than skin's hue as skin, as light or dark as it was, and prints
   the share (0.5% on the hands that showed it, under 0.2% on two that did not).
   A second generation of the same character comes with hands a fifth to a third too long, so the fit makes the
   donor's hand as long as the body's own, cuff to fingertip, and prints both lengths. `"scale": 0.7` in `hands`
   sets the donor's scale by hand instead (the fit then prints what would have matched). The wrist joint is put
   where the hand meets the cuff, whatever `fit.json` says: read off a still it lands some centimetres up the
   sleeve or inside the hand, and then the sleeve folds where there is no joint. A nub the generator left on a
   hand is smoothed flat with `"smooth": [[along, out_of_palm, across, radius]]`, in cm on the fitted hand from
   the middle of the knuckle row (the back of the hand is negative out of the palm).
   **Try the body's own hands first.** When the body's fingers are apart (a cloakless A-pose from Meshy came
   that way), name the body's own model as the hands model: `"hands": {"model": "body.glb"}`. It costs no
   generation, the skin already matches, and the hands are the right size. The fit cuts them off, gives every
   finger its bones and puts them back. If it says it found no fingers, check the tolerance before giving up:
   with a sleeve near skin's hue the hand ran up the arm and the fingers were lost in it (`"hue": 0.05` found
   five on a body that gave none at 0.1).
   **Hands drawn nearer to life: which finger is the thumb.** The thumb is found as the finger whose web is
   deepest. On a slim realistic hand the little finger's web can be as deep (6.3 cm from the wrist against the
   thumb's 7.1, on a hand of 17): the little finger was taken for the thumb, the palm was read off it, and the
   hand was seated back to front and bent out at the wrist, its fingers curling away from the leg. Where the
   two deepest webs are within a tenth of the hand of each other, the thumb is now the one that points away
   from the other three fingers, and the fit says so. The fit's line for the hand it kept now ends with how far
   the thumb stands off the palm and how the fingers curl: a "left-arm hand, which is a right hand" with the
   thumb under 10% off the palm is a warning, and `"side_from_arm": true` in `hands` then takes each hand as
   the one its arm says (for a thumb held out level with the palm, which reads as on either side of it).
   **The hands' surface is the body's.** A generator's own material can come with metallic at 1 and no map
   (Tripo's does). A body whose material was set matt when its head was joined on then had hands that drew as
   dark metal beside it in plain light, though the two textures matched. The fit sets the hands' metallic,
   roughness and specular to the body's where both are plain numbers, and prints what it changed.
   **A wide cuff stays with the forearm.** `"cuff_with_forearm": true` in `hands`: what the body still has on
   a hand's bones once its own hands are off is the end of the sleeve, and a wide cuff that turns with the
   wrist is cut by the hand inside it (creases at its edge, skin through the cloth in slits, 45% of the last
   6 cm of one cuff on the hand's bones). With the setting that cloth goes to the forearm (2.5% left) and the
   cuff is a stiff ring the hand turns in. Not for a bare arm.
   **A body in an A-pose stands relaxed once its hands have bones.** Kept whole on one bone, open hands hang
   as they were made: palms back, fingers apart, on a wrist joint read off a still (one was 5.6 cm from the
   cuff, out in the hand, so the hand bent at its knuckles and its heel stayed in the sleeve). Naming the
   body's own model as the hands model is the setting: the wrist joint goes to the cuff, the hand hangs palm
   to the leg with the fingers curled, and the arm tips out only as far as that hand needs.
   **A dark sleeve of skin's own hue.** Dark brown wool was 0.04 from pale skin, nearer than the skin's own
   spread: at a `hue` of 0.05 the hand ran up the sleeve, and at 0.03 it came back in shreds, since parts of
   the skin itself were left out. `"light": 0.6` (or `"donor_light"` for the hands model alone) also leaves out
   any vertex under that share of the fingertips' brightness. Read the colour along the arm before guessing:
   `projects/ireland-in-the-telling/characters/cessair/work/v4/hands/probe_donor.py` prints it every 2 cm from
   the fingertips. An open-hands model with clawed fingers that hang down from the palm is still no use: the
   hand is seated by the way its fingers point, and those came out across the forearm.
   **Fingers that are free keep their own skin.** Weights across the hand are shared by where a vertex lies
   between two fingers, which suits a mitten. On fingers free from the knuckles, the side of the index that
   faces the middle finger went half with the middle finger, and a point left a sheet of the index's skin
   behind with the curled fingers (the check's skin stretch read 4.1x). The free part of each finger, found
   where the hand's surface splits, is now all its own, and the step is spread over the web under it. On a body whose hands came from a second model with
   joined fingers (mitten-like, four fingers read), fitting again with this step took `point` from passing to a
   4.3x stretch: keep such a body's earlier fit, or give it a better open-hands model first.
   **Dark flecks at the cuff and nicks on a finger** are faces painted from between two patches of the texture
   (the cap that closes the wrist, slivers left by the reduction), showing the atlas's unpainted ground.
   Painting texels cannot reach them, so the fit paints each from one texel of plain skin and prints the count.
   **Look at the hands in every shape.** A loop like the face's: a 10 s spec that holds each hand shape in
   turn, `check`, then `sheet.py` on the built scene from four sides and a tile of both hands cut out round
   the wrist joints (`.../cessair/work/v4/hands/loop.sh <name> <cast.json>`, about a minute, any character
   file). `point` is the shape that shows joined or badly weighted fingers; a fist hides them.
   **Measuring.** Read the joints off the model, not the sheet: render orthographic front and side stills of the
   GLB in Workbench (flat light, texture colour) with a centimetre grid over them, and print horizontal slices of
   the mesh every 2 cm (each slice's runs of x, with their y). The slices give what a still hides: the neck is the
   narrowest slice above the shoulders, the chin is where the slice's front jumps forward, an arm is the run that
   splits off the trunk, and its centre slice by slice draws the arm's line down to the hand. In a side still
   seen from +x, the character's front (-y) is on the left. Legs hidden in wide trousers or a long skirt have no
   slice of their own: put the knee on the line from hip to ankle. Slice both arms: a generated model is seldom
   symmetrical, and the joints are written once for the left and mirrored. Where the right side differs by a
   centimetre or more, give it in `"joints_right"`, written the same way (x positive): Nell's right arm hung 3 cm
   nearer her body at the elbow than her left, the mirrored elbow stood outside it, and the inside of the arm
   went to the spine (the fit fails that, below).
4. **Name it.** A character file with `"model": "lead.blend"` beside it, and `"accessories": ["glasses"]` if they
   wear them. Keep the folder in a kit (`kits/<name>/cast/`).
5. **Look at it** before writing beats: a `check` of any spec with the cast entry swapped, and read the contact
   sheet. Arms up, hands on head and sitting show the skin weights at their worst. The walk-in
   (`tests/fixtures/blender-fitted/enter.json`) is the one every fitted character passes. Its cast `at` is set
   per character: shorter arms stand nearer the door (3.46 for Conal, 3.32 for Mara), and the check says how
   far short the hand is. A hand that reaches the handle but strains shows as the IK reach error at the door's
   frame (`ik_worst` in `checks.json` names the frame and limb).

What the fit does for you: legs that touch in the model (shoes generated as one piece) are parted, since a face
joining one leg to the other tears across the gap on the first step; weights come from a clean stand-in body on
the same joints, copied only between
surfaces that face the same way (so a sleeve does not take the chest's weights), and kept inside the sleeve, whose
thickness is measured round the upper arm and round the forearm on the side away from the body; the other way
round, from half way down the upper arm to the wrist a vertex that is half arm or more and far nearer the arm than
the middle of the body keeps none of the body's weight (a forearm hanging by the hips takes some of the hip's, and
typing it sagged 3 cm into the desk), and the fit fails a forearm whose inside moves with the body, counted as
edges running straight from forearm to body (none on a free arm); bends
keep their volume; the seat is as high as the character's knees and the desk comes to its hands, so nobody is
stretched to fit furniture.

The furniture and the reaches come from the body's own measures, so a build the rig was not worked out on still
sits at its desk: the desk's underside stays over the thighs and a hand resting on them (long hands on short arms
hang deep under the wrist, and a desk set by the hands alone came down into the legs); the keys' near edge comes to
the fingertips, a hand's reach from where the wrist is comfortable; two hands on the keys lie 30% of a hand's
breadth apart, measured on the mesh (broad hands on narrow shoulders met in the middle); a hand on a thigh stands
off the leg's skin as it is posed on that frame. A reach is measured from the shoulder joint where the fit put it,
front to back as well as across and up: on a deep chest the joint is some centimetres behind the middle of the
body, and measured from in front of it every reach asked for more arm than there was (a wrist 14 mm short of its
target sitting down, and a hand that strained at the door from a start spot found that way). Pulling in to the desk, a hand takes the desk's edge only if it
can lie flat there in front of the shoulder; otherwise the hands lift off the lap while the desk is still far off
and wait over the keys, held level with the palms down and the fingers out, as they will lie on them (left to
follow the forearm they pointed up off a low elbow, curled, like fists held at the chest; sloped as on the keys
they drooped). Until it lifts, a hand on the lap rides the leg: the chest leans into the pull, and a hand
held to the chest went 2 to 3 cm down into the thigh with it. A hand on its way to or from its own leg is kept
clear of it on every frame: the two ends of the path are each clear, the straight line between them is not
(sitting down, the thigh comes up under a hand that hung beside it, and wide trousers stand further out at the
fingertips than at the wrist), so each fingertip is measured against the leg's skin beside it and the wrist is
moved out by what is short. That took one body's fingertips from 1.4 cm inside the thigh to outside it.

**Reducing a model, in the fit and for a repository.** A generated model's texture is an atlas of hundreds of
small islands. Blender's Decimate collapses edges wherever it likes, and an edge collapsed across the border of
two islands leaves a face with corners in both, painted with whatever lies between them in the atlas: a shard
of the wrong colour by an eye, a notch at the end of a brow, grey down the side of a finger. Welding the seams
first (merge by distance at 0.00001) stops the mesh opening into cracks, but not this. So the vertices on a
seam (those whose face corners do not all carry one UV) are held out of the reduction with a vertex group, and
the faces come off the insides of the islands. The fit does this itself and prints the share of faces left
painted from the wrong place: each face's middle is looked up in the texture where its own corners put it and
where the nearest point of the model as it was had it. Reduced across the seams that share was 1.13% and 0.80%
on two bodies, and seam-safe 0.02% and 0.01%; over 0.2% fails. Before it reduces, the fit also takes off the
stray triangles a generator leaves standing on the surface (an edge shared by three faces) and closes pinholes,
and prints both counts.

To keep a model in a repository use the same reduction:
`uv run tools/blender_render.py reduce --model lead_gen.glb --out lead.glb --faces 60000 --texture 1024`
(`--faces 0` only shrinks the texture). Reduce it no further than the fit's own size (`"faces"` in the fit file,
150,000 by default for a body): a body that passed every check at that size failed the sleeve check at 60,000
faces, because the measure reads the mesh's edges and coarser cloth has longer ones. A character fitted at
60,000 from the start (Mara, Nell) is measured at that size. A model already reduced across its seams keeps its
shards: reduce it again from the original. The printed share reads high on a body far coarser than that: at
20,000 faces Mara reads 0.22% with every seam vertex held in place, because a large face's nearest point on the
model can land in the next island (a lid, a lip) without its colour changing. Held against the same reduction
across the seams (2.48% there, 1.08% at 30,000) the method still works; the number is a guide at the sizes above.

What it does not do: without a `hands` model the hands are whatever the model has (usually fists), on one
bone; generated hands are thick and cupped, so they read as mitts with finger grooves. A typing hand slopes down
from the wrist 20 degrees, as a typist's does, with the fingertips on the keys; a hand laid flat slopes just
enough for the heel of the hand and the fingers to rest together (a generated hand's heel is deep). A hand is
found by its skin colour up to the cuff. On a bare arm (a vest top, a sleeveless dress) the skin runs on to the
shoulder, so the hand is cut at the wrist instead: the narrowest slice of the arm between a hand's length and a
forearm's from the fingertips (the fit prints "a bare arm" and where it cut). With no cuff to hide the join, both
models are cut across with a plane there, not vertex by vertex (which leaves the ragged edge of whatever
triangles ended at the wrist, and shows as shards round it). The hand gets a ring of its own on the arm's plane,
the arm's end is drawn onto that ring and takes the hand's weights there, so the join stays shut when the wrist
bends, and the hand's stub is pulled inside the arm. The skin colour the hand is tinted to is read at the wrist
on both models, not at the fingertips, which are paler. The fit prints how far the two rings stood apart (up to a
centimetre between two generations of one character). Matched in colour, the join still showed as a line: the
arm and the hand are two surfaces there and each shades by its own normals, so the light breaks along the ring.
The vertices of both on the ring are given one normal between them. A forearm can be as narrow for several
centimetres above the wrist as at it, and which slice of that stretch measures narrowest changes with the mesh
(one body's cut moved 4 cm up the arm when its mesh was reduced another way, and its hands came out 18% bigger):
the wrist is the narrow slice nearest the hand. `tests/fixtures/blender-bare` is a worked example with an
invented bare-armed character whose painted face is kept. A likeness
of a real person belongs in your own project folder, not in a repository. `tests/fixtures/blender-fitted` is a worked
example with an invented character: both models, the `fit.json` read off gridded stills, and a README saying how
each was made (her generated hands had the fingers joined, so the hands came from a second model).

How the hands are held is measured, not set: the rig poses the fingers in each shape, reads how far the hand's
underside is below its wrist (on a desk or the keys, the whole hand, heel and all), and holds the wrist that far over the desk, the keys or a thigh. The wrist is
turned from the arm as it is posed on each frame, so a palm faces the leg when the arm hangs and faces down
on a desk whatever the forearm is doing. `check` then measures what a still can't show: a fingertip inside the
body, the two hands into each other, a hand rolled off palm down on a table top, a hand still open on what it
holds (`grip_open`).

Typing hands are put on the keys where they are in the room, measured on each frame, not where the pose says (the
body's lean and how it sits put a pose's wrist a couple of centimetres off). On each beat one finger of one hand
lifts and comes down on the next one; the wrists hardly move. `typing` in `checks.json` says how far the
fingertips are over the keys and how far the fingers move.

A fitted model's arms hang from the shoulder: the elbow bent about 12 degrees, the arm tipped out only as far as
the relaxed hand needs to clear the hip (about a centimetre, measured on the mesh). In a walk the arm swings like
a pendulum, nearly straight behind and bending a little more in front, keyed along its arc so the elbow does not
fold between keys. `walks` in `checks.json` gives each walk's `arms`: the most the elbow bends, how near level
the forearm comes, how far a hand stands off the body (the middle value through the walk: a thigh swings out
from under the hand on every stride, and that is the leg moving, not the arm held out). `snap_m` is the furthest
the chest or a hand moves in one frame when it hardly moves in the frames either side (over 2 cm fails): a key
that landed beside another, or a hand held on one spot and then put on the next.

## Refining a rig: one spec, two bodies

How the fitted rig was worked up, and how to carry on with it or with your own. It was worked up with Claude Fable
5.2 in Claude Code. A third character, from photos to a fitted model and three fixes to the rig, was done with
Claude Opus 5.5.

1. **Two characters, one spec.** Keep a second fitted character of a different build beside the first (the repo
   has Mara) and run every spec on both. A number tuned on one body passes on that body: nearly everything found
   in the session that made Mara pass came from her failing a film the first character passed.
2. **Look, then measure.** Render or `check`, tile every second or third frame of a shot, and look. When
   something is wrong, find the number behind it before changing anything: print it per frame, and compare it on
   both characters. Find out which mesh and which frame a fault belongs to before fixing it: a hand said to go
   "into the chest" was going into the thigh six frames earlier (print each fingertip's nearest body part per
   frame), and a ragged wrist blamed on the arm was the grafted hand's edge (render with one of the two
   materials painted green). A shard beside an eye was first taken for a hole in the mesh, then for a stray
   face, then for stretched texture; rendering the model flat as generated, welded and reduced, side by side,
   showed in one picture that only the reduced one had it.
3. **Turn what was seen into a check.** Each fault becomes a number in `checks.json` with a limit and a test, so
   it cannot come back unseen. Prove a new check on the code as it was (it should fail there). The checks are
   the memory of the work; a note that says "watch the hands" is not.
4. **Fix the cause where it is measured.** A constant that made one character pass is replaced by a measure of
   the body (a length, a thickness, a reach), and the fix is right when both characters pass without a number
   of their own.
5. **Prove nothing else moved.** The clay cast's check stills are compared with a baseline, the tests run, and
   the film is rendered at full size with the flicker check before anyone is shown it.
6. **Carry it across sessions in one status file.** Each session ends by updating one file (what was done, what
   is open and in what order, what was spent) and writing the next session's prompt from it. A fresh session
   reads the file and the checks, not the old conversation. The same bridge carries a film between
   revisions: see [A film over several sessions](film-over-sessions.md).

Things that cost time in Blender itself, worth knowing before building on this:
- An image made in memory (`bpy.data.images.new`, pixels set) is not kept by `pack()`: it comes back blank from
  the saved file. Save it as a PNG, load that as a file, then pack.
- `libraries.load` fills the list you give it in place: `dst.images = names` turns `names` into the loaded
  images. Give it a copy if the names are needed afterwards.
- A driver of type `SUM` with one transform variable needs no script, so it still runs in a file opened with
  scripts off (a proof script opening `scene.blend` in the background). Do the arithmetic in the nodes.
- A glossy patch on the bulge of an eye picks up the room as a grey haze over the pupil that stays put when
  the iris moves. Make the patch matt: a painted eye's shine is its painted glint.
- Two soft masks that meet (the eye's opening and the band over it) leave a seam where each is half: add them,
  do not take the larger, or the paint underneath shows through as a line.
- Read a painted feature's edge by the step in brightness along a line, not by a threshold against skin: the
  white of an eye is shaded pink at its corners and a hazel iris is no darker than a shadow.

A fourth character (Nell, bare arms, in the repo) was fitted in the same session that fixed these, and she
failed the walk-in the other three pass. The next session found three causes, and what finding them taught:
- **A hand on its way to the keys was aimed at the pose, not at the keys.** The midpoint of the move was half
  way to where the pose puts the wrist, before it is raised onto the keys; a desk raised over long thighs (8 to
  10 cm on Mara, Orla and Nell) has its keys well above that, and the fingers went into the laptop on the way.
- **A forearm hanging by the hips takes the hip's weight**, and the fit now clears it (above). Mara's
  desk contact halved with it; Conal's and Orla's did not move.
- **A fault on one side only is a joint.** Nell's typing forearm sagged through the desk and a sheet of skin
  hung from her right arm to her hip; the left was clean. Her right elbow, mirrored from the left, stood 3 cm
  outside the arm. Compare the two sides (edges from forearm straight to body: 29 on her right, none on any
  other arm of four bodies) before reaching for the rig.
- **When a fix moves the number both ways, stop tuning and look.** Seven variations of a weight threshold moved
  her stretch between 4.3x and 5.0x without fixing it; one close still of the elbow, before and after, showed
  the arm's inside going with the hip, and slices of the mesh then showed the arm was not joined to the body
  at all.
- **A fix that removes geometry is measured for what it removes, on every body.** A cut of the faces between
  arm and body helped Nell and took 114 cm² out of the inside of Conal's upper arm and 54 cm² out of Mara's
  chest, with every check still passing: no check sees a hole. It was dropped.

What could be better: the proof scripts (tiled stills, close cameras on a hand or a face, per-frame traces) live
in a project folder and are not yet tools in the toolkit; the fit still wants its joints read off a still by hand;
and two characters is the least that shows a tuned number, where three of different builds would show more.

## Refining a character: a review sheet against the photos

A fitted character that passes every check can still not read as the person, and the person often cannot say
why. Finding what is off is a job of its own, done before any fix. It was run on one character with Claude Fable
5.2; the method, in order:

1. **Make the review sheet.** `uv run tools/blender_render.py sheet kits/acme/cast/lead.json --out sheet/` builds
   the character in even light with no grading (a room's mood light would be compared with the photo instead of
   the paint) and writes `sheet.jpg`: the head and the body from six angles, seven faces (rest, smile, blink,
   glance, wink, grin, shocked), the poses that stretch a body most (arms up, hands on the head, hands behind
   it), then sitting down, sitting and typing at a desk. It prints the model's own proportions (`sheet.json`:
   eye line, eye spacing and head width as shares of the head's height, the glasses' size and where the eye
   sits in them, heads tall, shoulders, arm and leg as shares of the body's height) and whatever the checks
   say of those poses. The poses are the point: a walk-in never lifts an arm over the head, and four bodies
   that passed theirs all failed here (a hand 10 to 12 cm inside the head, skin stretched 5 to 7 times).
2. **Pair it with the photos.** `--photos photos.json` lays each reference photo beside the still from its
   angle, and the two over each other, with the crown and the chin of both on the same two lines. The file
   names the photo for a view and three things read off it in its own pixels:
   `{"head-front": {"file": "front.jpg", "crown": 645, "chin": 1310, "eyes": [[475, 965], [625, 965]]}}`
   (views: `head-front`, `head-threeq-left`, `head-threeq-right`, `head-profile-left`, `head-profile-right`;
   left is the sitter's own left, the side the camera sees). Read them off a crop of the photo with a pixel
   grid drawn over it. The stills are taken from three head heights away, about where a webcam sits.
3. **Compare by number, then by eye.** Proportions as shares of the head's height, from the same grid on photo
   and still: eye line, eye spacing, glasses' width and height, where the pupil sits in the lens, hair width.
   Colours as lightness against the skin beside them, which survives a change of light: hair, beard, the grey
   in it, the top. On the character this was worked out on, every proportion of the head was within a few
   percent, and the colours were not: hair 0.75 of the skin's lightness where the photo has 0.22. That is why
   nobody could say what was wrong. A caricature keeps its style's proportions (a head a quarter of the
   height, short arms): go after what makes the person read (hair, beard, glasses, eyes), not realism.
4. **Write each finding down** with the same five fields: Seen (what, with its tile), Wanted, Layer (model, fit,
   face, rig or spec), Measure (the number that proves it fixed) and Status. Rank by how much each changes
   how the character reads on screen, do the top ones, and say why for the rest. The layer says where the fix
   goes: paint and face marks in the fit file, a part the rig builds (glasses, lids, brows) in the rig, a
   shape only the generator can change in the model.
5. **Fix with the loop above**: measure on every body, add the check, fix from the body's measures, prove.

What the fit file takes for it:

- **`recolour`** shifts parts of the model's own paint to a colour read off a photo. A generated model's hair
  and beard come out a tone or two off, and a re-generation changes the whole body to fix a colour.
  `{"name": "hair and beard", "sample": [x0, x1, z0, z1], "to": "#3A281C", "tolerance": 0.2, "above": 1.3,
  "fill": 5}`: `sample` is a patch on the model's front where the part is (the model's metres, as for the
  clothes), and every texel between `above` and `below` within `tolerance` of the patch's colour takes `to`,
  as much lighter or darker as it was than the patch, so strands keep their shading. `keep` leaves a share of
  the old colour in. `fill` closes gaps up to that many texels across: stubble is painted as dots of hair
  colour on skin, and darkened as dots it reads as pepper. Rules paint in the order given and none repaints
  what an earlier one moved, so the small part goes first (the grey of a chin before the beard round it; the
  other way round the beard's fill swallowed the grey). Every rule's patch is read before any rule paints.
  Pick `to` from the photo, a little lighter than it measures: the film's light and grading darken it again.
- **`"lid": 0.3`** in `face` rests the upper lids over that share of the eye. The rig's eyes are wide open at
  rest, which on a face with hooded eyes reads as startled; the lids go right up for `shocked` and come back.
  `check` reports it as `lid_rest`.
- **Glasses are placed by the eyes.** Each lens opening is centred on its eye's height and a quarter taller
  than the eye, with the top rim the heaviest. Placed at a set height on the head, the eyes of the first
  fitted character sat 0.78 of the way up the openings, against the top rim, and read as peering under it.
  `face.glasses` in `checks.json` has `eye_in_opening` (fails outside 0.35 to 0.65) and `opening_over_eye`
  (fails under 1.15).

**Open: the poses over the head.** `hands_on_head` and `hands_behind_head` were written for the clay cast, a
mitten on a ball. A fitted hand is as long as its forearm, hair stands off the skull, and a short arm cannot get
a hand behind its own head at all: on four bodies a hand ends 10 to 12 cm inside the head, and on three the two
hands meet behind it. Moving the wrist out of the head until the hand was clear was tried and dropped: the hand
keeps the forearm's direction, so it came clear by hanging in the air beside the head. The pose needs the hand
turned to lie on the skull, and the shoulder's skin (a thick top is dragged up into wings by a raised arm, 5 to
7 times its length at the cuff and the armpit) needs its own work. Until then, film these poses from the front
and close, or use `celebrate` and `gesture`.

**A wider screen test.** `tests/fixtures/blender-fitted/screen-lecture.json` is a presenter at the board (points,
every gesture, a dust). The author's body and Mara pass it; Orla and Nell put their hands into each other as they
dust them (with or without the way up round the belly, which took the author's hand out of his belly: it went
7 cm in), and Orla's arm misses its mark by 2 cm there. `dust_hands` is open on those two. `screen-stand.json` and `screen-call.json` act what the
walk-in does not: arms over the head, a shrug, a point, a phone and a wagged finger on their feet, then a call
over a pint (the glass taken up, drunk from, put down). Run on four bodies, none passes yet. Besides the hands
at the head: a sip stretches the sleeve 4.7 to 7.5 times on every body that has one, two bodies sit 3 cm into the
pub's table as the scene starts, one puts the glass 1.4 cm into the table top, and one is 2 cm short of the
glass where it stands (the spec error says so). The checks that catch these were already there; what was
missing was a film that asked.
