"""Form state of the graphical interface, and its translation into the command line.

No tkinter here: the window (section_infill_gui.py) only edits a FormState, so that
everything that decides *what is run* can be tested without a display. The command
line built here is exactly what section_infill.py receives, and it is shown in the
window so that a run can be repeated (and documented) from the terminal.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .bambu3mf import pattern_key

MODES = ("bisect", "nsplit")
FOOTPRINTS = ("projection", "section")
CENTRAL_CHOICES = ("auto", "yes", "no")
BLOCK_STYLES = ("infill", "shells")


@dataclass
class FormState:
    # input / output
    model: str = ""
    out_dir: str = "output"
    prefix: str = ""
    write_stl: bool = True
    write_png: bool = True
    write_png_details: bool = True   # second PNG: angle, area, aspect ratio, ellipses
    export_3mf: bool = True
    # sectioning
    max_area: str = "900"
    max_ar: str = "2"
    angle1: str = "45"
    angle2: str = "135"
    use_extra_angle: bool = False
    extra_angle: str = "90"
    use_extra_angle2: bool = False   # fourth angle, only meaningful with the third
    extra_angle2: str = "0"
    min_contact: str = "1"
    mode: str = "bisect"
    footprint: str = "projection"
    min_area: str = "1"
    min_width: str = "2"
    max_depth: str = "12"
    margin_xy: str = "2"
    margin_z: str = "1"
    # Bambu Studio project
    template: str = ""
    set_infill: bool = True        # write density + pattern in every modifier
    density: str = "100"
    pattern: str = "rectilinear"
    use_rotation: bool = False
    rotation: str = "0"
    wall_loops: str = ""           # empty: the template's
    # modifiers only on the bottom / top layers (the middle keeps a continuous infill)
    use_shell_modifiers: bool = False
    bottom_layers: str = "3"
    top_layers: str = "5"
    layer_height: str = ""         # empty: from the template, else 0.2
    first_layer_height: str = ""   # empty: from the template, else the layer height
    central_modifier: str = "auto"
    blocks_as: str = "infill"      # how the region modifiers make their layers
    block_wall_loops: str = "1"
    # denser layers under the top block (and over the bottom one): the lines of the first
    # block layer must not span the wide gaps of a low density
    transition_layers: str = "0"
    transition_density: str = "60"
    transition_pattern: str = ""   # empty: the pattern of the middle
    transition_bottom_layers: str = "0"
    extra_settings: str = ""       # one KEY=VALUE per line
    # advanced
    step_tolerance: str = "0.05"
    raster_pixel: str = "0.1"
    png_dpi: str = "200"

    # ---- presets -------------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "FormState":
        """Fields of a preset; unknown keys and values of the wrong type are ignored."""
        defaults = cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items()
                      if k in known and isinstance(v, type(getattr(defaults, k)))})

    def save(self, path: str | Path):
        Path(path).write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
                              encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "FormState":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    # ---- numbers ---------------------------------------------------------
    @staticmethod
    def num(text: str) -> float:
        """float() that accepts the decimal comma."""
        return float(text.strip().replace(",", "."))

    @staticmethod
    def _txt(text: str) -> str:
        """Number as typed, with the decimal point, for the command line."""
        return text.strip().replace(",", ".")

    def extra_setting_lines(self) -> list[str]:
        return [ln.strip() for ln in self.extra_settings.splitlines()
                if ln.strip() and not ln.strip().startswith("#")]

    # ---- validation ------------------------------------------------------
    def validate(self, check_files: bool = True) -> list[str]:
        """Human readable problems; empty list if the form is fine."""
        err = []

        def number(label, text, lo=None, hi=None, lo_open=False, integer=False):
            try:
                v = self.num(text)
            except ValueError:
                err.append(f"{label}: \"{text}\" is not a number")
                return None
            if not math.isfinite(v):
                err.append(f"{label}: not a valid value")
                return None
            if integer and v != int(v):
                err.append(f"{label}: must be a whole number")
            if lo is not None and (v <= lo if lo_open else v < lo):
                err.append(f"{label}: must be {'greater than' if lo_open else 'at least'} {lo:g}")
            if hi is not None and v > hi:
                err.append(f"{label}: at most {hi:g}")
            return v

        if not self.model.strip():
            err.append("Model: choose the STL or STEP file")
        elif check_files and not Path(self.model).is_file():
            err.append(f"Model: the file does not exist ({self.model})")
        if not self.out_dir.strip():
            err.append("Output folder: it is empty")
        number("Maximum area", self.max_area, 0, lo_open=True)
        number("Maximum aspect ratio", self.max_ar, 1)
        a1 = number("Angle 1", self.angle1)
        a2 = number("Angle 2", self.angle2)
        if a1 is not None and a2 is not None and abs(((a1 - a2 + 90) % 180) - 90) < 1e-6:
            err.append("Angle 1 and angle 2 coincide (angles are taken modulo 180 degrees)")
        taken = [("angle 1", a1), ("angle 2", a2)]
        for use, label, text in ((self.use_extra_angle, "Third angle", self.extra_angle),
                                 (self.use_extra_angle and self.use_extra_angle2,
                                  "Fourth angle", self.extra_angle2)):
            if not use:
                continue
            e = number(label, text)
            if e is None:
                continue
            for name, a in taken:
                if a is not None and abs(((e - a + 90) % 180) - 90) < 1e-6:
                    err.append(f"{label}: coincides with {name}")
            taken.append((label.lower(), e))
        number("Minimum shared edge", self.min_contact, 0)
        number("Minimum area", self.min_area, 0)
        number("Minimum region width", self.min_width, 0)
        number("Maximum depth", self.max_depth, 1, integer=True)
        number("Modifier margin XY", self.margin_xy, 0)
        number("Modifier margin Z", self.margin_z, 0)
        number("STEP tolerance", self.step_tolerance, 0, lo_open=True)
        number("Raster check pixel", self.raster_pixel, 0)
        number("PNG resolution", self.png_dpi, 20, integer=True)
        if self.mode not in MODES:
            err.append(f"Mode: \"{self.mode}\" is not valid")
        if self.footprint not in FOOTPRINTS:
            err.append(f"Footprint: \"{self.footprint}\" is not valid")

        if self.export_3mf:
            if self.template.strip() and check_files and not Path(self.template).is_file():
                err.append(f"Template: the file does not exist ({self.template})")
            if self.set_infill:
                number("Sparse infill density", self.density, 0, 100)
                try:
                    pattern_key(self.pattern)
                except ValueError as exc:
                    err.append(f"Pattern: {exc}")
            if self.use_rotation:
                number("Rotation on the plate", self.rotation)
        if self.export_3mf and self.wall_loops.strip():
            number("Wall loops", self.wall_loops, 1, integer=True)
        if self.export_3mf and self.use_shell_modifiers:
            number("Bottom layers", self.bottom_layers, 1, integer=True)
            number("Top layers", self.top_layers, 1, integer=True)
            if self.layer_height.strip():
                number("Layer height", self.layer_height, 0, lo_open=True)
            if self.first_layer_height.strip():
                number("First layer height", self.first_layer_height, 0, lo_open=True)
            if self.central_modifier not in CENTRAL_CHOICES:
                err.append(f"Central modifier: \"{self.central_modifier}\" is not valid")
            if self.blocks_as not in BLOCK_STYLES:
                err.append(f"Blocks as: \"{self.blocks_as}\" is not valid")
            number("Walls of the blocks", self.block_wall_loops, 1, integer=True)
            tl = number("Transition layers (top)", self.transition_layers, 0, integer=True)
            tb = number("Transition layers (bottom)", self.transition_bottom_layers, 0,
                        integer=True)
            if (tl or 0) > 0 or (tb or 0) > 0:
                number("Transition density", self.transition_density, 0, 100, lo_open=True)
                if self.transition_pattern.strip():
                    try:
                        pattern_key(self.transition_pattern)
                    except ValueError as exc:
                        err.append(f"Transition pattern: {exc}")
        if self.export_3mf:
            for ln in self.extra_setting_lines():
                if "=" not in ln or not ln.split("=", 1)[0].strip():
                    err.append(f"Extra settings: \"{ln}\" is not in the form KEY=VALUE")
        return err

    # ---- command line ------------------------------------------------------
    def to_argv(self, preview_dir: str | Path | None = None) -> list[str]:
        """Arguments for section_infill.main(). With preview_dir: only the sectioning and a
        small PNG in that folder (no STL, no .3mf), to look at the regions."""
        t = self._txt
        argv = [self.model.strip(), "--out-dir",
                str(preview_dir) if preview_dir else self.out_dir.strip()]
        if self.prefix.strip():
            argv += ["--prefix", self.prefix.strip()]
        argv += ["--max-area", t(self.max_area), "--max-ar", t(self.max_ar),
                 "--angles", t(self.angle1), t(self.angle2)]
        if self.use_extra_angle:
            argv += ["--extra-angle", t(self.extra_angle)]
            if self.use_extra_angle2:
                argv.append(t(self.extra_angle2))
        defaults = FormState()
        for flag, name in (("--mode", "mode"), ("--footprint", "footprint"),
                           ("--min-area", "min_area"), ("--min-width", "min_width"),
                           ("--min-contact", "min_contact"),
                           ("--max-depth", "max_depth"),
                           ("--margin-xy", "margin_xy"), ("--margin-z", "margin_z"),
                           ("--step-tolerance", "step_tolerance"),
                           ("--raster-pixel", "raster_pixel")):
            if t(getattr(self, name)) != t(getattr(defaults, name)):
                argv += [flag, t(getattr(self, name))]
        if preview_dir:
            return argv + ["--no-stl", "--no-png-details", "--png-dpi", "110"]
        if t(self.png_dpi) != t(defaults.png_dpi):
            argv += ["--png-dpi", t(self.png_dpi)]
        if not self.write_png:
            argv.append("--no-png")
        elif not self.write_png_details:
            argv.append("--no-png-details")
        if not self.write_stl and not self.export_3mf:
            argv.append("--no-stl")
        if self.export_3mf:
            argv.append("--export-3mf")
            if self.template.strip():
                argv += ["--template-3mf", self.template.strip()]
            if self.use_rotation and self.num(self.rotation) != 0:
                argv += ["--plate-rotation", t(self.rotation)]
            if self.wall_loops.strip():
                argv += ["--wall-loops", t(self.wall_loops)]
            if self.use_shell_modifiers:
                argv += ["--bottom-layers", t(self.bottom_layers),
                         "--top-layers", t(self.top_layers)]
                if self.layer_height.strip():
                    argv += ["--layer-height", t(self.layer_height)]
                if self.first_layer_height.strip():
                    argv += ["--first-layer-height", t(self.first_layer_height)]
                if self.central_modifier != "auto":
                    argv += ["--central-modifier", self.central_modifier]
                if self.blocks_as != "infill":
                    argv += ["--blocks-as", self.blocks_as]
                if t(self.block_wall_loops) != "1":
                    argv += ["--block-wall-loops", t(self.block_wall_loops)]
                tl, tb = t(self.transition_layers), t(self.transition_bottom_layers)
                if float(tl) > 0 or float(tb) > 0:
                    if float(tl) > 0:
                        argv += ["--transition-layers", tl]
                    if float(tb) > 0:
                        argv += ["--transition-bottom-layers", tb]
                    if t(self.transition_density) != "60":
                        argv += ["--transition-density", t(self.transition_density)]
                    if self.transition_pattern.strip():
                        argv += ["--transition-pattern", self.transition_pattern.strip()]
            if self.set_infill:
                argv += ["--infill-density", t(self.density), "--infill-pattern", self.pattern]
            else:
                argv.append("--inherit-infill")
            for ln in self.extra_setting_lines():
                argv += ["--3mf-setting", ln]
        return argv

    def command(self) -> str:
        """The same run as a terminal command (paths with spaces in double quotes)."""
        def q(a: str) -> str:
            return f'"{a}"' if re.search(r"""[\s'"&;()]""", a) else a
        return "python section_infill.py " + " ".join(q(a) for a in self.to_argv())
