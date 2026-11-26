# FLUX3 explicit-box pilot

Three supplemental spatial-control tests from canvas_multi_object_v1: cat/dog swap, three-mug cycle, plant/ottoman swap. This uses ONE clean source image and manually supplied source/target boxes, plus explicit user-level edit text. It does not test direct interpretation of circles or arrows, and is not directly comparable to the two-image canvas protocol.

The boxes are [top,left,bottom,right] in [0,1], passed to the official prompt upsampler as `boxes` via request.extra.flux3_boxes. The upsampler converts them to [0,1000] and locks their values in the final caption. Targets preserve source box size; animals/plant/ottoman use ground-contact target anchors, mugs use center anchors. Source boxes are approximate manual spatial cues, not precise masks or GT.

Images are hard links to the original pilot source files. No target GT and no automated PSNR. Inspect identity, full-object relocation, contact, occlusion and scene preservation. The actual expanded caption is saved in result metadata.
