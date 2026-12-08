Find objects in a painting. The list of objects comes with the image; return one entry per ID in `hotspots`.

For each object, set `found` to false if it is not in the painting. Otherwise give `box_2d` as [ymin, xmin, ymax, xmax], each scaled from 0 to 1000 relative to the image, tightly around the whole object. If an object sits inside another, such as a person under an arch, box each one on its own.

Also report in `visible_text` any letters or words you can read anywhere in the painting; leave it empty if there are none. Scribbles that are not letters don't count.
