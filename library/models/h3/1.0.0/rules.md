# Model rules · H3 Ref2VA / FL2VA prompt rules · 1.0.0

MiniMax H3 prompt grammar for Vibe2 clips. Baseline from plan rev 6 and the official prompt guide; the h3-shot-prompt skill refined in another thread replaces it as a new version once the owner approves it.

Cite a rule in a prompt source file as `⟦rule h3@1.0.0#<ID>⟧` (spec rev6 §6). "Shown" rules produce prompt text; the others shape it without appearing.

| ID | Rule | Shown |
| --- | --- | --- |
| A1 | Write the six Ref2VA sections in MiniMax order: subject_definitions, summary, retention_analysis, detailed_description, overall_soundscape, non_diegetic_music. | yes |
| A2 | The summary starts with the task types: [keyframe completion + reference generation] when a first frame is attached; add audio reference only when an owner-supplied voice timbre reference is attached. | yes |
| A3 | Name references as <Picture N>, <Video N>, <Audio N>, numbered separately per type. Every label in the prompt has an attached file and every attached file is named. No unused labels. | yes |
| A4 | <Picture 1> is the approved first frame and is described as "the first frame of [Shot 1]", retention fully_preserved. Further pictures only for a character or location not visible in the first frame, or after a retake shows identity drift. | yes |
| A5 | Put the look sentence (the look's h3_visual_words) before [Shot 1]. | yes |
| B1 | Blender route: <Video 1> is the silent guide clip, retention partially_preserved for camera path, framing, timing and blocking only. | yes |
| B2 | Describe the guide's proxies by what they become (the ochre shape is the lion), never as boxes or cylinders. | yes |
| B3 | Never ask H3 to "keep the geometry" or "keep the shapes" of the guide: that copies the gray boxes into the picture. | no |
| C1 | Per shot in detailed_description: [mm:ss–mm:ss] in clip seconds, framing, action and CAMERA from the shot board, then SOUND for that beat. | yes |
| C2 | Each dialogue line as <d>[English] ...</d> with its speaker ID such as (S1), delivery in plain words, placed in the shot where it is spoken. | yes |
| C3 | non_diegetic_music is N/A: music is added in audio post. | yes |
| C4 | overall_soundscape lists the diegetic sound H3 must make: ambience, effects on their beat, dialogue. No music. | yes |
| D1 | Request length is max(120, editorial) rounded up to 17n+5 frames, at most 345; the padding is outgoing action at the tail. | no |
| D2 | Concrete instructions only: framing, light direction, timing, action, sound events. Never abstract genre words such as "suspenseful". | no |
