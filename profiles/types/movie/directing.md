# Type · Movie (0.2.0)

A narrative film told in scenes. The audience follows characters through a story. Every shot exists to move the story forward or to let the audience feel it; a shot that does neither is cut.

`profile.json` holds the numbers. This file explains them.

## The two faults this profile is built against

Vibe1's Lion & Mouse dropped or squeezed beats the owner cared about (**story**) and packed whole beats into single 15-second takes (**coverage**). Two rules answer them:

1. **Every beat in the brief is mandatory.** The shot board lists each beat and the shot or shots that carry it. A beat with no shot is an error, not a choice.
2. **One beat per shot, at least one shot per beat.** A beat usually needs more than one shot: a setup, the action, a reaction. A shot may carry two adjacent beats only when they are one continuous physical action and a cut would break cause and effect. The shot board says so in words.

Shots and H3 clips are different things. Group short shots into clips later (Step 9). Never merge beats to make a clip longer.

## Scene intention comes first

Before any shot, each scene has one paragraph: whose point of view we follow, what the audience knows going in, what changes, and which sight or sound reveals it. Every cut is then judged against it.

## Shot length

| | Frames at 24 fps | Seconds |
| --- | --- | --- |
| Shortest | 12 | 0.5 |
| Typical | 36–120 | 1.5–5 |
| Needs a stated reason | over 192 | over 8 |
| Never | over 345 | over 14.4 |

A reaction is held 18–48 frames. The last shot of a scene is held 36–96 frames so the change can land.

## When to cut

- When the next shot shows something the audience needs and this one cannot.
- On action: the movement starts in one shot and finishes in the next.
- To a reaction, when how someone feels about an event matters more than the event.
- After a sound: an off-screen sound may arrive 6–24 frames before the cut that shows its source.
- Not in the middle of a single readable action, unless the cut is itself the point.

For each cut the shot board answers: *what does the audience gain at this instant, and what would staying lose?*

## Coverage

- Show where things are before the first action in a scene.
- Two to six setups per scene. A setup is one camera position and axis; a lens change or a push from the same place is the same setup. Label each shot's setup with a letter (A, B, C…) and reuse the letter when you return. A new setup must show something new.
- A line spoken to another character gets at least one cut to the listener's reaction inside the same beat, unless an override says to hold.
- Keep screen direction. The mouse that runs left to right keeps running left to right until something turns it.

## Camera

The camera lives at the eye height of the point-of-view character. In Lion & Mouse that is usually the mouse, so most shots sit a few centimetres above the ground, and the lion is huge.

Moves are written as **growth in frame**, never only as metres or seconds:

| Word | Subject grows | Over |
| --- | --- | --- |
| slow push | 8–20 % | 48 frames |
| push | 20–40 % | 48 frames |
| fast push | 40–80 % | 24 frames |
| slow pull | shrinks 8–20 % | 48 frames |
| pull | shrinks 20–40 % | 48 frames |
| track | holds its size while moving | — |

Use only these names. A pull has negative growth.

The Blender brief turns growth into travel using the lens and the scene scale.

## Sound

- Sound may lead picture by 6–24 frames.
- Music enters on a change of intention, not on a cut. It ducks 8–12 dB under dialogue.
- Silence is a choice for a held breath, never a gap left by missing sound.
- **Cue legend.** Every cue ID on the shot board has an entry: hard cues give shot and frame; soft cues say where they start, change and stop. List a cue on a shot only while it is audible there.

## Speed effects

Slow motion only for a moment the audience must not miss and could not read at normal speed. Never on dialogue.

## Physical action takes real time

Never squeeze a wake, a strike or a turn to make it land on a chosen frame. Start it earlier so the contact lands there. The look sets the minimum frames (`action_timing_floor_frames`).

## Never

- A whole beat inside one long camera move.
- A brief beat that appears nowhere on the shot board.
- A new angle that shows nothing new.
- Cutting away from an action before it resolves, without a reason.
- A camera move with no growth in frame.
- Music telling the audience what to feel when the picture already does.

## Worked examples

**Beat B03, the tail-as-root gag.** Three shots: the mouse climbs the real root at mouse height; the jump and landing, low, with the tail filling the frame; a wider shot that reveals whose tail it is. The gag is a reveal, so setup, action and reveal need separate shots. The style decides whether the audience sees the lion before the jump (suspense) or only after it (comedy).

**Beats B04 and B05, the wake and the plea.** B04 plays in one shot: the eye opens and the paw comes down without a cut. That needs no beat exception, because the wake and the pin are both inside B04. Cut to the mouse under the paw for the plea (B05). Cut to the lion for his reaction.

**Beats B15 and B16, an actual beat exception.** The first strands snap in their own short shots. The last strand snapping and the lion surging out of the net may share one shot, recorded as an exception covering B15 and B16, because the snap causes the escape.

## Review

- Is every beat on screen, in order, with its own shot or a stated exception?
- For each cut: what is gained, and what would staying lose?
- Is the camera at the point-of-view character's height, and is every break deliberate?
- Can you follow the story with the sound off? With the picture off?
