# Model rules · Image prompt rules (sheets and storyboard panels) · 1.0.0

For GPT Image or any image model: character, prop and location sheets, and storyboard panels.

Cite a rule in a prompt source file as `⟦rule image@1.0.0#<ID>⟧` (spec rev6 §6). "Shown" rules produce prompt text; the others shape it without appearing.

| ID | Rule | Shown |
| --- | --- | --- |
| I1 | Open with subject, use and composition, then the aspect ratio. | yes |
| I2 | Use labelled sections: Subject, Composition, Light, Look, Must keep, Avoid. | yes |
| I3 | Start with the look's image prefix and end with its suffix; put its negative under Avoid. | yes |
| I4 | Ask for "photorealistic" explicitly when the look is photoreal. | yes |
| I5 | Number each reference image and give it exactly one role ("Image 1: the mouse's identity, ear notch on its left ear"). | yes |
| I6 | No text, captions, labels or watermarks in the image. | yes |
| I7 | Panels state the shot board's scale, angle, lens feel and light direction for that exact frame, and cite the selected sheets by ID. | yes |
| I8 | Keep relative sizes from the look's scale rules in words ("the mouse is smaller than the lion's paw"). | yes |
