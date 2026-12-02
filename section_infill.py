#!/usr/bin/env python3
"""Infill sectioning for FFF warpage mitigation (Shen, Veeramani, Qin, 2026).

Example:
    python section_infill.py provino.stl --max-area 900 --max-ar 2.0 --out-dir ./output
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from infill_sectioning import __version__
from infill_sectioning.bambu3mf import (Volume, build_3mf, infill_settings, pattern_choices,
                                        pattern_warning, placement, plate_fit_warning,
                                        read_template, write_3mf)
from infill_sectioning.export import (build_report, write_central_stl, write_json,
                                      write_modifier_stls, write_png, write_transition_stls)
from infill_sectioning.footprint import extract_footprint, load_mesh
from infill_sectioning.moments import polygon_moments, raster_moments
from infill_sectioning.sectioning import section
from infill_sectioning.shells import (CENTRAL_SETTINGS, extrusion_spacing, line_gap, plan_shells,
                                      prismatic_deviation)


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Split the XY footprint of a 2.5D part into sub-regions with "
                    "alternating infill direction (Shen et al., 2026).")
    p.add_argument("model", type=Path, help="input model (.stl, .step/.stp, .obj, .3mf ...)")
    p.add_argument("--out-dir", type=Path, default=Path("output"))
    p.add_argument("--max-area", type=float, default=900.0,
                   help="max sub-region area [mm^2] (default 900)")
    p.add_argument("--max-ar", type=float, default=2.0,
                   help="max equivalent-ellipse aspect ratio (default 2.0)")
    p.add_argument("--mode", choices=["bisect", "nsplit"], default="bisect",
                   help="bisect = method of the paper (default); "
                        "nsplit = EXPERIMENTAL equal-width N slabs, for comparison only")
    p.add_argument("--angles", type=float, nargs=2, default=[45.0, 135.0],
                   metavar=("A1", "A2"), help="the two infill angles [deg] (default 45 135)")
    p.add_argument("--extra-angle", type=float, nargs="+", default=None, metavar="DEG",
                   help="extra infill angle(s) [deg], one or two, used ONLY if two angles are "
                        "not enough (T-junctions between regions) and then on as few regions "
                        "as possible. The second one only if three angles are not enough "
                        "(a region surrounded by an odd ring of neighbours needs four). "
                        "Default: not used. All angles must differ (e.g. --extra-angle 90 0)")
    p.add_argument("--min-contact", type=float, default=1.0, metavar="MM",
                   help="two regions count as neighbours only if they share an edge at least "
                        "this long [mm] (default 1): shorter contacts are corners, and they "
                        "are ignored when the angles are assigned. A larger value needs fewer "
                        "extra angles")
    p.add_argument("--min-area", type=float, default=1.0,
                   help="never create regions smaller than this [mm^2] (safety stop)")
    p.add_argument("--min-width", type=float, default=2.0, metavar="MM",
                   help="regions narrower than this [mm] (mean width 2*area/perimeter) are "
                        "slivers left by a cut close to an edge: they are not split further "
                        "and are merged into the neighbouring regions. About two walls per "
                        "side: a narrower piece contains no infill. 0 = off (default 2)")
    p.add_argument("--max-depth", type=int, default=12, help="max recursion depth")
    p.add_argument("--footprint", choices=["projection", "section"], default="projection",
                   help="footprint extraction method (default projection)")
    p.add_argument("--margin-xy", type=float, default=2.0,
                   help="modifier overhang beyond the part's outer walls [mm]")
    p.add_argument("--margin-z", type=float, default=1.0,
                   help="modifier overhang above the part's top [mm]")
    p.add_argument("--step-tolerance", type=float, default=0.05,
                   help="STEP tessellation linear deflection [mm]")
    p.add_argument("--raster-pixel", type=float, default=0.1,
                   help="pixel size [mm] for the cv2.moments cross-check (0 = skip)")
    p.add_argument("--prefix", default=None, help="file name prefix (default: model name)")
    p.add_argument("--export-3mf", action="store_true",
                   help="also write a Bambu Studio project (.3mf) with the part and the "
                        "modifiers, infill_direction already set on each modifier")
    p.add_argument("--template-3mf", type=Path, default=None,
                   help="Bambu Studio project (.3mf, File > Save Project) whose printer/"
                        "filament/process settings are copied into the exported .3mf")
    p.add_argument("--plate-rotation", type=float, default=0.0, metavar="DEG",
                   help="rotate the part (and its modifiers) by DEG degrees about the vertical "
                        "axis on the plate, counter-clockwise seen from above. In Bambu Studio "
                        "the infill direction refers to the PLATE, so this option adds DEG to "
                        "every modifier's angle: the angles relative to the part stay 45/135. "
                        "Written into the .3mf (--export-3mf); the JSON lists the plate angles")
    p.add_argument("--inherit-infill", action="store_true",
                   help="do not write the sparse infill density and pattern into the "
                        "modifiers: they keep the ones of the template/process "
                        "(--infill-density and --infill-pattern are then ignored)")
    p.add_argument("--infill-density", type=float, default=None, metavar="PCT",
                   help="sparse infill density [%%] of every modifier in the .3mf "
                        "(default 100 = fully solid). The top/bottom solid layers are not "
                        "affected: they keep the 45/135 alternation. With --bottom-layers / "
                        "--top-layers it is the density of the central modifier (default: "
                        "the template's)")
    p.add_argument("--infill-pattern", default=None,
                   help="sparse infill pattern of every modifier in the .3mf, as named in "
                        "the Bambu Studio menu (spaces -> hyphens). Default: rectilinear "
                        "(with --bottom-layers / --top-layers: the template's, for the "
                        "central modifier). "
                        "Single line direction per layer (best for the 45/135 alternation): "
                        "rectilinear, line, aligned-rectilinear. Others: " + pattern_choices())
    p.add_argument("--bottom-layers", type=int, default=None, metavar="N",
                   help="the region modifiers cover only the first N layers of the part "
                        "(its bottom solid layers); together with --top-layers. The middle of "
                        "the part is left to ONE modifier with no top/bottom layers, so the "
                        "sparse infill (grid, ...) stays continuous across the regions")
    p.add_argument("--top-layers", type=int, default=None, metavar="N",
                   help="the region modifiers cover only the last N layers of the part "
                        "(its top solid layers); together with --bottom-layers")
    p.add_argument("--layer-height", type=float, default=None, metavar="MM",
                   help="layer height used to size the modifier blocks (default: the "
                        "template's layer_height, else 0.2). Must be the one you slice with")
    p.add_argument("--first-layer-height", type=float, default=None, metavar="MM",
                   help="height of the first layer (default: the template's "
                        "initial_layer_print_height, else the layer height)")
    p.add_argument("--central-modifier", choices=("auto", "yes", "no"), default="auto",
                   help="with --bottom-layers / --top-layers: the modifier of the middle of "
                        "the part, with no top/bottom layers. auto (default) = yes if the part "
                        "is a plain extrusion, no if it has horizontal surfaces in the middle "
                        "(steps, pockets: they would get no solid layers). With no, the middle "
                        "keeps the global settings, whose top/bottom layer counts should not "
                        "exceed the blocks'")
    p.add_argument("--wall-loops", type=int, default=None, metavar="N",
                   help="number of walls (perimeters) of the specimen, written into the .3mf "
                        "as an object setting (default: the template's wall_loops). It applies "
                        "to the part and to every modifier alike")
    p.add_argument("--3mf-setting", dest="mod_settings", action="append", default=[],
                   metavar="KEY=VALUE",
                   help="extra per-modifier override written into the .3mf, repeatable "
                        "(e.g. sparse_infill_pattern=zig-zag, sparse_infill_density=100%%)")
    p.add_argument("--blocks-as", choices=("infill", "shells"), default="infill",
                   help="with --bottom-layers / --top-layers, how the modifiers of the regions "
                        "make their layers. infill (default): plain 100%% rectilinear infill "
                        "in the direction of the region, 1 wall (--block-wall-loops) and no "
                        "top/bottom shell: autonomous zones, they work with any number of "
                        "walls. shells: the layers are made solid by the shell logic with "
                        "the part's walls (OK with 2 walls; with many walls the zones fill "
                        "with loops of walls)")
    p.add_argument("--block-wall-loops", type=int, default=1, metavar="N",
                   help="walls around each zone of the top/bottom blocks (--blocks-as infill); "
                        "the number of walls of --wall-loops / the template applies to the "
                        "middle only (default 1)")
    p.add_argument("--transition-layers", type=int, default=0, metavar="N",
                   help="with --bottom-layers / --top-layers: N denser layers right under the "
                        "top block (default 0 = none). The first layer of a block is printed "
                        "over the gaps of the sparse infill: with a low density (20%% grid: "
                        "3.6 mm between lines) they are too wide to bridge and the lines sag. "
                        "The transition has no top/bottom layers and the direction of the "
                        "middle, with --transition-density")
    p.add_argument("--transition-density", type=float, default=None, metavar="PCT",
                   help="sparse infill density [%%] of the transition layers (default 60)")
    p.add_argument("--transition-pattern", default=None,
                   help="sparse infill pattern of the transition layers (default: the one of "
                        "the middle)")
    p.add_argument("--transition-bottom-layers", type=int, default=0, metavar="M",
                   help="M layers with the same density right over the bottom block, for "
                        "symmetry in thickness (default 0)")
    p.add_argument("--no-stl", action="store_true", help="do not write modifier STLs")
    p.add_argument("--no-png", action="store_true", help="do not write the PNG previews")
    p.add_argument("--no-png-details", action="store_true",
                   help="write only the clean PNG (region numbers), not the one with angle, "
                        "area, aspect ratio and ellipses (<prefix>_sections_details.png)")
    p.add_argument("--png-dpi", type=int, default=200, help="resolution of the PNG preview")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p.parse_args(argv)


def shell_mode(args) -> bool:
    """Modifiers only on the bottom and top layers (--bottom-layers / --top-layers)."""
    return args.bottom_layers is not None or args.top_layers is not None


def sparse_settings(args) -> dict:
    """Sparse infill density / pattern written into the modifiers. In the shell mode they
    go to the central modifier and only if asked for: otherwise the template's stay."""
    if args.inherit_infill:
        return {}
    density, pattern = args.infill_density, args.infill_pattern
    if shell_mode(args) and density is None and pattern is None:
        return {}
    out = infill_settings(100.0 if density is None else density, pattern or "rectilinear")
    if shell_mode(args):
        if density is None:
            out.pop("sparse_infill_density")
        if pattern is None:
            out.pop("sparse_infill_pattern")
    return out


def transition_sparse(args, sparse) -> dict:
    """Sparse infill density / pattern written into the transition modifiers: the density
    asked for (60 % by default) and the pattern of the transition, else the one of the middle
    (``sparse``), else the template's."""
    density = 60.0 if args.transition_density is None else args.transition_density
    out = infill_settings(density, args.transition_pattern or "rectilinear")
    if args.transition_pattern is None:
        if sparse.get("sparse_infill_pattern"):
            out["sparse_infill_pattern"] = sparse["sparse_infill_pattern"]
        else:
            out.pop("sparse_infill_pattern")
    return out


def check_args(args):
    """Reject impossible parameter values before doing any work."""
    problems = []
    wants_transition = (args.transition_layers or args.transition_bottom_layers
                        or args.transition_density is not None
                        or args.transition_pattern is not None)
    if args.transition_layers < 0 or args.transition_bottom_layers < 0:
        problems.append("--transition-layers and --transition-bottom-layers cannot be negative")
    if args.transition_density is not None and not 0 < args.transition_density <= 100:
        problems.append("--transition-density must be between 0 (excluded) and 100")
    if wants_transition and not shell_mode(args):
        problems.append("the --transition-* options only make sense with --bottom-layers and "
                        "--top-layers")
    elif (args.transition_density is not None or args.transition_pattern is not None) \
            and not (args.transition_layers or args.transition_bottom_layers):
        problems.append("--transition-density and --transition-pattern need "
                        "--transition-layers or --transition-bottom-layers")
    if (args.bottom_layers is None) != (args.top_layers is None):
        problems.append("--bottom-layers and --top-layers go together: give both")
    for flag, value in (("--bottom-layers", args.bottom_layers), ("--top-layers", args.top_layers)):
        if value is not None and value < 1:
            problems.append(f"{flag} must be at least 1")
    for flag, value in (("--layer-height", args.layer_height),
                        ("--first-layer-height", args.first_layer_height)):
        if value is not None and not value > 0:
            problems.append(f"{flag} must be greater than 0")
    if not shell_mode(args) and (args.layer_height is not None
                                 or args.first_layer_height is not None
                                 or args.central_modifier != "auto"
                                 or args.blocks_as != "infill" or args.block_wall_loops != 1):
        problems.append("--layer-height, --first-layer-height, --central-modifier, "
                        "--blocks-as and --block-wall-loops only make sense with "
                        "--bottom-layers and --top-layers")
    if args.block_wall_loops < 1:
        problems.append("--block-wall-loops must be at least 1")
    if args.template_3mf is not None and not args.template_3mf.is_file():
        problems.append(f"template file not found: {args.template_3mf}")
    if args.wall_loops is not None:
        if args.wall_loops < 1:
            problems.append("--wall-loops must be at least 1")
        if not args.export_3mf:
            problems.append("--wall-loops is written into the .3mf: add --export-3mf")
    if not args.max_area > 0:
        problems.append("--max-area must be greater than 0")
    if not args.max_ar >= 1:
        problems.append("--max-ar must be at least 1 (an aspect ratio is never below 1)")
    for flag, value in (("--min-width", args.min_width), ("--min-contact", args.min_contact),
                        ("--min-area", args.min_area), ("--margin-xy", args.margin_xy),
                        ("--margin-z", args.margin_z)):
        if value < 0:
            problems.append(f"{flag} cannot be negative")
    if args.max_depth < 1:
        problems.append("--max-depth must be at least 1")
    if problems:
        raise SystemExit("error: " + "; ".join(problems))


def load_checked(args):
    """Load the model and the footprint; turn every failure into a plain message.

    Returns (mesh, part, warnings): the warnings are about input that is valid but
    suspicious (wrong units, open mesh)."""
    path = args.model
    if not path.is_file():
        raise SystemExit(f"error: model file not found: {path}")
    try:
        mesh = load_mesh(path, step_tolerance=args.step_tolerance)
        part = extract_footprint(mesh, args.footprint)
    except ImportError as exc:
        raise SystemExit(f"error: {exc}")
    except (ValueError, OSError, IndexError) as exc:
        raise SystemExit(f"error: cannot use {path.name} as a model: {exc}")
    if part.is_empty or part.area < 1e-6:
        raise SystemExit(f"error: {path.name} has no footprint area in the XY plane (a "
                         "single wall or an empty mesh?)")
    z_min, z_max = float(mesh.bounds[0, 2]), float(mesh.bounds[1, 2])
    if z_max - z_min < 1e-3:
        raise SystemExit(f"error: {path.name} is flat (height {z_max - z_min:g} mm): it "
                         "cannot be printed or sectioned")
    warnings = []
    x0, y0, x1, y1 = part.bounds
    w, h = x1 - x0, y1 - y0
    if max(w, h) < 10:
        warnings.append(f"the part is only {w:.2f} x {h:.2f} mm: if the model is in inches or "
                        "metres, scale it to millimetres first (sectioning needs about 2 mm "
                        "per region at least)")
    elif max(w, h) > 1000:
        warnings.append(f"the part is {w:.0f} x {h:.0f} mm: the model may be in micrometres "
                        "or inches-to-mm twice; the build plate is only a few hundred mm")
    if path.suffix.lower() not in (".step", ".stp") and not mesh.is_watertight:
        warnings.append("the mesh is not watertight (holes or loose edges): the footprint "
                        "was computed anyway, but Bambu Studio may repair or reject the part")
    return mesh, part, warnings


def _template_number(template, key, default):
    try:
        return float(template.global_settings[key]) if template else default
    except (KeyError, TypeError, ValueError):
        return default


def make_shell_plan(args, mesh, part, z_min, z_max, warnings):
    """Blocks of the modifiers for --bottom-layers / --top-layers; adds to `warnings`."""
    template = read_template(args.template_3mf) if args.template_3mf else None
    lh = (args.layer_height if args.layer_height is not None
          else _template_number(template, "layer_height", 0.2))
    first = (args.first_layer_height if args.first_layer_height is not None
             else _template_number(template, "initial_layer_print_height", lh))
    try:
        plan = plan_shells(z_min, z_max, args.bottom_layers, args.top_layers, lh, first,
                           central=args.central_modifier != "no", style=args.blocks_as,
                           block_wall_loops=args.block_wall_loops,
                           transition_layers=args.transition_layers,
                           transition_bottom_layers=args.transition_bottom_layers)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}")
    if plan.central:
        dev = prismatic_deviation(mesh, part, plan.z_bottom, plan.z_top)
        if dev > 0.02 and args.central_modifier == "auto":
            plan.central = False
            warnings.append(
                f"the part is not a plain extrusion (slices in the middle differ from the "
                f"footprint by up to {dev:.0%}: steps or closed pockets): NO central modifier. "
                "It would have no top/bottom layers and the horizontal surfaces inside the "
                "part would get no solid layers. The middle keeps the global settings")
        elif dev > 0.02:
            warnings.append(
                f"the part is not a plain extrusion (slices in the middle differ from the "
                f"footprint by up to {dev:.0%}): the central modifier has no top/bottom "
                "layers, so horizontal surfaces inside the part (steps, closed pockets) get "
                "no solid layers. Use --central-modifier auto or no")
    if not plan.central and plan.has_transitions:
        warnings.append("the transition layers are cut out of the central modifier: there is "
                        "none (see above), so no transition is written")
        plan.drop_transitions()
    if not plan.central and template is not None and plan.style == "shells":
        g = template.global_settings
        for side, n in (("top", plan.top_layers), ("bottom", plan.bottom_layers)):
            layers = _template_number(template, f"{side}_shell_layers", 0)
            thick = _template_number(template, f"{side}_shell_thickness", 0)
            eff = int(max(layers, -(-thick // lh) if thick > 0 else 0))
            if eff > n:
                warnings.append(
                    f"without the central modifier the template's {side} shell ({eff} layers: "
                    f"{side}_shell_layers={g.get(side + '_shell_layers')}, {side}_shell_thickness="
                    f"{g.get(side + '_shell_thickness')} mm) is larger than the {n} layers of "
                    f"the {side} block: {eff - n} more layer(s) below it will be solid, printed "
                    "in the global direction. Use a central modifier or lower the template's value")
    return plan


def transition_spans(plan, wheres):
    """[(layers [first, last] 1-based, z0, z1)] of the transitions, in the order of `wheres`."""
    out = []
    for where in wheres:
        if where == "top":
            n = plan.n_layers - plan.top_layers
            out.append(([n - plan.transition_layers + 1, n], plan.z_ttop, plan.z_top))
        else:
            lo = plan.bottom_layers
            out.append(([lo + 1, lo + plan.transition_bottom_layers], plan.z_bottom, plan.z_tbot))
    return out


def run(args) -> dict:
    check_args(args)
    if args.export_3mf:  # fail early on a typo
        try:
            sparse_settings(args)
            if args.transition_layers or args.transition_bottom_layers:
                transition_sparse(args, {})
        except ValueError as exc:
            raise SystemExit(f"error: {exc}")
    mesh, part, input_warnings = load_checked(args)
    z_min, z_max = float(mesh.bounds[0, 2]), float(mesh.bounds[1, 2])
    plan = None
    if shell_mode(args):
        plan = make_shell_plan(args, mesh, part, z_min, z_max, input_warnings)
    for w in input_warnings:
        print("WARNING:", w)

    moments_check = None
    if args.raster_pixel > 0:
        vm, rm = polygon_moments(part), raster_moments(part, args.raster_pixel)
        moments_check = {
            "raster_pixel_mm": args.raster_pixel,
            "vector": {"area_mm2": round(vm.area, 3), "aspect_ratio": round(vm.aspect_ratio, 4),
                       "major_axis_deg": round(vm.major_axis_deg, 3)},
            "raster_cv2": {"area_mm2": round(rm.area, 3), "aspect_ratio": round(rm.aspect_ratio, 4),
                           "major_axis_deg": round(rm.major_axis_deg, 3)},
            "area_rel_diff": round(abs(rm.area - vm.area) / vm.area, 6),
            "ar_rel_diff": round(abs(rm.aspect_ratio - vm.aspect_ratio) / vm.aspect_ratio, 6),
        }

    try:
        result = section(part, args.max_area, args.max_ar, mode=args.mode,
                         min_area=args.min_area, max_depth=args.max_depth,
                         angles=tuple(args.angles), extra_angle=args.extra_angle,
                         min_width=args.min_width, min_contact=args.min_contact)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}")

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    prefix = args.prefix or args.model.stem

    mod_files = None
    central = None
    transitions = []
    if not args.no_stl or args.export_3mf:
        mod_files = write_modifier_stls(result, out, z_min, z_max, args.margin_xy,
                                        args.margin_z, prefix=f"{prefix}_modifier", shells=plan)
        if plan is not None and plan.central:
            central = write_central_stl(mod_files, out, plan, prefix=f"{prefix}_modifier")
            if plan.has_transitions:
                transitions = write_transition_stls(mod_files, out, plan,
                                                    prefix=f"{prefix}_modifier")

    params = {
        "mode": args.mode, "max_area_mm2": args.max_area, "max_ar": args.max_ar,
        "angles_deg": list(args.angles), "min_area_mm2": args.min_area,
        "min_width_mm": args.min_width, "min_contact_mm": args.min_contact,
        "extra_angles_deg": args.extra_angle or [],
        "max_depth": args.max_depth, "footprint_method": args.footprint,
        "margin_xy_mm": args.margin_xy, "margin_z_mm": args.margin_z,
        "shell_modifiers": plan.as_dict() if plan else None,
    }
    input_info = {
        "file": str(args.model), "n_triangles": int(len(mesh.faces)),
        "bounds_mm": [[round(float(v), 4) for v in row] for row in mesh.bounds],
        "z_range_mm": [round(z_min, 4), round(z_max, 4)],
    }
    report = build_report(result, params, input_info, mod_files, moments_check)
    report["warnings"] = list(input_warnings)
    if central:
        report["central_modifier"] = {"modifier_stl": central[0],
                                      "modifier_bbox": [round(v, 4) for v in central[1].bounds]}
    if transitions:
        sparse_t = transition_sparse(args, sparse_settings(args))
        report["transition_modifiers"] = [
            {"where": where, "modifier_stl": name, "layers": layers,
             "z_mm": [round(z0, 4), round(z1, 4)]}
            for (name, _, _, where), (layers, z0, z1) in zip(
                transitions, transition_spans(plan, [t[3] for t in transitions]))]
        report["parameters"]["transition"] = {
            "density_pct": float(sparse_t["sparse_infill_density"].rstrip("%")),
            "pattern": sparse_t.get("sparse_infill_pattern")}
    for entry, r in zip(report["regions"], result.regions):
        entry["plate_angle_deg"] = plate_angle(r.angle, args.plate_rotation)
    report["parameters"]["plate_rotation_deg"] = args.plate_rotation
    if mod_files:
        # Helps placing a modifier by hand (Bambu Studio "Add modifier -> Load"):
        # offset of each modifier's bounding-box centre from the part's one.
        part_c = mesh.bounds.mean(axis=0)
        for entry in report["regions"]:
            x0, y0, x1, y1 = entry["modifier_bbox"]
            c = [(x0 + x1) / 2, (y0 + y1) / 2, (z_min + z_max + args.margin_z) / 2]
            entry["modifier_center_offset_from_part_center_mm"] = [
                round(float(c[k] - part_c[k]), 4) for k in range(3)]
    write_json(report, out / f"{prefix}_sections.json")

    if args.export_3mf:
        report["bambu_3mf"] = export_project(args, mesh, result, mod_files, out, prefix,
                                             plan=plan, central=central,
                                             transitions=transitions)
        write_json(report, out / f"{prefix}_sections.json")

    if not args.no_png:
        title = (f"{args.model.name} — {len(result.regions)} regions  "
                 f"(mode={args.mode}, max area={args.max_area:g} mm², max AR={args.max_ar:g})")
        write_png(result, out / f"{prefix}_sections.png", title, mod_files, dpi=args.png_dpi)
        if not args.no_png_details:
            write_png(result, out / f"{prefix}_sections_details.png", title, mod_files,
                      dpi=args.png_dpi, details=True)
    return report


def plate_angle(angle: float, rotation: float) -> float:
    """Infill angle on the plate for an angle relative to the part (part rotated by `rotation`)."""
    return round((angle + rotation) % 180.0, 6)


def parse_settings(items) -> dict:
    settings = {}
    for item in items:
        if "=" not in item:
            raise SystemExit(f"--3mf-setting expects KEY=VALUE, got {item!r}")
        k, v = item.split("=", 1)
        settings[k.strip()] = v.strip()
    return settings


def export_project(args, mesh, result, mod_files, out, prefix, plan=None, central=None,
                   transitions=()) -> dict:
    try:
        sparse = sparse_settings(args)
        user = parse_settings(args.mod_settings)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}")
    template = read_template(args.template_3mf) if args.template_3mf else None
    theta = args.plate_rotation
    mid_base = _template_number(template, "infill_direction", 45.0)
    mid_dir = plate_angle(mid_base, theta)  # infill of the middle, on the plate
    trans_extra = None
    if plan is None:
        extra = {**sparse, **user}  # --3mf-setting wins
        block_extra, central_extra = extra, None
    else:
        # The middle has no direction of its own: it keeps the process's (45 deg on the
        # plate), which does not follow a part rotated on the plate. So it gets the
        # direction of the template plus the rotation, in the central modifier (and in the
        # object, for the middle when there is no central modifier).
        turn = {"infill_direction": f"{mid_dir:g}"} if theta else {}
        block_extra = {**plan.settings_for_blocks(), **user}
        central_extra = {**CENTRAL_SETTINGS, **sparse, **turn, **user}
        # transition layers: no top/bottom layers, the denser infill asked for, the same
        # direction as the middle (so the grid is continuous through them)
        trans_extra = ({**CENTRAL_SETTINGS, **transition_sparse(args, sparse), **turn, **user}
                       if transitions else None)
        extra = block_extra
    part_name = args.model.with_suffix(".stl").name
    volumes = [Volume(part_name, mesh, "normal_part")]
    for r, (name, _, mmesh) in zip(result.regions, mod_files):
        settings = {"infill_direction": f"{plate_angle(r.angle, theta):g}", **block_extra}
        volumes.append(Volume(name, mmesh, "modifier_part", settings))
    if central is not None:
        volumes.append(Volume(central[0], central[2], "modifier_part", central_extra))
    for name, _, tmesh, _where in transitions:
        volumes.append(Volume(name, tmesh, "modifier_part", trans_extra))
    path = out / f"{prefix}.3mf"
    object_settings = {"wall_loops": str(args.wall_loops)} if args.wall_loops is not None else {}
    if plan is not None and theta:
        object_settings["infill_direction"] = f"{mid_dir:g}"
    write_3mf(path, build_3mf(volumes, prefix, template, rotation_deg=theta,
                              object_settings=object_settings))
    place = placement(volumes, template, theta)
    if theta:
        print(f"3mf: part rotated by {theta:g} deg on the plate; infill_direction on the plate = "
              "angle relative to the part + rotation: " + ", ".join(
                  f"R{r.id} {r.angle:g}->{plate_angle(r.angle, theta):g}" for r in result.regions))
    fit = plate_fit_warning(volumes, template, theta)
    if fit:
        print("WARNING:", fit)
    n_tri = sum(len(v.mesh.faces) for v in volumes)
    print(f"3mf: 1 part + {len(volumes) - 1} modifiers, {n_tri} triangles -> {path}")
    if len(volumes) - 1 > 32 or n_tri > 300_000:
        print("WARNING: large project (many modifiers or triangles): Bambu Studio may "
              "take a long time to open it. Consider larger --max-area / --max-ar or a "
              "lighter mesh.")
    warning = None
    if plan is not None and theta:
        print(f"3mf: the infill of the middle turns with the part: infill_direction "
              f"{mid_base:g} -> {mid_dir:g} on the plate"
              + (" (central modifier and object)" if central is not None else " (object)"))
    if plan is not None:
        print_shell_summary(plan, central_extra, central is not None,
                            bridge=has_sparse_below_top(central_extra, template, central is not None))
        if transitions:
            print_transition_summary(plan, central_extra, trans_extra, template, transitions)
        if central is None and sparse:
            print("WARNING: --infill-density / --infill-pattern are ignored: there is no "
                  "central modifier, the middle of the part keeps the template's sparse infill")
    else:
        shells = (f"{template.global_settings.get('bottom_shell_layers', '?') if template else '?'} bottom / "
                  f"{template.global_settings.get('top_shell_layers', '?') if template else '?'} top")
        if "sparse_infill_density" in extra or "sparse_infill_pattern" in extra:
            print(f"3mf: sparse infill {extra.get('sparse_infill_density', 'from template')} "
                  f"{extra.get('sparse_infill_pattern', 'from template')} in every modifier; "
                  f"solid layers = {shells} (from the template), same 45/135 direction as the "
                  "sparse infill")
        else:
            print(f"3mf: sparse infill density and pattern inherited from the template; "
                  f"solid layers = {shells}")
        warning = pattern_warning(template, extra)
        if warning:
            print("WARNING:", warning)
    if args.wall_loops is not None:
        print(f"3mf: {args.wall_loops} wall loops (object setting, the same for the part and "
              "every modifier"
              + (f"; the template has {template.global_settings.get('wall_loops', '?')}"
                 if template else "") + ")")
        thin = wall_warning(mesh, args.wall_loops, template)
        if thin:
            print("WARNING:", thin)
    if template is None:
        print("NOTE: no --template-3mf given: the .3mf has no printer/filament/process "
              "settings, Bambu Studio will use the presets currently selected.")
    info = {"file": path.name, "template": str(args.template_3mf) if template else None,
            "modifier_settings": extra, "warning": warning, "placement": place}
    if plan is not None:
        info["central_modifier_settings"] = central_extra
        info["middle_infill_direction_deg"] = mid_dir
        if trans_extra:
            info["transition_modifier_settings"] = trans_extra
    if object_settings:
        info["object_settings"] = object_settings
    return info


def wall_warning(mesh, loops, template):
    """Warn when the walls leave almost no room for infill (and so for the sectioning)."""
    from infill_sectioning.footprint import extract_footprint

    part = extract_footprint(mesh, "projection")
    width = 2.0 * part.area / max(part.length, 1e-9)  # mean thickness of the footprint
    line = _template_number(template, "outer_wall_line_width", 0.42)
    inner = _template_number(template, "inner_wall_line_width", 0.45)
    walls = 2.0 * (line + (loops - 1) * inner)
    if walls >= 0.8 * width:
        return (f"{loops} wall loops take about {walls:.1f} mm of the {width:.1f} mm mean "
                "thickness of the part: almost no room is left for infill, so the sectioning "
                "has little or no effect")
    return None


def has_sparse_below_top(central_extra, template, has_central) -> bool:
    """True unless the infill under the top block is known to be 100 % (then there is no
    internal bridge)."""
    raw = (central_extra or {}).get("sparse_infill_density") if has_central else None
    if raw is None and template is not None:
        raw = template.global_settings.get("sparse_infill_density")
    try:
        return raw is None or float(str(raw).rstrip("%")) < 100
    except ValueError:
        return True


def print_shell_summary(plan, central_extra, has_central, bridge=True):
    n = plan.n_layers
    if plan.style == "infill":
        what = (f"each region modifier is an autonomous zone: 100% rectilinear infill in its "
                f"direction, {plan.block_wall_loops} wall(s), no top/bottom shell")
    else:
        what = (f"each region modifier has {plan.bottom_layers} bottom / {plan.top_layers} top "
                "solid layers (made by the shell logic, with the walls of the part)")
    print(f"3mf: modifiers only on the top and bottom layers (layer height "
          f"{plan.layer_height:g} mm, first layer {plan.first_layer_height:g} mm, {n} layers): "
          f"bottom block = layers 1-{plan.bottom_layers} (z {plan.z_min:g}..{plan.z_bottom:.3f}), "
          f"top block = layers {n - plan.top_layers + 1}-{n} (z {plan.z_top:.3f}..{plan.z_max:g}); "
          f"{what}")
    if has_central:
        sparse = ", ".join(f"{k.replace('sparse_infill_', '')} {v}" for k, v in central_extra.items()
                           if k.startswith("sparse_infill_")) or "the template's sparse infill"
        lo = plan.bottom_layers + plan.transition_bottom_layers + 1
        hi = n - plan.top_layers - plan.transition_layers
        print(f"3mf: central modifier z {plan.z_tbot:.3f}..{plan.z_ttop:.3f} "
              f"(layers {lo}-{hi}) with 0 top / 0 bottom "
              f"layers and {sparse}: one region, the infill is continuous. Slice with the same "
              "layer height or the blocks will not match the layers")
    else:
        print("3mf: no central modifier: the middle keeps the global settings")
    if plan.style == "infill":
        print("NOTE: the blocks have no top/bottom shell: the first and the last layers of the "
              "part are 100% rectilinear infill (no top-surface pattern, no ironing), and no "
              "bridge is generated over the sparse infill, so all the layers of the blocks "
              "alternate. The first block layer is printed over the gaps of the sparse infill "
              "without bridge flow or speed: the lower the density of the middle, the more "
              "the lines can sag there"
              + (" (here it rests on the denser transition layers)"
                 if plan.transition_layers else " (see --transition-layers)"))
    elif bridge:
        print(f"NOTE: with a sparse infill under it, the first of the {plan.top_layers} top "
              "layers is an internal bridge: Bambu Studio picks its direction from the infill "
              "lines below and gives neighbouring bridges the same angle, so it does NOT "
              f"alternate ({plan.top_layers - 1} of the {plan.top_layers} top layers do). Use "
              "one top layer more if you need that many alternating ones")


def _percent(value):
    try:
        return float(str(value).rstrip("%"))
    except (TypeError, ValueError):
        return None


def print_transition_summary(plan, central_extra, trans_extra, template, transitions):
    """What the transition layers are, and the gap between lines they are meant to close."""
    lw = _template_number(template, "sparse_infill_line_width", 0.45)
    tpl = template.global_settings if template else {}

    def settings(extra):
        pattern = extra.get("sparse_infill_pattern") or tpl.get("sparse_infill_pattern")
        density = _percent(extra.get("sparse_infill_density") or tpl.get("sparse_infill_density"))
        return pattern, density

    pat_t, den_t = settings(trans_extra)
    pat_c, den_c = settings(central_extra)
    where = []
    for (_n, _o, _m, w), (layers, z0, z1) in zip(transitions, transition_spans(
            plan, [t[3] for t in transitions])):
        where.append(f"{w} = layers {layers[0]}-{layers[1]} (z {z0:.3f}..{z1:.3f})")
    print(f"3mf: transition layers, 0 top / 0 bottom layers, {den_t:g}% "
          f"{pat_t or 'the template pattern'} and the direction of the middle: "
          + "; ".join(where))
    if den_t is not None and den_c is not None and den_t <= den_c:
        print(f"WARNING: the transition density ({den_t:g}%) is not higher than the one of the "
              f"middle ({den_c:g}%): the transition layers close no gap. Raise "
              "--transition-density")
    if plan.style == "shells":
        print("NOTE: with --blocks-as shells the first block layer is an internal bridge: the "
              "transition gives it the anchors, but its direction stays chosen by Bambu Studio")
    gaps = []
    for label, pat, den in (("middle", pat_c, den_c), ("transition", pat_t, den_t)):
        g = line_gap(pat, den, lw, plan.layer_height) if den else None
        if g:
            gaps.append(f"{label} {den:g}% {pat}: {g[1]:.2f} mm "
                        f"(lines every {g[0]:.2f} mm)")
    if gaps:
        print("NOTE: estimated gap between neighbouring lines of the sparse infill (multiline x "
              f"spacing / density - line width, spacing {extrusion_spacing(lw, plan.layer_height):.3f}"
              f" mm, from the Bambu Studio source): " + "; ".join(gaps) + ". The 100% lines of the "
              "first block layer span this gap: aim at about 2 mm or less (rule of thumb, "
              "not verified)")


def main(argv=None) -> int:
    args = parse_args(argv)
    report = run(args)
    s = report["summary"]
    print(f"{s['n_regions']} regions, all within thresholds: {s['all_within_thresholds']}")
    for r in report["regions"]:
        print(f"  R{r['id']:<2d} angle={r['infill_angle_deg']:>5g}°  "
              f"area={r['area_mm2']:9.2f} mm²  AR={r['aspect_ratio']:5.2f}  "
              f"bbox={r['bbox']}")
    extra = args.extra_angle or []
    if s["extra_angle_regions"]:
        used = sorted({r["infill_angle_deg"] for r in report["regions"] if r["extra_angle"]})
        print(f"NOTE: two angles are not enough for this shape: the extra angle(s) "
              f"{', '.join(f'{a:g}' for a in used)} deg are used only on "
              f"{len(s['extra_angle_regions'])} regions {s['extra_angle_regions']}; there "
              "neighbours differ by less than 90 deg")
    if s["adjacency_conflicts"]:
        n = len(s["adjacency_conflicts"])
        print(f"WARNING: {n} pairs of adjacent regions still have the same angle:",
              [c["regions"] for c in s["adjacency_conflicts"]])
        if not extra:
            print("  Two angles are not enough here (T-junctions): add --extra-angle 90 to "
                  "give a third angle to the fewest regions that need it.")
        elif len(extra) == 1:
            print("  Three angles are not enough for this shape (a region surrounded by an "
                  f"odd ring of neighbours needs four): add a fourth, e.g. --extra-angle "
                  f"{extra[0]:g} 0. Or raise --min-contact to ignore short contacts.")
        else:
            print("  Even four angles did not resolve it within the search limit: raise "
                  "--min-contact to ignore short contacts.")
    thin = [r["id"] for r in report["regions"] if r["stop_reason"] == "sliver"]
    if thin:
        print(f"NOTE: region(s) {thin} are thinner than --min-width ({args.min_width:g} mm): "
              "they hold no infill (walls only), so their angle has no effect. Flagged (!)")
    if report["parameters"]["mode"] == "nsplit":
        print("NOTE: nsplit is EXPERIMENTAL and is not the method of Shen et al.")
    print(f"output written to {args.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
