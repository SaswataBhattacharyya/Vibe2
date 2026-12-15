# Look · Anime · 1.0.0

**Hand-drawn Japanese animation look: clean line art, cel shading, painted backgrounds. Expressive, but still grounded in the story's world.**

Hand-drawn Japanese animation look. Was `looks/anime` 0.2.0.

`preset.json` is what agents apply; this file explains it. When they disagree, the JSON wins and this file is corrected.

## Palette

- **rule**: Limited palette per scene, with a clear key color. Saturated but harmonious. Shadows as flat cel tones with one highlight.
- **saturation**: high

## Lighting

- **rule**: Painted light: strong rim light, soft gradient skies, light shafts through the canopy drawn as shapes.
- **contrast**: graphic, with clear light and shadow shapes

## Texture

- **rule**: Clean line art on characters; detailed watercolor-like painted backgrounds. No photographic grain.
- **lens character**: Drawn depth of field: soft painted backgrounds, crisp characters.

## Character design

- **rule**: Animals keep their species silhouette and proportions but gain larger, more readable eyes and clear expression shapes. No clothing, no human body.
- **identity marks**: One or two simple, drawable marks per character (an ear notch, a mane shape, a fur patch) that must stay identical in every frame.

## Scale rules

Keep the size contrast the story depends on: the mouse must stay tiny beside the lion, even when stylised.

## Image prompt

- **prefix**: Anime film still, hand-drawn cel animation, painted background,
- **suffix**: clean line art, cel shading, soft painted light, 16:9.
- **negative**: photorealistic, photograph, 3D render, chibi, clothing, human body, text, watermark

## H3 visual words

2D hand-drawn anime animation, cel shading, painted background

## Anti patterns

- Chibi or super-deformed proportions that break the size contrast.
- Mixing photographic textures with cel-shaded characters.
- Identity marks that change shape between frames.

## Review questions

- Does every frame read as one drawn film, characters and background alike?
- Is the mouse still tiny beside the lion?
- Do the identity marks match the sheets?

## Action timing floor frames

- **rule**: Minimum on-screen duration for drawn motion at 24 fps, on twos. Anticipation and smears may shorten the strike itself, never the anticipation.
- **anticipation**: 6
- **paw strike lift to contact**: 6
