# Sets: a kitchen, a living room, a pub and a video call

Part of [Blender in the toolkit](../blender.md), which has the setup, the timings and the list of pages.

## A kitchen

Set kind `kitchen` is a home kitchen at night round the desk room's table, chair and laptop: units with a sink
under a window, a fridge, a pendant lamp over the table. It adds a mug of tea to carry in and put down, a lid
that starts shut and is opened and shut by hand (`open_lid`, `close_lid` with `"by"`), and Claude: a beige CRT
on the worktop with a face on its screen, a tinfoil hat and two arms at a keyboard (`claude_type` gives a
`key_click` event per key, `claude_turn` turns him). The fields and a worked entrance are in the skill.

What building it taught, each now in the code or a check:

- **A lid is further off than a seated arm.** The far edge of an open laptop was 0.85 m from the shoulder of a
  character whose arm and hand reach 0.62 m. The first spec made up the difference with a 28 degree lean, and
  the check reported "3 cm into the table". That number was the measure's ceiling for a thin solid: both
  forearms and hands were through the table top, because hands hang from the chest and a lean takes them with
  it. Now the chest turns the reaching shoulder to the lid and leans only as far as the table's edge allows,
  solved from the reach on each frame; the fingertips take the lid's edge; and a hand lying on the table is
  held where it lies while the chest moves.
- **A set that replaces a piece of furniture keeps its edges.** The kitchen table was 10 cm deeper than the desk
  on the same centre, so its near edge was 5 cm nearer the chair than the fit's belly room allows for, and the
  chest was in the table at any lean. The table is deeper away from the chair now.
- **When a check says the same depth for many frames, find what is in the solid.** List the body's vertices
  inside its box by bone before changing anything: "the chest" was two forearms, then a hand still finishing the
  move before, then one little finger under a mug.
- **A beat that starts inside another's move** takes the hand from wherever it is on that frame, and the result
  is a one-frame jump or a hand left in the air. A hand's move runs about half a second past its beat.

What the first viewing taught ("I seem to be carrying a candle", and "some of the alignment is out"):

- **A prop is told by its outline, its colour and its size against the hand.** The first mug was a cream cylinder
  8 cm across, held from above with its handle inside the fist: a candle. Now it is 12 cm tall in the room's
  accent colour, with tea in it and a handle a hand fits, and it is held by that handle, out past the knuckles
  where a camera sees it.
- **What a hand carries needs its own checks.** The body's checks passed while the mug went through the table's
  edge: a carrying hand went to the thigh with the other one when he sat, and took the table's edge with it when
  he pulled the chair in. A carrying hand now keeps carrying through posture verbs and lifts clear of the table,
  and the check reports `carried_tilt_deg` (a full mug stays level) and `carried_through_m`.
- **A hand held one way in the room runs into the wrist's limit as the forearm swings**, and the mug tips with it.
  A hand that carries follows its own forearm and only stays level. An upright forearm has no level direction, so
  the elbow rises out to the side for a sip, as a drinker's does.
- **The straight line from the mouth to the table passes the shoulder.** The arm folded shut on the way and the
  hand swung right round. A hand with something in it comes down to where it carries first, and no point of its
  way is nearer the shoulder than a bent arm holds a mug.
- **Rotation keys are written in the order the verbs run, not the order of their frames.** Two neighbours can
  hold opposite signs of the same rotation, and the curve between them passes through zero: the hand spun 139
  degrees in six frames. Each carrying verb now ends by putting the hand's keys in order. On a frame between two
  keys the four numbers are not a unit rotation either; read without normalising, they keyed the hand a long way
  off for one frame. That was an old fault in every fitted hand, found by the new check.
- **A fitted face's brows are shaped, not slabs.** On a sculpted face a box read as a shelf over each eye, in the
  hair's colour, half hidden by the glasses. They taper, arch, follow the head, are a shade darker than the hair
  and clear the frames at rest. The clay cast keeps its slabs, which suit it.
- **Choose the camera for what the hands are doing.** Seated at an open laptop, a front `medium` shows a face
  over a lid: the lid hides the mug and both hands. A `closeup` turned to one side (`"az": -30`) shows the mug
  reach the lips, and a `side` shows the hand on the lid. `over_shoulder` is placed for the desk sets and lands
  under the kitchen table; `check` fails it, so read the contact sheet before believing a shot type.
- **A check that fails on one beat can be met by the spec while the rig catches up.** A full `sip` stretches a
  fitted sleeve past the limit (4.7x on Mara, limit 4); `"part": 0.45` raises the mug less far and passes. Say
  so where the spec lives (`examples/blender-kitchen` does), and never render past a failing check in something
  other people will copy.
- **Changing one beat moves the numbers of the next.** The same sip passed at one height in one shot and failed
  in another, because a `look` before it turned the chest. Run `check` after every edit, not after a batch.

## A living room, a pub and a video call

Two more sets, made for a short in which a wife on a sofa calls her husband in a pub. One character to a set
still holds: each end of the call is its own spec, and the two are cut together afterwards.

- `living_room`: a sofa where the chair stands, no desk, hands in the lap, a bright afternoon.
- `pub`: the kitchen's table and chair places dressed as a snug, with a pint of stout to hold in place of the mug.
- `phone`, `wag`, `lap`, `let_go` and `pick_up` with `"lift": false` are the verbs they needed; a `fixed` camera
  takes `"cam": "phone"` to look back at the face from the phone. Fields are in the skill.

What building them taught, each now in the code, a check or a rule:

- **A cartoon arm is short and a cartoon hand is big.** A phone asked for 36 cm from the eyes was out of reach
  of an arm 38 cm long from shoulder to wrist; the first build raised an error, the second put the phone beside
  the ear. `phone` now holds it as far out as the arm goes along the line asked for and reports the distance. A
  phone and a pint at their real sizes looked like a matchbox and an egg cup in a hand made for a cartoon, so
  both are sized to the breadth of the hand that holds them, never under their real size.
- **A camera at the phone is very close to a big head.** At 20 cm a 20 mm lens showed one eye and a nose. Hold
  the phone out as far as the arm goes (`"dist": 0.6` is clamped to the reach), use a 17 mm lens, and set
  `"clip"` so the fingers round the phone are not drawn across the frame.
- **Give a spec a shot that is never used.** A beat at 0 that puts a hand on a glass leans the chest and looks
  at the glass, then puts the head back where it was: the `look_at` before it was undone, and the first frame
  of the film had the hand still on its way. A one second shot at the head of each spec (`P0`) takes all of
  that; the film is cut from the shots after it.
- **A set with no desk needs somewhere for the hands.** Every character starts with its hands where a keyboard
  would be. A set says where its sitters' hands rest (`rest_pose = "lap"`) and the compiler lays them there on
  the first frame. Keyed on two frames, that start overwrote the phone hand on frame 2, so it is keyed on one.
- **A hand round a glass is on its side on purpose.** The check for a hand rolled off a table top (96 degrees)
  fired on the hand holding the pint. A hand's stretches on a glass are recorded (`side_spans`) and left out,
  as a hand on a mug's handle already was.
- **Look at a generated hand before writing a beat for one finger.** The open-hands model had its fingers
  joined by skin from knuckle to tip. Flat, and round a phone, they read as fingers. With the index raised and
  the rest curled, the skin between them stretched into a lobe the size of the palm. Look at the hands the fit
  made (a still of each, flat and in a `point`) before a finger wag or a count is written into a storyboard;
  if they are joined, make the open-hands picture again with gaps between the fingers, or act the beat with
  the whole hand (`wag` with `"shape": "open"`).
- **Hands asked for with gaps between the fingers come back fanned.** The second open-hands picture (an A-pose,
  hips up, "clear gaps of background between every finger") gave five separate fingers on each hand and a
  clean raised index, with one generation. At rest the same hands lay like a starfish: the little finger 20
  degrees off the hand's line. The rig now measures that and swings the fingers of a fanned hand back in, in
  every shape, to 9 degrees (`FAN`); hands made with their fingers nearly side by side (14 degrees on the
  other two bodies) are left alone, so their films render as before. A hand's breadth measured across fanned
  fingers is wide, and a phone sized by it came out the size of a tablet: give such a hand's phone a `scale`.
- **A `fixed` camera's lens is across the frame's width.** The shot types fit the lens to the longer side, so
  in 9:16 a `medium` at 45 mm and a `fixed` at 45 mm are different pictures: the fixed one is 1.78 times as
  wide. To copy a `medium`'s framing into a `fixed` shot in a vertical film, multiply the lens by 16/9.
- **A new pair of hands is a side job.** The body, its joints and its face do not change, so a second agent
  made the picture, the model and the fit into a new file (`fit-hands2.json`, a new `.blend`, a new cast file)
  while the film's sets were being built, and the film changed one line to use it. Never fit over the file a
  proven character is in.
- **A lamp inside its own shade makes the ceiling shimmer.** The pub's wide shots failed the flicker check on
  the ceiling, the beams, the shelves and the mantel at once. Four guesses were wrong, each a render: more
  samples (96 changed nothing), the camera's drift, the depth of field, and screen-space ray tracing (off, the
  picture looked the same and one test passed by chance). A metal disc for a mirror did flicker on its own (48
  levels, nothing to reflect), and making it glow set the shelves beside it going. What found the cause was
  the difference between two neighbouring frames, multiplied by eight: it was all on the ceiling over the
  pendants and round the fire. A point light 6 cm under a shade, with a soft shadow, has that shadow drawn from
  a different handful of rays on every frame. Lights that sit inside a shade or a hearth now cast no shadow
  (`use_shadow = False`); the key and the window still do. When many still objects fail the flicker check on
  the same frames: measure one region's mean brightness frame by frame at full size (a half-size draft hides
  it), then look at an amplified difference of two frames before changing anything. `"look": {"raytracing":
  false}` is there for a room that still shimmers.
- **When a hand looks wrong, print the angles before reading more pictures.** Four rounds of stills were spent
  on a wrist that looked bent double. The wrist was 42 degrees from the forearm, as asked: the picture was an
  upright hand with a lobe of stretched skin over it.
- **Frame the prop clear of the captions.** A pint that matters to the joke stood in the lower third of a 9:16
  frame, where burned captions go. Decide the caption band first (above the Shorts interface, below the faces)
  and aim the camera so the prop and the hands sit above it.
