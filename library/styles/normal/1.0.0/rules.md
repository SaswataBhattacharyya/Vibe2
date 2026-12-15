# Style · Normal (classical continuity) · 1.0.0

**Classical continuity: establish, then mediums, close-ups for key reactions; motivated moves only; cut on action and on looks; sound continuous across cuts.**

How a classical director tells any story: the camera stands where the point-of-view character's eye is, stays as long as a shot keeps giving new information, and cuts on action or on a look. Genre moves the numbers inside `limits`; it never replaces this grammar.

`preset.json` is what agents apply; this file explains it. When they disagree, the JSON wins and this file is corrected.

## Shot length frames

- **typical**: 72–144

## Limits

- **shot length frames.typical**: 24–192
- **holds.reaction frames**: 12–96
- **holds.anticipation frames**: 12–120
- **holds.pre payoff pause frames**: 0–24
- **holds.eye line to reaction frames**: 6–48

## Holds

- **reaction frames**: 18–48
- **anticipation frames**: 12–36
- **pre payoff pause frames**: 6–12
- **eye line to reaction frames**: 8–16
- **end of scene frames**: 36–96

## Coverage

- **establish geography before first action**: True
- **setups per scene**: 2–6
- **new setup requires new information**: True
- **keep screen direction**: True
- **setup rule**: A setup is one camera position and axis. A lens change or a push from the same position stays the same setup. Label every shot's setup with a letter (A, B, C…) per scene; returning to a setup reuses its letter. Count the letters against setups_per_scene.
- **dialogue reaction rule**: A dialogue line addressed to another character gets at least one cut to the listener's reaction, inside the same beat, unless an override in direction.json says to hold.

## Shot scale mix

- **rule**: Establish with a wide, play the scene in mediums, save close-ups for the reactions the scene turns on. Return wide when geography changes.
- **wide pct**: 10–25
- **medium pct**: 40–60
- **close pct**: 20–40

## Lens

- **default mm full frame**: 35–50
- **close mm**: 50–85
- **wide mm**: 24–35
- **rule**: Lens follows framing: wider lenses for geography and the small character's world, longer for isolated reactions.

## Camera

- **movement scale**: 
  - **locked**: 
    - **growth pct**: 0
  - **slow push**: 
    - **growth pct**: 8–20
    - **over frames**: 48
  - **push**: 
    - **growth pct**: 20–40
    - **over frames**: 48
  - **fast push**: 
    - **growth pct**: 40–80
    - **over frames**: 24
  - **slow pull**: 
    - **growth pct**: -20–-8
    - **over frames**: 48
  - **pull**: 
    - **growth pct**: -40–-20
    - **over frames**: 48
  - **track**: 
    - **growth pct**: 0
    - **over frames**: 48
- **movement rule**: Describe every move as how much the subject grows or shrinks in frame over the beat. Blender derives the travel from the lens and scene scale. Use only the move names in movement_scale. 'track' follows a moving subject and holds its size (growth 0). A shrinking move (pull) has negative growth.
- **eye height**: The camera lives at the eye height of the point-of-view character unless a shot is deliberately breaking from that point of view.
- **handheld**: Not used unless the style allows it.
- **movement vocabulary**: 
  - locked
  - slow push
  - push
  - fast push
  - slow pull
  - pull
  - track
- **preferred moves**: 
  - locked
  - slow push
  - track
- **angle**: Eye level of the point-of-view character. A high or low angle must be motivated by point of view or by geography, never by a claim about power.

## Cut motivation rules

- Cut when the next shot shows something the audience needs and the current shot cannot show it.
- Cut on action: start the movement in the outgoing shot and finish it in the incoming one.
- Cut to a reaction when how someone feels about an event matters more than the event.
- Let sound lead picture: an off-screen sound may arrive 6 to 24 frames before the cut that reveals its source.
- Do not cut while a single readable action is in progress unless the cut itself is the point (a reveal or a shock).
- Give a physical action its real duration on screen: never compress a wake, a strike or a turn below the look's action timing floor to make it land on a chosen frame. Start it earlier instead.

## Sound

- **sound leads picture frames**: 6–24
- **cue legend**: Every cue ID used on the shot board has a legend entry: hard cues name their shot and shot-local frame; soft cues say where they start, change and stop by shot and frame. A shot lists a cue only while it is audible in that shot.
- **continuity**: Ambience runs continuously across cuts inside a scene; a change of ambience marks a change of place or time.

## Speed effects

- **allowed**: 
  - slow motion
- **rule**: Slow motion only on a moment the audience must not miss and could not read at normal speed. Never on dialogue.

## Anti patterns

- A whole beat (setup, action and reaction) inside one long camera move.
- A new angle that shows nothing new.
- Cutting away from an action before it resolves, with no reason given.
- A camera move described only in metres or seconds, with no growth in frame.
- More setups than setups_per_scene, or a new setup letter for an angle already used.
- A camera move not in the movement vocabulary.
- A cue ID on the board with no legend entry, or listed on a shot where it is not audible.

## Review questions

- For each cut: what does the audience gain at that instant, and what would staying lose?
- Does the camera stay at the point-of-view character's height, and is every break from it deliberate?
- Count the setup letters per scene: within the budget? Is every cue in the legend?

## Worked examples

**Lion & Mouse beat B03: the mouse jumps onto a 'root' that is the lion's tail.**

- Decision: Three shots: the mouse climbs the real root (mouse height); the jump and landing on the tail (low, tail filling frame); a wider shot that reveals whose tail it is.
- Why: The gag is a reveal. It needs the setup, the action and the reveal in separate shots, or the joke lands before the audience understands it.
- Exception: The style decides whether the audience sees the lion before the jump (suspense) or only after (comedy).

## Evidence

| Claim | Label | Source |
| --- | --- | --- |
| Shot-scale patterns are part of a director's fingerprint. | **[Verified]** | Benini et al., arXiv 1807.09560 |
| Typical shot 3–6 s and the scale mix are starting ranges from common practice, not a measured source. | **[Likely]** | Plan rev 6, Direction settings |
| Low angle reads as power only sometimes. | **[Uncertain]** | Baranowski & Hecht 2018 |
