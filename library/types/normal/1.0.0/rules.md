# Type · Normal (narrative film) · 1.0.0

**A narrative film told in scenes. The audience follows characters through a story; every shot exists to move that story or to let the audience feel it.**

A narrative film told in scenes. The type sets the deliverable and its hard limits; it does not decide how the camera behaves (style) or what the audience feels (genre).

`preset.json` is what agents apply; this file explains it. When they disagree, the JSON wins and this file is corrected.

## Format

- **aspect ratio**: 16:9
- **fps**: 24
- **target seconds**: 15–900
- **narration**: None unless the brief asks for it.
- **dialogue density**: As the screenplay needs; every line must move the scene.

## Story

- **brief beats are mandatory**: True
- **max beats per shot**: 1
- **min shots per beat**: 1
- **beat exception**: One shot may carry two adjacent beats only when they are a single continuous physical action and a cut would break cause and effect (for example the last rope strand snapping as the lion surges free, which spans B15 and B16). The shot board must name both beats and give this reason.

## Scene intention

- **required**: 
  - point_of_view
  - audience_knows_before
  - change
  - revealed_by

## Shot length frames

- **min**: 12
- **max without reason**: 192
- **absolute max**: 345

## Anti patterns

- A brief beat that appears nowhere on the shot board.

## Review questions

- Is every beat in the brief on screen, in order, with its own shot or a stated exception?
- Can you follow the story with the sound off? With the picture off?

## Worked examples

**Lion & Mouse beats B04 and B05: the startled wake and pin, then the plea.**

- Decision: B04 is one beat played in one shot: the eye opens and the paw comes down without a cut, so cause and effect share a frame. No beat exception is needed, because the wake and the pin are both inside B04. Cut to the mouse under the paw for B05, the plea; cut to the lion for his reaction.
- Why: A shot that carries one beat needs no exception, however much happens in it. The plea is about the mouse's face; the reaction is about the lion's.
- Exception: None.

**Lion & Mouse beats B15 and B16: strands snap, then the rope parts and the lion pulls free.**

- Decision: Play the first strands in separate short shots (B15). The last strand snapping and the lion surging out of the slackening net can share one shot, recorded as a beat exception covering B15 and B16.
- Why: The final snap causes the escape; a cut between them would separate the cause from its effect. This is what the beat exception is for: two adjacent beats joined by one continuous physical action.
- Exception: If the board already ends B15 on its own shot, B16 starts clean and no exception is needed.

## Evidence

| Claim | Label | Source |
| --- | --- | --- |
| absolute_max 345 frames is the longest padded clip H3 accepts as a reference (15 s limit, 17n+5 rounding). | **[Verified]** | Vibe1 minimax_h3_media.py and graph compiler, plan rev 6 Rules for H3 clips |
