# Look · Normal (photoreal) · 1.0.0

**Photographic natural-history realism: real animals, real light, real lenses. The film should look as if it was shot, not drawn.**

Photographic natural-history realism. Was `looks/realistic` 0.2.0.

`preset.json` is what agents apply; this file explains it. When they disagree, the JSON wins and this file is corrected.

## Palette

- **rule**: Natural, motivated color. Warm key light, cooler shadows. No color the location could not produce.
- **saturation**: moderate

## Lighting

- **rule**: Every light has a source in the scene: sun, sky, canopy gaps. Dappled light through leaves is the forest signature.
- **contrast**: medium-high outdoors, soft in shade

## Texture

- **rule**: Fine fur, wet eyes, leaf litter with depth. Shallow depth of field at small scales.
- **lens character**: Natural bokeh, slight vignetting, no lens flares unless the sun is in frame.

## Character design

- **rule**: Real species, real anatomy, real proportions. Expression comes from posture, eyes, ears and breathing, never a human face.
- **identity marks**: Give each character one or two visible marks that the image and video tools must hold (a scar, an ear notch, a fur pattern).

## Scale rules

Keep real relative sizes. A wood mouse is about 9 cm; an adult lion's paw is wider than the mouse is long.

## Image prompt

- **prefix**: Photorealistic film still, natural history cinematography,
- **suffix**: natural light, shallow depth of field, high detail, 16:9.
- **negative**: cartoon, illustration, anime, 3D render look, anthropomorphic, clothing, human expressions, text, watermark

## H3 visual words

photorealistic, natural history film, real animal motion

## Anti patterns

- Human facial expressions on animals.
- Light with no source in the scene.
- Animals at the wrong size relative to each other.
- A strike, wake or turn faster than the action timing floor.

## Review questions

- Could this frame be a still from a wildlife film?
- Is every light motivated?
- Do the animals keep their real relative sizes?

## Action timing floor frames

- **rule**: Minimum on-screen duration for real animal motion at 24 fps.
- **eye opening**: 4
- **startled head lift**: 8
- **paw strike lift to contact**: 10
- **small animal freeze reaction**: 6
