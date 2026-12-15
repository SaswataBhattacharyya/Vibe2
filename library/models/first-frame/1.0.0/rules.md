# Model rules · First-frame edit rules · 1.0.0

Image edit that turns a Blender frame or a storyboard panel into the clip's real first frame.

Cite a rule in a prompt source file as `⟦rule first-frame@1.0.0#<ID>⟧` (spec rev6 §6). "Shown" rules produce prompt text; the others shape it without appearing.

| ID | Rule | Shown |
| --- | --- | --- |
| F1 | Say what to change and list what must stay: exact composition, camera height and angle, horizon, and the position, size and facing of every subject. | yes |
| F2 | Name each proxy or sketch shape as what it becomes, with the sheet image that shows it. | yes |
| F3 | Light from the shot board's lighting plan; keep the light side of the source frame. | yes |
| F4 | Use the approved lighting still as the continuity anchor for clips in the same scene. | yes |
| F5 | Never let the model reframe or "improve" the composition; a moved subject is a retake. | no |
| F6 | A previous take's last frame is a source only for a true continuation of that take. | no |
