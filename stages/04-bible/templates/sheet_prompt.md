# {SHEET_ID} · {Character | Prop | Location} sheet

**Slot:** `candidates/` (empty). Selected file recorded in `selected.json` once the owner chooses.
**Used by:** {shots} · {panels} · {clips}
**Proxy color in Blender:** {color} *(characters only)*

## Prompt

{look prefix} {what the sheet shows: turnaround views / location views / prop views}. {Full description: species or object, size, shape, color, texture, identity marks.} {Background: plain neutral gray for characters and props.} {Light.} {look suffix}

**Negative:** {look negative}, {sheet-specific negatives}

## Notes for the image tool

- Aspect 16:9, at least 2048 px wide.
- Identity marks that must hold: {marks}.
- Scale: {real size, and relative to the other characters}.
- Fixed landmarks *(locations only)*: {objects and their positions}.
