"""Transition layers: denser layers between the blocks and the middle.

The first layer of a block is a 100 % infill printed over the gaps of the sparse infill; at
20 % grid the gap between lines is 3.6 mm, too wide to bridge. The transition layers close it.
"""

import json

import pytest
import trimesh
from shapely.geometry import box

import section_infill
from infill_sectioning.gui_model import FormState
from infill_sectioning.shells import (extrusion_spacing, layer_of_modifier, line_gap,
                                      plan_shells)
from test_shells import REF, parts_of, run_cli


# ---------------------------------------------------------------------------- plan
@pytest.mark.parametrize("height,lh,first,nb,nt,tb,tt", [
    (10.0, 0.2, 0.2, 2, 2, 1, 3), (10.0, 0.2, 0.3, 3, 2, 0, 4), (30.0, 0.2, 0.2, 6, 6, 2, 5),
    (4.07, 0.2, 0.2, 1, 1, 1, 1), (12.345, 0.12, 0.2, 3, 4, 2, 6)])
def test_every_layer_goes_to_the_intended_modifier(height, lh, first, nb, nt, tb, tt):
    """Blocks, transitions and middle must tile the layers: nothing twice, nothing lost."""
    plan = plan_shells(0.0, height, nb, nt, lh, first, transition_layers=tt,
                       transition_bottom_layers=tb)
    n = plan.n_layers
    margin_z = 1.0
    bottom = layer_of_modifier(plan, plan.z_min, plan.z_bottom)
    tr_bottom = layer_of_modifier(plan, plan.z_bottom, plan.z_tbot)
    centre = layer_of_modifier(plan, plan.z_tbot, plan.z_ttop)
    tr_top = layer_of_modifier(plan, plan.z_ttop, plan.z_top)
    top = layer_of_modifier(plan, plan.z_top, plan.z_max + margin_z)
    assert bottom == list(range(1, nb + 1))
    assert tr_bottom == list(range(nb + 1, nb + tb + 1))
    assert tr_top == list(range(n - nt - tt + 1, n - nt + 1))
    assert top == list(range(n - nt + 1, n + 1))
    assert centre == list(range(nb + tb + 1, n - nt - tt + 1))
    assert len(centre) == plan.central_layers >= 1
    assert sorted(bottom + tr_bottom + centre + tr_top + top) == list(range(1, n + 1))


def test_without_transitions_nothing_moves():
    plan = plan_shells(0.0, 10.0, 3, 5, 0.2)
    assert (plan.transition_layers, plan.transition_bottom_layers) == (0, 0)
    assert (plan.z_tbot, plan.z_ttop) == (plan.z_bottom, plan.z_top)
    assert not plan.has_transitions and plan.central_layers == 42
    d = plan.as_dict()
    assert d["central_z_mm"] == pytest.approx([plan.z_bottom, plan.z_top], abs=1e-6)
    assert d["transition_layers"] == 0


def test_the_middle_needs_at_least_one_layer():
    with pytest.raises(ValueError, match="no layer for the middle"):
        plan_shells(0.0, 2.0, 2, 2, 0.2, transition_layers=6)   # 10 layers, 2 + 2 + 6
    with pytest.raises(ValueError, match="cannot be negative"):
        plan_shells(0.0, 10.0, 2, 2, 0.2, transition_layers=-1)
    plan = plan_shells(0.0, 2.0, 2, 2, 0.2, transition_layers=5)   # leaves exactly 1
    assert plan.central_layers == 1


def test_drop_transitions():
    plan = plan_shells(0.0, 10.0, 2, 2, 0.2, transition_layers=3, transition_bottom_layers=1)
    plan.drop_transitions()
    assert not plan.has_transitions and (plan.z_tbot, plan.z_ttop) == (plan.z_bottom, plan.z_top)


def test_gap_between_the_lines():
    """multiline x spacing / density (Bambu Studio, FillRectilinear::fill_surface_by_multilines);
    checked against two G-codes: 60 % grid -> 1.36 mm, 20 % grid -> 4.07 mm."""
    assert extrusion_spacing(0.45, 0.2) == pytest.approx(0.4071, abs=1e-4)
    period, gap = line_gap("grid", 20, 0.45, 0.2)
    assert (period, gap) == pytest.approx((4.07, 3.62), abs=0.01)
    assert line_gap("grid", 60, 0.45, 0.2) == pytest.approx((1.357, 0.907), abs=0.01)
    assert line_gap("zig-zag", 20, 0.45, 0.2)[0] == pytest.approx(2.04, abs=0.01)
    assert line_gap("gyroid", 20, 0.45, 0.2) is None
    assert line_gap("grid", 0, 0.45, 0.2) is None


# ----------------------------------------------------------------------------- CLI
def classify(out, name="bar"):
    parts = parts_of(out / f"{name}.3mf")
    mods = {n: v for n, v in parts.items() if v[0] == "modifier_part"}
    pick = lambda tag: {n: v[1] for n, v in mods.items() if n.endswith(tag)}  # noqa: E731
    central, top, bottom = pick("_central.stl"), pick("_transition_top.stl"), \
        pick("_transition_bottom.stl")
    regions = {n: v[1] for n, v in mods.items()
               if not (n.endswith("_central.stl") or "_transition_" in n)}
    return regions, central, top, bottom


def z_bodies(path):
    m = trimesh.load(path)
    return m, sorted((round(b.bounds[0, 2], 3), round(b.bounds[1, 2], 3))
                     for b in m.split(only_watertight=False))


def test_the_default_writes_no_transition(tmp_path):
    out, rep = run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2")
    regions, central, top, bottom = classify(out)
    assert len(regions) == 4 and len(central) == 1 and not top and not bottom
    assert not list(out.glob("*transition*"))
    assert "transition_modifiers" not in rep and "transition" not in rep["parameters"]
    assert "transition_modifier_settings" not in rep["bambu_3mf"]


def test_transition_modifiers(tmp_path, capsys):
    out, rep = run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2",
                       "--transition-layers", "3", "--transition-bottom-layers", "1",
                       "--infill-density", "20", "--infill-pattern", "grid")
    regions, central, top, bottom = classify(out)
    assert len(regions) == 4 and len(central) == len(top) == len(bottom) == 1
    (c,), (t,), (b,) = central.values(), top.values(), bottom.values()
    for st in (t, b):    # no solid layers, the denser grid, the pattern of the middle
        assert (st["top_shell_layers"], st["bottom_shell_layers"]) == ("0", "0")
        assert (st["top_shell_thickness"], st["bottom_shell_thickness"]) == ("0", "0")
        assert st["sparse_infill_density"] == "60%" and st["sparse_infill_pattern"] == "grid"
        assert "infill_direction" not in st and "wall_loops" not in st
    assert c["sparse_infill_density"] == "20%"
    # geometry: the middle ends where the transitions start; everything closed
    _, z = z_bodies(out / "bar_modifier_central.stl")
    assert z == [(0.6, 9.0)]
    m, z = z_bodies(out / "bar_modifier_transition_top.stl")
    assert z == [(9.0, 9.6)] and m.is_watertight
    m, z = z_bodies(out / "bar_modifier_transition_bottom.stl")
    assert z == [(0.4, 0.6)] and m.is_watertight
    # the blocks are untouched
    for f in sorted(out.glob("bar_modifier_0*.stl")):
        _, z = z_bodies(f)
        assert z == [(0.0, 0.4), (9.6, 11.0)]
    # report
    sh = rep["parameters"]["shell_modifiers"]
    assert (sh["transition_layers"], sh["transition_bottom_layers"]) == (3, 1)
    assert sh["central_z_mm"] == [0.6, 9.0] and sh["central_layers"] == 42   # 50 - 2 - 2 - 1 - 3
    assert sh["transition_top_z_mm"] == [9.0, 9.6] and sh["transition_bottom_z_mm"] == [0.4, 0.6]
    assert rep["parameters"]["transition"] == {"density_pct": 60.0, "pattern": "grid"}
    tm = {e["where"]: e for e in rep["transition_modifiers"]}
    assert tm["top"]["layers"] == [46, 48] and tm["top"]["z_mm"] == [9.0, 9.6]
    assert tm["bottom"]["layers"] == [3, 3] and tm["bottom"]["modifier_stl"].endswith("bottom.stl")
    assert rep["bambu_3mf"]["transition_modifier_settings"]["sparse_infill_density"] == "60%"
    text = capsys.readouterr().out
    assert "transition layers, 0 top / 0 bottom layers, 60% grid" in text
    assert "top = layers 46-48 (z 9.000..9.600)" in text and "bottom = layers 3-3" in text
    assert "central modifier z 0.600..9.000 (layers 4-45)" in text
    assert "middle 20% grid: 3.62 mm" in text and "transition 60% grid: 0.91 mm" in text
    assert "(here it rests on the denser transition layers)" in text


def test_top_transition_only(tmp_path):
    out, _ = run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2",
                     "--transition-layers", "2")
    _, central, top, bottom = classify(out)
    assert len(central) == 1 and len(top) == 1 and not bottom
    _, z = z_bodies(out / "bar_modifier_central.stl")
    assert z == [(0.4, 9.2)]          # the middle starts at the bottom block


def test_bottom_transition_only(tmp_path):
    out, rep = run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2",
                       "--transition-bottom-layers", "2", "--transition-density", "40")
    _, central, top, bottom = classify(out)
    assert len(central) == 1 and not top and len(bottom) == 1
    assert rep["parameters"]["transition"]["density_pct"] == 40.0
    assert next(iter(bottom.values()))["sparse_infill_density"] == "40%"


def test_the_transition_turns_with_the_part_and_has_its_own_options(tmp_path):
    out, rep = run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2",
                       "--transition-layers", "2", "--transition-density", "50",
                       "--transition-pattern", "rectilinear", "--plate-rotation", "42.4",
                       "--infill-density", "20", "--infill-pattern", "grid")
    _, central, top, _ = classify(out)
    (t,), (c,) = top.values(), central.values()
    assert t["infill_direction"] == c["infill_direction"] == "87.4"   # 45 + 42.4, as the middle
    assert t["sparse_infill_density"] == "50%" and t["sparse_infill_pattern"] == "zig-zag"
    assert c["sparse_infill_pattern"] == "grid"
    assert rep["parameters"]["transition"]["pattern"] == "zig-zag"


def test_without_a_pattern_the_transition_inherits_the_templates(tmp_path):
    out, _ = run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2",
                     "--transition-layers", "2")
    _, _, top, _ = classify(out)
    st = next(iter(top.values()))
    assert st["sparse_infill_density"] == "60%" and "sparse_infill_pattern" not in st


def test_user_settings_win_in_the_transition(tmp_path):
    out, _ = run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2",
                     "--transition-layers", "2", "--3mf-setting", "sparse_infill_density=35%")
    _, central, top, _ = classify(out)
    assert next(iter(top.values()))["sparse_infill_density"] == "35%"
    assert next(iter(central.values()))["sparse_infill_density"] == "35%"


def test_a_density_that_does_not_close_the_gap_is_reported(tmp_path, capsys):
    run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2", "--transition-layers", "2",
            "--transition-density", "20", "--infill-density", "20", "--infill-pattern", "grid")
    text = capsys.readouterr().out
    assert "WARNING: the transition density (20%) is not higher than the one of the middle (20%)" \
        in text
    run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2", "--transition-layers", "2",
            "--infill-density", "20", "--infill-pattern", "grid", name="ok")
    assert "is not higher" not in capsys.readouterr().out


def test_gap_note_skips_patterns_without_straight_families(tmp_path, capsys):
    run_cli(tmp_path, "--bottom-layers", "2", "--top-layers", "2", "--transition-layers", "2",
            "--infill-density", "20", "--infill-pattern", "gyroid")
    text = capsys.readouterr().out
    assert "estimated gap" not in text and "transition layers, 0 top" in text


def test_a_part_with_a_step_gets_no_transition(tmp_path, capsys):
    up = trimesh.creation.extrude_polygon(box(0, 0, 100, 20), height=4)
    up.apply_translation([0, 0, 6])
    trimesh.util.concatenate([trimesh.creation.extrude_polygon(box(0, 0, 100, 40), height=6),
                              up]).export(tmp_path / "step.stl")
    out = tmp_path / "o"
    section_infill.main([str(tmp_path / "step.stl"), "--out-dir", str(out), "--export-3mf",
                         "--template-3mf", str(REF), "--no-png", "--bottom-layers", "2",
                         "--top-layers", "2", "--transition-layers", "2"])
    text = capsys.readouterr().out
    assert "NO central modifier" in text
    assert "no transition is written" in text
    assert not list(out.glob("*transition*"))
    assert not any("_transition_" in n for n in parts_of(out / "step.3mf"))


def test_option_errors(tmp_path):
    trimesh.creation.extrude_polygon(box(0, 0, 100, 20), height=10).export(tmp_path / "b.stl")

    def fails(*flags, text):
        with pytest.raises(SystemExit) as exc:
            section_infill.main([str(tmp_path / "b.stl"), "--out-dir", str(tmp_path / "o"),
                                 "--no-png", *flags])
        assert text in str(exc.value)

    shell = ["--bottom-layers", "2", "--top-layers", "2"]
    fails("--transition-layers", "2", text="only make sense with --bottom-layers")
    fails("--transition-density", "50", text="only make sense with --bottom-layers")
    fails(*shell, "--transition-density", "50", text="need --transition-layers")
    fails(*shell, "--transition-pattern", "grid", text="need --transition-layers")
    fails(*shell, "--transition-layers", "2", "--transition-density", "0",
          text="--transition-density must be between 0 (excluded) and 100")
    fails(*shell, "--transition-layers", "2", "--transition-density", "101",
          text="--transition-density must be between")
    fails(*shell, "--transition-layers", "-1", text="cannot be negative")
    fails(*shell, "--transition-layers", "46", text="no layer for the middle")
    fails(*shell, "--transition-layers", "2", "--transition-pattern", "nonsense",
          "--export-3mf", text="unknown infill pattern")


# -------------------------------------------------------------------------------- GUI
def test_form_state_transition():
    s = FormState(model="p.stl", use_shell_modifiers=True, transition_layers="3",
                  transition_density="50", transition_pattern="grid",
                  transition_bottom_layers="1")
    argv = s.to_argv()
    assert argv[argv.index("--transition-layers") + 1] == "3"
    assert argv[argv.index("--transition-bottom-layers") + 1] == "1"
    assert argv[argv.index("--transition-density") + 1] == "50"
    assert argv[argv.index("--transition-pattern") + 1] == "grid"
    assert s.validate(check_files=False) == []
    args = section_infill.parse_args(argv)
    assert (args.transition_layers, args.transition_bottom_layers) == (3, 1)
    assert (args.transition_density, args.transition_pattern) == (50.0, "grid")
    # defaults: nothing is sent
    d = FormState(model="p.stl", use_shell_modifiers=True).to_argv()
    assert not any(a.startswith("--transition") for a in d)
    only = FormState(model="p.stl", use_shell_modifiers=True, transition_layers="2").to_argv()
    assert "--transition-layers" in only and "--transition-density" not in only
    # not sent without the shell mode, without the .3mf, or for the preview
    assert "--transition-layers" not in FormState(model="p.stl", transition_layers="2").to_argv()
    assert "--transition-layers" not in FormState(
        model="p.stl", use_shell_modifiers=True, transition_layers="2",
        export_3mf=False).to_argv()
    assert "--transition-layers" not in s.to_argv(preview_dir="/tmp/x")


def test_form_state_transition_validation():
    bad = FormState(model="p.stl", use_shell_modifiers=True, transition_layers="-1",
                    transition_bottom_layers="x").validate(check_files=False)
    assert any("Transition layers (top): must be at least 0" in m for m in bad)
    assert any("Transition layers (bottom)" in m and "not a number" in m for m in bad)
    bad = FormState(model="p.stl", use_shell_modifiers=True, transition_layers="2",
                    transition_density="0", transition_pattern="foo").validate(check_files=False)
    assert any("Transition density: must be greater than 0" in m for m in bad)
    assert any("Transition pattern" in m for m in bad)
    # density and pattern are not checked while there are no transition layers
    assert FormState(model="p.stl", use_shell_modifiers=True, transition_density="x",
                     transition_pattern="foo").validate(check_files=False) == []
    s = FormState(use_shell_modifiers=True, transition_layers="3", transition_density="45")
    assert FormState.from_dict(s.to_dict()) == s
    assert json.loads(json.dumps(s.to_dict()))["transition_layers"] == "3"
