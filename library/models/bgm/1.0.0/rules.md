# Model rules · Background music brief rules · 1.0.0

Music brief for audio post on the locked cut. The tool is not chosen yet; this file holds the brief grammar only.

Cite a rule in a prompt source file as `⟦rule bgm@1.0.0#<ID>⟧` (spec rev6 §6). "Shown" rules produce prompt text; the others shape it without appearing.

| ID | Rule | Shown |
| --- | --- | --- |
| M1 | One cue per piece: master start and end frames, hit points with frame numbers, function (from the lead genre), mood in plain words, tempo and instrumentation. | yes |
| M2 | Respect the genre's silences and drop-outs: name the frames where the music must be absent. | yes |
| M3 | Duck under dialogue by the genre's music_ducking_db_under_dialogue. | no |
| M4 | No music under a comedy reaction hold or across a suspense payoff unless the owner asks. | no |
