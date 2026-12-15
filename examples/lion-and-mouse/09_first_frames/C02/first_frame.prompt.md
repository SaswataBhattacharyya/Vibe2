<!-- EXAMPLE DATA: hand-written reference for Vibe2 build step 1. Not an approved production. -->

# C02 first frame · image-edit prompt

**Slot:** `first_frame.png` (empty)
**Inputs to the image-edit model, in this order:**

1. `08_blender/clips/C02_first_frame_blender.png`: the Blender render of S03, local frame 0, color-coded version. It sets the composition, camera and every position.
2. The selected `CHR_lion` sheet.
3. The selected `CHR_mouse` sheet.
4. The selected `SET_forest_clearing` sheet.

**Continuity anchor:** none. C02 is the first clip prepared in this batch for its lighting; if an approved scene lighting still exists when this is run, add it as input 5.

## Prompt

Turn image 1 into a photorealistic film still. Keep its composition exactly: the camera height, lens, framing and the position and size of every object. Replace the ochre shape lying on its side with the sleeping lion from image 2: eyes closed, head in the upper right third, near forepaw resting at center frame. Replace the small slate-blue shape at lower left with the wood mouse from image 3, mid-stride, running right. Replace the gray cylinders and cones with the forest clearing from image 4: the mossy fallen trunk behind the lion, the fern clump soft at the far left edge, leaf litter in sharp foreground detail.

Warm late-afternoon sunlight from screen right, dappled through leaves; the lion's face half in the trunk's shade. Natural color, shallow depth of field focused on the mouse.

**Do not:** move or resize anything, open the lion's eyes, add other animals, add text.

## Check before approval

- The mouse is the same size relative to the paw as in image 1.
- The trunk, fern clump and beech are where image 1 has them.
- The lion's eye is closed.
