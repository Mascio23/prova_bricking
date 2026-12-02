# prova_bricking: infill sectioning against warping

Python implementation of the infill sectioning criterion proposed by
**Shen, Veeramani, Qin (2026)**, *"Warpage mitigation through infill sectioning in
fused filament fabrication"*, IISE Transactions 58(1):57-69.

The program reads the 3D model of a **2.5D** part (constant cross-section along Z:
plates, test specimens, wrenches) as STL or STEP and does the following:

1. extracts the XY footprint of the part;
2. computes its image moments: area, centroid, principal axes and equivalent
   ellipse, with aspect ratio AR = major axis / minor axis;
3. recursively bisects the footprint **along the minor axis, through the centroid**,
   until every sub-region has `area ≤ max_area` **and** `AR ≤ max_ar`;
4. gives neighbouring regions alternating infill angles (45°/135°);
5. writes a JSON report, a PNG check image and **one STL file per sub-region**, to be
   used as *modifiers* in Bambu Studio;
6. with `--export-3mf`, also writes a **ready Bambu Studio project (.3mf)**: part and
   modifiers already assembled, modifiers already of type "Modifier", and
   `infill_direction` already set (alternating 45°/135°).

**Step-by-step guide, recipes and troubleshooting: [USER_GUIDE.txt](USER_GUIDE.txt)**
(Italian version: [GUIDA_USO.txt](GUIDA_USO.txt)).

![100×20 specimen](docs/esempio_provino.png)
![wrench](docs/esempio_chiave.png)

---

## Installation

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install cadquery-ocp         # only to read STEP files (OpenCascade kernel)
```

Python ≥ 3.10 is required. `cadquery-ocp` is optional: without it the program still
works on STL, OBJ, PLY, 3MF and similar files.

## Graphical interface

If you prefer not to type commands:

```bash
python section_infill_gui.py
```

The window adapts to the screen: the command and the buttons stay visible at the bottom
whatever its height, each tab scrolls (mouse wheel or the bar on its right) when it is taller
than the window, and you can drag the bar between the preview and the log, or the one between
the tabs and the preview, to give room to either.

![interface, Bambu Studio tab](docs/gui_bambu.png)

The window has three tabs:
1. **Part and files**: model (STL or STEP), output folder, prefix, and what to write
   (clean PNG, PNG with details, modifier STLs, `.3mf` project).
2. **Sectioning**: maximum area and aspect ratio, the two angles, the **third angle,
   only where needed** and **fourth angle, only if three are not enough** checkboxes
   and, under *Advanced*, mode, footprint, minimum area,
   minimum region width, depth and modifier margins.
3. **Bambu Studio project**: template, the **Set the sparse infill** checkbox (density
   and pattern, chosen among the Bambu patterns), the **Rotate the part on the plate**
   checkbox (with the degrees) and a box for other modifier settings, one per line
   (`top_shell_layers=7`).

Unticked checkboxes write nothing: the related fields are greyed out and the
corresponding option does not appear in the command. If you untick *Set the sparse
infill*, the modifiers do not touch density and pattern, which stay those of the
template.

The buttons:
- **Preview regions** computes the sectioning and shows it in the window, without
  writing any file in the output folder;
- **Generate** writes the files; the log appears at the bottom right;
- **Copy command** copies the equivalent terminal command (shown at the bottom and
  updated at every change): it lets you repeat a run and document it in the thesis;
- **Save preset… / Load preset…** save and reload all the fields in a `.json` file
  (for example one per DOE condition). At start-up the window reopens the last
  configuration used (`~/.infill_sectioning_gui.json`).

The fields are checked before running: a wrong number, two equal angles, a density
outside 0–100, a file that does not exist or a setting without `=` give a list of
errors and nothing runs.

`tkinter` is included in Python on Windows and macOS. On Linux:
`sudo apt install python3-tk`. The window runs the same `section_infill.py`, so the
result is identical to the terminal's.

### Using Visual Studio Code (Run button)

The repository contains a `.vscode` folder, so the window can be opened from VS Code
with the Run button:

1. Install [Visual Studio Code](https://code.visualstudio.com/) and its **Python**
   extension (VS Code offers it when you open the folder).
2. **File → Open Folder…** and choose the program folder (the one containing
   `section_infill_gui.py`).
3. Choose the Python to use: `Ctrl+Shift+P` → **Python: Select Interpreter**. The one
   you choose is shown at the bottom right.
4. Install the libraries **for that interpreter**: `Terminal → Run Task… →
   Install dependencies` (it runs `pip install -r requirements.txt` with the
   selected interpreter).
5. Open `section_infill_gui.py` and click the **▶ Run Python File** button at the top
   right of the editor. The window opens.

You can also press **F5** (or open *Run and Debug*) and choose **Open the GUI**: this
works whichever file is open. The other launch configurations ask you for the paths:
*Section a model*, *Check a G-code*, *Run the tests*. `Terminal → Run Task…` has
*Open the GUI* and *Run the tests* too, and the **Testing** view lists the pytest
tests.

If a library is missing for the selected interpreter, the program does not stop with a
traceback: it shows a message with the exact command to type for that Python (this is
the most common problem when the interpreter selected in VS Code is not the one where
`pip install` was run).

Notes: the `.vscode` files are plain configuration. I could not run VS Code itself in
the cloud session where they were written, only check the JSON and start the script from
another working folder: if a menu name differs in your version, the same commands can be
run from the integrated terminal. If very long OneDrive paths (with spaces and
apostrophes) misbehave, copy the program to a short folder such as `C:\infill`.

## Command line

```bash
python section_infill.py specimen.stl --max-area 900 --max-ar 2.0 --out-dir ./output
python section_infill.py specimen.step --out-dir ./output          # STEP (needs cadquery-ocp)
```

| Option | Default | Meaning |
|---|---|---|
| `--max-area` | 900 | maximum area of a sub-region [mm²] |
| `--max-ar` | 2.0 | maximum aspect ratio of the equivalent ellipse |
| `--mode` | `bisect` | `bisect` is the method of Shen et al.; `nsplit` is **experimental** (see below) |
| `--angles A1 A2` | 45 135 | the two infill angles to alternate [°] |
| `--extra-angle DEG [DEG]` | (not used) | one or two extra angles, used **only** if two angles are not enough (T-junctions) and on as few regions as possible; the second one only if three are not enough; for example `90` or `90 0` |
| `--min-contact` | 1.0 | two regions are neighbours only if they share an edge at least this long [mm]; shorter contacts are corners and are ignored when assigning angles (a larger value needs fewer extra angles) |
| `--margin-xy` | 2.0 | how far the modifiers extend beyond the outer walls of the part [mm] |
| `--margin-z` | 1.0 | how far the modifiers extend above the part [mm] |
| `--footprint` | `projection` | `projection` = shadow of the mesh on XY; `section` = cross-section at mid height |
| `--min-area` | 1.0 | below this area [mm²] a region is not bisected any more (safety stop) |
| `--min-width` | 2.0 | regions narrower than this [mm] (mean width `2·area/perimeter`) are slivers: they are not split and are merged into the neighbours (0 = off) |
| `--max-depth` | 12 | maximum recursion depth |
| `--step-tolerance` | 0.05 | linear deflection of the STEP tessellation [mm] |
| `--raster-pixel` | 0.1 | pixel [mm] of the `cv2.moments` cross-check of the moments (0 = skip) |
| `--prefix` | file name | prefix of the output files |
| `--export-3mf` | | also writes the Bambu Studio project `<prefix>.3mf` |
| `--template-3mf` | | `.3mf` project saved by Bambu Studio from which printer, filament and process are copied |
| `--plate-rotation DEG` | 0 | rotates the part and the modifiers by DEG degrees on the plate (counter-clockwise seen from above) and adds DEG to the angles: the angles **relative to the part** stay 45°/135° (see "Part rotated on the plate") |
| `--inherit-infill` | | does not write density and pattern of the sparse infill in the modifiers: those of the template stay |
| `--infill-density PCT` | 100 | sparse infill density [%] of every modifier in the `.3mf` (0–100) |
| `--infill-pattern` | `rectilinear` | sparse infill pattern, with the Bambu Studio menu name (spaces → hyphens): see the pattern table below |
| `--bottom-layers N`, `--top-layers N` | | the region modifiers cover **only** the first N and the last M layers; the middle gets one modifier with no top/bottom layers, so the sparse infill is continuous (see "Continuous sparse infill"). Always together |
| `--layer-height MM`, `--first-layer-height MM` | template's | layer heights used to size those blocks: they must be the ones you slice with |
| `--blocks-as infill\|shells` | `infill` | how the region modifiers make their layers: `infill` = autonomous zones (1 wall, no top/bottom shell, 100 % rectilinear in the region's direction); `shells` = solid layers made by the shell logic (see below) |
| `--block-wall-loops N` | 1 | walls around each zone of the blocks (`--blocks-as infill`); `--wall-loops` / the template apply to the middle only |
| `--central-modifier auto\|yes\|no` | `auto` | the modifier of the middle: `auto` writes it only for a plain extrusion (no steps or pockets inside) |
| `--transition-layers N` | 0 | N denser layers right **under** the top block, so that its first layer does not span the wide gaps of a low density (see "Low densities: transition layers"); needs `--bottom-layers` / `--top-layers` |
| `--transition-density PCT` | 60 | sparse infill density of the transition layers |
| `--transition-pattern NAME` | the middle's | pattern of the transition layers |
| `--transition-bottom-layers M` | 0 | M layers with the same density right **over** the bottom block (symmetry in thickness) |
| `--wall-loops N` | template's | number of walls of the specimen, written into the `.3mf` as an **object** setting (same for the part and all the modifiers); needs `--export-3mf` |
| `--3mf-setting KEY=VALUE` | | additional override for every modifier in the `.3mf`, repeatable |
| `--no-stl`, `--no-png` | | do not write the STLs / the PNGs |
| `--no-png-details` | | write only the clean PNG, not the one with the details |
| `--png-dpi` | 200 | resolution of the PNGs |

To generate test parts (100×20×4 specimen, L, plate with hole, wrench):

```bash
python examples/make_test_parts.py
python section_infill.py examples/parts/provino_100x20x4.stl --out-dir output
```

### Output

With `--out-dir output` and input `provino.stl`:

| File | Content |
|---|---|
| `provino_sections.json` | parameters, moments of the part, vector/raster check of the moments; for each region: polygon, bbox, area, AR, centroid, angle (relative to the part and on the plate), depth, bisection path, neighbours, modifier STL |
| `provino_sections.png` | clean preview: footprint, regions coloured and hatched according to the angle, region numbers, cuts, modifier outlines |
| `provino_sections_details.png` | the same plus, for every region, angle, area and aspect ratio, and the equivalent ellipses (`--no-png-details` skips it) |
| `provino_modifier_00_45deg.stl`, … | one prism per region, **in the same coordinate system as the part**. The number is the region id, the suffix is the angle to assign |
| `provino.3mf` | (only with `--export-3mf`) Bambu Studio project with part + configured modifiers |

On the 100×20 mm specimen with the default thresholds:

```
4 regions, all within thresholds: True
  R0  angle=   45°  area=   500.00 mm²  AR= 1.25  bbox=[0.0, 0.0, 25.0, 20.0]
  R1  angle=  135°  area=   500.00 mm²  AR= 1.25  bbox=[25.0, 0.0, 50.0, 20.0]
  R2  angle=   45°  area=   500.00 mm²  AR= 1.25  bbox=[50.0, 0.0, 75.0, 20.0]
  R3  angle=  135°  area=   500.00 mm²  AR= 1.25  bbox=[75.0, 0.0, 100.0, 20.0]
```

The sequence is 100×20 (A = 2000, AR = 5) → 2 × 50×20 (A = 1000 > 900, AR = 2.5 > 2)
→ 4 × 25×20 (A = 500, AR = 1.25). On a region that stays connected, bisection always
yields 2ⁿ parts per branch, as in the case studies of the paper (cap: 4, wrench: 8).

---

## How it works (details useful for the thesis)

**Footprint.**
- **STL:** the non-vertical triangles of the mesh are projected on XY and merged with
  shapely (`union_all`). Inner holes and multiple parts are handled.
- **STEP:** the B-rep is read with OpenCascade (`cadquery-ocp`), tessellated
  (`BRepMesh_IncrementalMesh`) and then follows the same pipeline as the STL.
- With `--footprint section` the footprint is instead the cross-section of the mesh at
  mid height. On a 2.5D part the two methods coincide (a test checks it).

**Moments.**
- They are computed exactly on the polygon (Green's theorem, holes included).
- From the covariance matrix `[[μ20, μ11], [μ11, μ02]] / A` the eigenvalues
  λ1 ≥ λ2 are obtained. The principal axes are the eigenvectors, the semi-axes of the
  equivalent ellipse are `a = 2√λ1` and `b = 2√λ2`, and `AR = √(λ1/λ2)`. For a w×h
  rectangle this gives exactly AR = w/h.
- As an independent check, the footprint is also rasterised and analysed with
  `cv2.moments`. The comparison ends up in the JSON (`part.moments_check`).

**Bisection.** A region is cut if `area > max_area` **or** `AR > max_ar`. The
inequalities are strict: a region with AR = 2.0 exactly is fine. The cut is the line
perpendicular to the major axis (that is, along the minor axis) through the centroid.
The procedure is repeated on both halves.
- If a cut splits a half into disconnected pieces (for example cutting a U), every
  piece becomes a region of its own and goes on independently.
- `--min-area` and `--max-depth` are safety stops. Regions that stop because of these
  limits are marked `within_thresholds: false` in the JSON and "(!)" in the PNG.
- **Slivers** (`--min-width`, default 2 mm). When a cut runs close to an edge it leaves a
  thin strip between the cut and the edge. Such a strip has a huge aspect ratio, so the
  bisection would keep halving it and produce dozens of regions of ~1 mm² (on a 266 ×
  120 mm plate with three windows: 58 regions, 24 of them slivers). A piece whose mean
  width `2·area/perimeter` is below `--min-width` is therefore not split; afterwards every
  sliver is merged into the neighbouring regions: the regions grow into it by small
  steps, so a long strip is divided among the regions it touches, and no area is lost
  or counted twice (the partition stays exact). 2 mm is about two walls per side: a
  narrower piece contains no infill anyway. The same plate gives 34 regions, none out of
  threshold. A merged region can exceed a threshold slightly: it is then flagged "(!)".
  A thin part that cannot be merged (the far end of a thin rib) stays a region of its
  own, flagged `sliver`. `--min-width 0` restores the old behaviour. Fragments left by a
  cut that grazes a thin rib (a "sliver" smaller than a square of side `--min-width`) are
  merged into the neighbour they share the longest boundary with, however short that
  contact is, so they never get a modifier of their own (a 0.8 mm rib used to give nine
  fragments of 0.01 mm²). A rib that is itself thinner than `--min-width` stays one
  region and the program says so: it holds no infill, its angle has no effect. This is an
  addition of this program, not a step of the method of Shen et al.

**Input checks.** Before doing any work the program rejects impossible values
(`--max-area` ≤ 0, `--max-ar` < 1, negative widths/contacts) and unusable models (missing
file, not a mesh, empty, only vertical walls, zero height) with a one-line `error: …`.
It warns, and goes on, about a part smaller than 10 mm (probably inches or metres), larger
than 1000 mm (probably micrometres), or a mesh that is not watertight. The warnings are
also stored in the JSON (`warnings`).

**Clean modifier meshes.** The outline of every modifier is cleaned before it is extruded
(redundant vertices, zero-width spikes and the micro-arcs left by merging slivers are
removed, at most 5 µm of shift), so every modifier STL is a closed mesh without
zero-area triangles. A real plate used to give 14 open modifiers out of 34 and two
modifiers of 2300 triangles each; now none are open and the project has a third of the
triangles. Open or very heavy meshes are a likely cause of Bambu Studio freezing when it
opens the `.3mf`.

**Angles.**
- Two regions are neighbours if they share a stretch of boundary (> 0.01 mm). Touching
  at a single point does not count.
- Angles are assigned by 2-colouring the adjacency graph (exhaustive search up to 16
  regions, heuristic beyond).
- With T-junctions the graph can contain odd cycles. In that case a perfect alternation
  does not exist: the program chooses the assignment that minimises the length of
  boundary shared between regions with the same angle and reports it in
  `summary.adjacency_conflicts`. This happens with non-rectangular shapes (T, large L,
  C), not with a rectangular specimen, where bisection gives slices in a row.
- **Extra angles, only where needed** (`--extra-angle 90` or `--extra-angle 90 0`). If
  two angles are not enough, the program looks for the colouring that uses the fewest
  distinct angles (three, and the fourth only if three are impossible) and, among those,
  the **fewest regions** with an extra angle (ties: smallest area). It is a branch and
  bound with the DSATUR rule and a limit on the nodes visited, so on large parts the
  result is the best found, not a proof of optimality. If two angles are enough, the
  extra ones never appear.
  - *When three are not enough:* a region surrounded by an **odd** ring of neighbours
    cannot be coloured with three angles (the neighbours would need two alternating
    angles around an odd ring). The bisection of a curved or perforated part produces
    such mosaics easily: on an S-shaped part of 40000 mm² (69 regions, 5 holes) there are
    51 triangles of mutually adjacent regions and 16 of them are disjoint, so at least
    16 regions need an extra angle whatever the algorithm; the program finds 18 with two
    extra angles (four angles always suffice for a plane subdivision). Without the second
    extra angle the program reports the conflicts and says what to add: it never
    pretends it has resolved them.
  - *Costs to know:* between a region with an extra angle and its neighbours the
    difference is 45° and not 90°, so the alternation is weaker there; and `0°` or `90°`
    are parallel and perpendicular to the X axis **of the part**.
  - *`--min-contact`:* two regions that touch only along a few tenths of a millimetre are
    a corner, not a shared edge, and the printed part does not notice a same-angle
    contact there. Contacts shorter than `--min-contact` (default 1 mm) are therefore not
    counted as neighbours. Raising it (3–5 mm) removes many triangles: on the S part, 3 mm
    lets three angles suffice with 15 extra regions.
  In the JSON: `summary.extra_angle_regions` and, for each region, `extra_angle` and
  `extra_angle_level` (1 = first extra angle, 2 = second); in the PNG the extra angles
  have their own colour and hatching, and the legend says "extra, only where needed".

**Modifier STLs.**
- Each modifier is the prism of the region, enlarged by `--margin-xy` **only on the
  outer sides** of the part. On the cut sides the modifiers touch exactly along the cut
  line, without overlapping. Together they cover the whole part (also checked by the
  tests).
- In Z they go from the base of the part to `top + margin-z`. **They do not extend below
  the base**: nothing is printed there, and a modifier below the plate could distort the
  placement of the object in Bambu Studio when it drops it on the plate.

**`--mode nsplit` (EXPERIMENTAL, not the method of Shen et al.).**
It divides the footprint into N slabs of equal width along the major axis, with the
smallest N that satisfies the thresholds. On the 100×20 specimen it gives 3 slabs of
33.3 mm (AR 1.67). It only serves as a comparison in the DOE plan. The JSON flags it in
the `method` field. It works only on simple elongated shapes: it cuts across the major
axis of the whole footprint, so it cannot shorten parts that run parallel to the cuts
(the long bars of a frame, a plate with windows). When the thresholds cannot be met even
with 64 slabs the program stops with an error and writes nothing; use `bisect` for such
shapes.

## Tests

```bash
python -m pytest -q
```

The tests cover:
- analytic moments of the rectangle and vector/raster comparison on a rectangle, L,
  plate with hole, wrench and rotated rectangle;
- **the reference case 100×20 → 4 regions of 25×20 mm (A = 500, AR = 1.25), angles
  45/135/45/135**;
- rotation invariance, strict inequalities of the thresholds, long strips (8 regions);
- exact partition (no uncovered or overlapping area) on generic shapes;
- modifier coverage;
- the extra angles: only where needed, on the fewest regions (checked by brute force on
  a small shape; on the large S-shaped part against a lower bound), the fourth angle only
  when three are impossible, and the report of the cases that remain unresolved;
- full pipeline STL → JSON/PNG/STL;
- STEP reading, skipped if `cadquery-ocp` is not installed;
- `.3mf` export: comparison with a project saved by hand from Bambu Studio 2.08
  (`tests/data/bambu_reference_provino.3mf`). Transforms, position on the plate,
  vertex-by-vertex geometry and printer/filament settings must coincide. The modifiers
  must have type `modifier_part` and the right `infill_direction`. There is also a
  check read with `lib3mf` (the reference library of the 3MF consortium), if installed
  (`pip install lib3mf`);
- plate rotation: transform, compensated angles, G-code checked on a rotated part;
- the form of the interface, its validation, the command it produces and the
  start-up check of the libraries; a smoke test of the window itself (needs tkinter and
  a display, otherwise skipped; on Linux: `xvfb-run python -m pytest tests`).

---

## Importing into Bambu Studio, step by step

> **Note.** The menu names below refer to Bambu Studio 2.08 and may change slightly
> between versions. The deciding check is always the preview after slicing.

### Method 0 (recommended): automatically generated `.3mf` project

1. Prepare once a **template project** with the printer, filament and process of the
   experimental campaign (e.g. H2D + PA6). In Bambu Studio set the presets and save with
   **File → Save Project As…**. The file must be `.3mf`, **not** `.gcode.3mf`.
2. Generate the project:
   ```bash
   python section_infill.py specimen.stl --out-dir output --export-3mf \
       --template-3mf template_H2D_PA6.3mf --infill-density 100
   ```
   Each modifier gets `infill_direction` (45 or 135), the sparse infill density and
   pattern (`--infill-density`, `--infill-pattern`) and any override given with
   `--3mf-setting`, which win over the rest. The keys are Bambu Studio configuration
   keys, for example `infill_direction` or `top_shell_layers`. Without
   `--template-3mf` the project contains no print settings and Bambu Studio uses the
   presets selected at that moment.
3. Open `output/specimen.3mf` in Bambu Studio (File → Open Project).
4. Check in the object list that the `…_modifier_XX_…` parts have the **modifier** icon
   and that each shows the direction override. Then slice and check the preview.

The program warns if the sparse infill pattern in use does not print a single direction
per layer, for example Grid.

#### Solid infill (100%) or reduced (x%)

To go from the solid specimen to one with 20% sparse infill, change only
`--infill-density`:

```bash
python section_infill.py specimen.stl --out-dir output_20 --export-3mf \
    --template-3mf template_H2D_PA6.3mf --infill-density 20
```

What changes and what does not, verified on the Bambu Studio sources (`Fill.cpp`) and on
the G-code of a real 20% specimen (H2D, Bambu Studio 2.08):
- **Changes**: the sparse infill density, that is of the intermediate layers. At 100%
  Bambu no longer uses the sparse pattern: all layers are solid and follow the
  "internal solid infill" pattern of the template.
- **Does not change**: the direction. Sparse infill, internal solid, top and bottom all
  use the same `infill_direction` of the modifier. In the G-code of the 20% specimen
  all layers (bottom, internal solid, sparse, top) alternate 45°/135° between adjacent
  regions, and in each region the direction reverses at every layer.
- **One exception, only with sparse infill:** the **internal bridge**, that is the first
  layer covering the sparse infill (layer 15 of 20 in the 4 mm specimen), does not
  follow the alternation. Bambu chooses its direction by itself, from the infill lines
  below, and `infill_direction` does not reach it (the `bridge_angle` parameter only
  applies to external bridges). In the test G-code the bridge is at 135° in all 4
  regions. It counts as one of the 5 top shell layers and only occurs with a density
  below 100%.
- **Does not change**: the number of solid layers: `bottom_shell_layers` and
  `top_shell_layers` come from the template. For more or fewer solid layers change them
  in the template, or only for the modifiers with `--3mf-setting top_shell_layers=7`.

As always, keep density and pattern in the DOE plan: density is a factor of its own, and
the comparison between sectioned and non-sectioned specimens must be made at the same
density.

#### Continuous sparse infill: modifiers only on the top and bottom layers

With a sparse infill (grid, 15 %, ...) each region has its own infill and the lines of one
region do not join those of the next. If the continuity of the infill matters, limit the
modifiers to the layers where the **solid** infill is printed (bottom and top shell), which
are the only ones that need the 45°/135° alternation, and leave the middle of the part to
the global infill:

```bash
python section_infill.py part.stl --out-dir output --export-3mf \
    --template-3mf template_H2D_PA6.3mf --bottom-layers 3 --top-layers 5
```

What is written, for a part of N layers (the program prints the exact heights):

| Modifier | Height | Settings |
|---|---|---|
| one per region, two blocks each (same outline) | bottom block = layers 1…B, top block = layers N−T+1…N | `--blocks-as infill` (default): `infill_direction` (45/135), `wall_loops=1`, `top/bottom_shell_layers=0`, `sparse_infill_density=100%`, `sparse_infill_pattern=zig-zag` (rectilinear). `--blocks-as shells`: `infill_direction`, `bottom_shell_layers=B`, `top_shell_layers=T`, `bottom/top_shell_thickness=0` |
| central, one (union of the outlines) | layers B+1…N−T | `top_shell_layers=0`, `bottom_shell_layers=0`, thickness 0; plus `--infill-density` / `--infill-pattern` if given, else the template's |

**Why the blocks are "autonomous zones" by default.** A first version (`--blocks-as shells`)
let the shell logic make the block layers solid with the walls of the part. With 2 walls it
worked (G-code verified: 3 + 3 solid layers, continuous sparse middle). With **6 walls** the
zones of the blocks were filled with concentric loops of walls instead of the alternated
infill (seen in the Bambu Studio preview of a real specimen). The remedy was found by hand on
two contiguous modifiers, then adopted: each block modifier gets **1 wall, no top/bottom layers,
100 % rectilinear infill and the 45°/135° direction of its zone**, as if the zones of the top and
bottom were built by hand; only the middle keeps the number of walls of the part (6) and the
sparse infill (60 % grid). I do not know yet exactly why the shell version fills the zones with
walls (the Bambu Studio source says regions with the same wall settings share their perimeters);
the autonomous zones avoid the question, and use the same mechanism that was verified on the
100 % G-code (rectilinear 100 % + `infill_direction`).
Consequences of the autonomous zones: the real top and bottom layers of the part are plain
100 % rectilinear infill (no top-surface pattern, no ironing, no bottom-surface pattern);
there is **no internal bridge** (all the layers of the blocks alternate), but the first block
layer is printed over the gaps of the sparse infill without bridge flow or speed: with a low
density in the middle the lines can sag there; and the zones have 1 wall around them, also
along the outer contour of the part in those layers (the middle keeps the part's walls).

How it was designed (checked in the Bambu Studio source, `PrintObject.cpp` and
`Slicing.cpp`, not yet in a print):

- A modifier belongs to a layer if it contains the plane at the **middle** of the layer.
  The blocks end exactly on layer boundaries (first layer height, then the layer height),
  half a layer away from any middle plane. A test simulates this for odd heights and thin
  last layers.
- A layer is made solid by looking at the top surfaces in the next `top_shell_layers`
  layers (or `top_shell_thickness` mm), **using the numbers of the layer's own region**.
  A block of T layers with `top_shell_layers=T` and thickness 0 is solid in all T layers.
  If the middle kept the global value (5) while the block had 3, the 2 layers below the
  block would also become solid, with the global direction: that is why the middle has its
  own modifier with 0 layers (or why, without it, the block must have at least as many
  layers as the template).
- Top and bottom surfaces are found against the union of all regions
  (`interface_shells` off, the default), so the boundaries between modifiers create no
  solid layers of their own.

Things to know:

- **Slice with the same layer height** (`--layer-height`, default the template's, and
  `--first-layer-height`): the heights of the blocks are computed from them. If the G-code
  has a different number of layers than planned, `analyze_gcode.py` says so.
- **Plain extrusions only for the central modifier.** With no top/bottom layers in the
  middle, a horizontal surface inside the part (a step, a closed pocket) would get no solid
  layers. With `--central-modifier auto` (default) the program slices the part at five
  heights and writes no central modifier if the sections differ from the footprint by more
  than 2 %; the middle then keeps the global settings (it warns if their shell is larger
  than the blocks). Example: the light-button cover (30 mm tall, step at z = 20, 3 800 mm²
  of ledge) gets no central modifier.
- **The middle turns with the part.** With `--plate-rotation` (part on the diagonal) the middle
  must be turned too: it has no direction of its own and used to keep the process's 45° on
  the plate, so its grid was parallel/perpendicular to the part instead of at 45°/135° (seen
  in a real G-code: 44.6° and 135° on a part at 42.7°). Now the central modifier gets
  `infill_direction` = the template's direction (45° by default) + the rotation, and so does
  the object (it covers the middle when there is no central modifier). `analyze_gcode.py`
  checks it on the middle layers (`middle_infill_direction_deg` in the JSON; not for
  patterns without a fixed direction, such as gyroid).
- The density and pattern options now refer to the **middle**. Without them the template's
  stay; the Grid warning does not apply (the middle is not sectioned on purpose).
- The middle has **no alternation by design**: it prints the global direction. The 45°/135°
  mosaic exists only on the solid layers. `analyze_gcode.py` checks only those layers.
- **(`--blocks-as shells` only) The internal bridge cannot be made to alternate.** The first solid layer above the
  sparse infill is an internal bridge. In the Bambu Studio source (`bridge_over_infill`) its
  angle is computed from the infill lines below (perpendicular to the dominant direction,
  per bridged area) and **the surfaces that touch get the same angle**; there is no setting
  to switch it off or to give it a direction (`bridge_angle` is for external bridges). In
  your G-code the whole bridge layer is at 135° on all 16 regions. Consequence: of the T top
  layers, T−1 alternate. If you need N alternating top layers, use `--top-layers N+1`; for
  the DOE compare sectioned and control specimens with the same number of top layers.
  The bottom has no bridge (it rests on the plate). It is probably a second-order effect
  for warping (which starts near the bed), but that is a hypothesis, not a measurement.
- One volume per region (two blocks) keeps the number of modifiers at "regions + 1".

#### Low densities: transition layers

With a sparse infill the lines of the first layer of a block (100 % infill) are printed over
the **gaps** of the grid below, with no bridge flow or speed. The gap between two lines of one
direction is `multiline × spacing / density − line width`: `multiline` is 2 for Grid and 1 for
the single-direction patterns, `spacing = width − height × (1 − π/4)` (0.407 mm for a 0.45 mm line
at 0.2 mm). Both formulas are in the Bambu Studio source (`FillRectilinear::
fill_surface_by_multilines`, `Flow::rounded_rectangle_extrusion_spacing`) and agree with two
G-codes (60 % grid: 1.36 mm, measured; 20 % grid: 4.07 mm):

| density of the middle | 15 % | 20 % | 30 % | 40 % | 60 % |
|---|---|---|---|---|---|
| lines every … mm (Grid) | 5.4 | 4.1 | 2.7 | 2.0 | 1.4 |
| gap between lines … mm | 5.0 | 3.6 | 2.3 | 1.6 | 0.9 |

At 20 % the 3.6 mm gap is too wide and the first block layer can sag. A rule of thumb (not
verified) is to keep the gap around 2 mm or less. Instead of raising the density of the whole
middle (a variable of the DOE), the transition layers raise it only where it is needed:

```bash
python section_infill.py part.stl --out-dir output --export-3mf --template-3mf template.3mf \
    --bottom-layers 2 --top-layers 2 --infill-density 20 --infill-pattern grid \
    --transition-layers 3 --transition-density 60
```

- One more modifier (`<prefix>_modifier_transition_top.stl`), with the outline of the middle,
  between the middle and the top block: layers N−T−K+1 … N−T for K transition layers. With
  `--transition-bottom-layers M` another one (`…_transition_bottom.stl`) over the bottom block.
  The middle then covers the layers in between, and at least 1 is required (clear error
  otherwise). Their heights end on layer boundaries, like the blocks'.
- Settings of a transition: 0 top / 0 bottom layers (like the middle), the density
  `--transition-density` (60 % by default), the pattern `--transition-pattern` (by default the
  pattern of the middle, else the template's), the same `infill_direction` as the middle (turned
  with `--plate-rotation`, so the grid stays continuous), and your `--3mf-setting` overrides.
- A WARNING is printed if the transition density is not higher than the middle's, and a NOTE
  gives the estimated gap for the middle and for the transition (Grid and the single-direction
  patterns).
- With no central modifier (`--central-modifier no`, or `auto` on a part with steps) there are
  no transitions: they are cut out of the central modifier; the program says so.
- The transition layers are **not** sectioned (they print the global direction, like the
  middle). The density profile of the specimen is no longer uniform: state it in the thesis
  (20 % in the bulk, 60 % in the K layers under the top).
- Not verified in Bambu Studio or in a print: that the transition keeps the first block layer
  from sagging, and how Bambu handles the two modifiers that touch on a layer boundary. Check
  in the preview that layers 46-48 (for the example) are denser and in the G-code that the
  first layer of the top block rests on them.

#### Number of walls

`--wall-loops N` (field "Wall loops" in tab 3) sets the number of walls of the specimen. It
is written as a setting of the **object** in the `.3mf` (checked in the Bambu Studio loader:
metadata directly under `<object>` become the object's configuration), so the part and every
modifier have the same number of walls and the regions keep sharing their perimeters. Without
the option the template's `wall_loops` stays. The program warns when the walls take 80 % or
more of the mean thickness of the footprint (then almost no infill is left, and the
sectioning has little effect). The number of walls is a factor of the DOE of its own:
keep it equal between sectioned and control specimens.

#### Back to solid infill (100%)

100% is the default, so just do not pass the option, or pass it explicitly:

```bash
python section_infill.py specimen.stl --out-dir output_100 --export-3mf \
    --template-3mf template_H2D_PA6.3mf --infill-density 100
```

#### Changing the infill type

`--infill-pattern` accepts the Bambu Studio menu names. If there are several words use
hyphens: `--infill-pattern adaptive-cubic`. A wrong name gives an error with the list of
valid names.

| Name to use | Bambu Studio menu | Directions per layer | Effect of the 45°/135° alternation on the sparse infill |
|---|---|---|---|
| `rectilinear` (default) | Rectilinear | one | **verified** on the G-code: works |
| `line` | Line | one | expected like Rectilinear, not verified |
| `aligned-rectilinear` | Aligned Rectilinear | one, the same on all layers | expected, not verified; the direction does not reverse between layers |
| `grid` | Grid | two (±45° together) | **no effect**, verified on the G-code |
| `cubic`, `triangles`, `tri-hexagon`, `honeycomb`, `gyroid`, `adaptive-cubic`, `3d-honeycomb`, `support-cubic`, `cross-hatch`, `lightning`, `concentric`, `hilbert-curve`, `archimedean-chords`, `octagram-spiral`, `cross-zag`, `locked-zag`, `2d-lattice` | same names | several directions, or no preferred direction | **not guaranteed and not verified**. The program prints a warning |
| `zigzag` | Zig Zag | "locked" pattern | as above, not verified |

Note: the **Rectilinear** entry of the menu is stored by Bambu under the name `zig-zag`
(while the menu's `Zig Zag` is `zigzag`, a different pattern). The program handles the
difference: write `rectilinear`.

To use an unverified pattern, check the result with the G-code, as described below.

#### Part rotated on the plate (`--plate-rotation`)

In Bambu Studio `infill_direction` is an angle of the **plate**, not of the part. I
verified it on the sources: the object is sliced into layers already rotated
(`PrintObject::trafo` contains the rotation of the instance) and
`Fill::_infill_direction` does not compensate the rotation. So, if a 100 mm specimen is
placed on the diagonal of the plate at 45°, the regions with `infill_direction = 45`
print lines **parallel to the axis of the specimen**, and those at 135° perpendicular:
it is no longer the 45°/135° configuration relative to the part.

To keep the angles relative to the part, pass the rotation the part has on the plate:

```bash
python section_infill.py specimen.stl --out-dir output_rot --export-3mf \
    --template-3mf template_H2D_PA6.3mf --plate-rotation 42.4
```

In the `.3mf` the part and the modifiers are rotated by 42.4° about the vertical axis
(counter-clockwise seen from above, plate centre) and each modifier gets
`infill_direction = relative angle + rotation`, for example 45° → 87.4° and
135° → 177.4° (modulo 180°). The program prints the conversion table, and in the JSON
each region has `infill_angle_deg` (relative to the part) and `plate_angle_deg` (on the
plate). If the part (rotated or not) leaves the printable area of the template, there is
a warning; without a template the default 350 × 320 mm plate is assumed.

To choose the rotation: 0° = long side along X; 90° = along Y; for the diagonal of the
H2D (350 × 320 mm) the angle is `atan(320/350) ≈ 42.4°`.

> ⚠️ **Do not rotate the part by hand in Bambu Studio after opening the `.3mf`:** the
> modifiers would rotate with the part, but the `infill_direction` values stay those
> written, and the compensation is lost. If you need another rotation, regenerate the
> project with `--plate-rotation`. If you use methods A/B (manual STL import) and rotate
> the part by θ, set on each modifier the `plate_angle_deg` value of the JSON
> (relative angle + θ) and not the value in the file name.
>
> In the "Rotation Z" field of Bambu Studio you should see again the value passed to
> `--plate-rotation`, but I could not verify it in the interface: check that the
> direction is counter-clockwise, as in the plate thumbnail.

#### Checking the result on the G-code

After slicing, export the plate with **File → Export → Export plate sliced file**
(`.gcode.3mf`) and run:

```bash
python analyze_gcode.py specimen.gcode.3mf output/specimen_sections.json
```

For each layer and region it prints the dominant direction of the infill lines (on the
plate) and the extruded length, then makes two checks on all layers:
1. adjacent regions have the configured angle difference (90° for 45°/135°, 45° where
   the third angle was used);
2. the direction **relative to the part** is the configured one (45° or 135°, plus 90°
   on alternate layers), whatever the rotation of the part on the plate. Rotation and
   position are read from the JSON (`bambu_3mf.placement`).

It exits with code 0 if everything is correct, 1 otherwise. Bridge layers are not
checked, because their direction is automatic. With Grid, or with a multi-direction
pattern, `45+135` appears in the cells of the sparse layers and the check fails. With a
part rotated **without** compensating the angles the regions stay orthogonal to each
other, but the second check fails.

If the JSON does not contain the position (generated by an earlier version) or the part
was rotated by hand in Bambu Studio, use `--rotation DEG` and, for a non-symmetric
part, `--offset DX DY`.

### Method A: load part and modifiers together as a multi-part object

This method keeps the relative positions **exactly**, because all STLs are in the same
coordinate system.

1. **File → Import → Import 3MF/STL/STEP…** (Ctrl+I). Select **together** the part file
   (e.g. `specimen.stl`) and all the `specimen_modifier_XX_*deg.stl`.
2. To the question *"Multi-part object detected… Load these files as a single object
   with multiple parts?"* answer **Yes**. You get a single object with N+1 parts in the
   object list.
3. **Mandatory step:** in the object list, for each `…_modifier_XX_…` part right-click →
   **Change type** → **Modifier**. The real part stays "Part".
   > ⚠️ If you skip this step the "modifiers" stay **solid parts** and are printed: the
   > specimen becomes 104×24×5 mm instead of 100×20×4, because the modifiers extend 2 mm
   > per side and 1 mm above. It happened in the first test project: in the `.3mf` the
   > parts were `subtype="normal_part"` and the sliced plate measured 104×24 mm.
4. For each modifier, set the infill direction:
   - select the modifier in the object list, then right-click → **Add settings** (or the
     icon to add parameters) → category **Strength**, or search "direction";
   - set the infill direction (configuration key `infill_direction`) to the value given
     in the file name (45 or 135). Set it **explicitly also at 45°**: if you later change
     the global direction of the process, the modifiers left at the default would follow
     it;
   - in Bambu Studio 2.08 there is no separate direction for solid infill: in the test
     G-code also the solid layers (bottom, internal solid, top) followed the
     `infill_direction` of each modifier.
5. **Slice** and check the preview layer by layer: in adjacent regions the infill lines
   must be orthogonal to each other.

### Method B: add the modifiers to an already loaded object

1. Import only the part.
2. Right-click the object → **Add modifier** → **Load…** and choose one or more
   `…_modifier_XX_…stl`.
3. Check the position of the modifier. Depending on the version, Bambu Studio might
   reposition the loaded modifier instead of keeping the original coordinates. In the
   JSON, `modifier_center_offset_from_part_center_mm` gives for each modifier the shift
   (X, Y, Z) of the centre of its bounding box from the centre of the part's. Use it to
   correct the position in the manipulation panel, or switch to method A.
4. Check that the type is "Modifier" and set the infill direction as in points 3–4 of
   method A.

### Warnings

- **The infill direction in Bambu Studio refers to the plate, not to the part.** If you
  rotate the object on the plate, the angles relative to the part change (at 90°, 45°
  and 135° swap). To place the part at any angle, generate the project with
  `--plate-rotation` (see "Part rotated on the plate") instead of rotating it by hand.
- **Do not use the Grid pattern for the sparse infill.** Grid prints both +45° and −45°
  on every layer, so rotating it by 90° gives exactly the same drawing and the 45°/135°
  alternation between regions has no effect. I verified it on the G-code of a real test
  (Bambu Studio 2.08, Grid 15%): in the sparse layers all 4 regions had lines at 45° and
  135° in equal parts. In the solid layers (bottom, internal solid, top) instead the
  regions alternated correctly 45/135/45/135, with a 90° rotation at every layer. For
  the sparse infill use a single-line pattern, for example Rectilinear, to be fixed in
  the DOE. Always check the preview.
- With single-line patterns that rotate by 90° at every layer (like the solid ones
  above), two regions at 45° and 135° stay in opposite phase on *every* layer, which is
  the alternation we want. *Aligned rectilinear* instead does not rotate between layers:
  the regions are still at 45° and 135°, but the orientation of each region is the same
  on all layers. It is another experimental condition.
- The modifiers change only the parameters you set. Walls, top and bottom follow the
  settings of the object, unless you add other overrides.

---

## How the `.3mf` is built

The format was derived from a project saved by Bambu Studio 2.08
(`tests/data/bambu_reference_provino.3mf`, from which the Bambu account id was removed).
Every detail was verified on the Bambu Studio sources: `ModelVolume::type_from_string`
in `src/libslic3r/Model.cpp` and the `_BBS_3MF_Importer` importer in
`src/libslic3r/Format/bbs_3mf.cpp`.
- one object with components in `3D/3dmodel.model`, and one mesh per part in
  `3D/Objects/object_1.model`, centred on its own bounding box;
- in `Metadata/model_settings.config`, each part has `subtype="normal_part"` (part) or
  `subtype="modifier_part"` (modifier). Every other `<metadata key=… value=…>` of the
  part is loaded as an override of that part, for example `infill_direction`;
- Bambu Studio treats the file as its own project only if the `Application` metadata
  starts with `BambuStudio-`. The value is copied from the template;
- `Metadata/project_settings.config`, that is printer, filament and process, is copied
  as it is from the template;
- the plate metadata are also copied from the template, in particular
  `filament_map_mode` and `filament_maps`, the filament→nozzle mapping needed by
  two-nozzle printers such as the H2D, and the auxiliary files
  (`filament_sequence.json`, header of `slice_info.config`). The plate thumbnails
  (`plate_1.png`, `plate_1_small.png`) are generated. Apart from the thumbnails and the
  identifiers, the file has the same structure as a project saved by Bambu Studio;
- the object rotation is the 3MF transform of the build item; Bambu Studio reads the
  12 numbers into the columns of its matrix (`bbs_get_transform_from_3mf_specs_string`),
  so the first triple is the image of the X axis: `(cos, sin, 0)` for a counter-clockwise
  rotation.

## Structure

```
section_infill.py              command line
section_infill_gui.py          graphical interface (tkinter)
analyze_gcode.py               check of the infill directions in the G-code
infill_sectioning/
  footprint.py                 STL/STEP reading and extraction of the XY footprint
  moments.py                   exact (Green) and raster (cv2.moments) moments
  sectioning.py                recursive bisection, nsplit, adjacency, angles, modifiers
  export.py                    JSON, PNG, STL
  bambu3mf.py                  Bambu Studio project (.3mf)
  gui_model.py                 fields of the interface, validation and generated command
  deps.py                      start-up check of the libraries
tests/                         pytest tests (see "Tests"); tests/data = reference project
examples/make_test_parts.py    procedural test parts
.vscode/                       Visual Studio Code configuration (Run button, tasks, tests)
docs/                          images; README.it.md = Italian README (snapshot)
USER_GUIDE.txt                 user guide (English)
GUIDA_USO.txt                  user guide (Italian)
```
