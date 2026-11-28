# -*- coding: utf-8 -*-
"""格子の基準（grid_basis）の試験。

    .venv\\Scripts\\python.exe -B tests\\test_grid_basis.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gridfinity_customizer.generator import generate_models, layout_cells  # noqa: E402
from gridfinity_customizer.model import GenerationSettings                 # noqa: E402


def units(wu, we, du, de, **kw) -> GenerationSettings:
    return GenerationSettings(name="t", dimension_input_mode="units_plus_mm",
                              width_units=wu, width_extra_mm=we,
                              depth_units=du, depth_extra_mm=de, **kw)


class GridBasisTest(unittest.TestCase):
    def test_whole_units_give_standard_cells(self):
        s = units(1, 0, 4, 0)
        cells, xs, ys = layout_cells(s)
        self.assertEqual([round(x.size, 6) for x in xs], [42.0])
        self.assertEqual([round(y.size, 6) for y in ys], [42.0] * 4)
        self.assertFalse(any(c.is_partial for c in cells))

    def test_parts_stay_inside_the_finished_outline(self):
        for args in ((1, 0, 4, 0), (2, 29, 4, 0), (1, 20, 1, 5)):
            s = units(*args)
            m = generate_models(s)
            for mesh in (m.container, m.baseplate):
                lo, hi = mesh.bounds
                self.assertAlmostEqual(hi[0] - lo[0], s.finished_width_mm, places=4)
                self.assertAlmostEqual(hi[1] - lo[1], s.finished_depth_mm, places=4)

    def test_partial_cell_is_measured_before_clearance(self):
        _, xs, _ = layout_cells(units(2, 29, 1, 0))
        self.assertEqual([round(x.size, 6) for x in xs], [42.0, 42.0, 29.0])

    def test_old_presets_keep_the_old_grid(self):
        old = GenerationSettings.from_dict({"width_mm": 168.0, "depth_mm": 42.0,
                                            "structure_profile": "lightweight",
                                            "base_frame_style": "lightweight"})
        self.assertEqual(old.grid_basis, "finished")
        _, xs, _ = layout_cells(old)
        self.assertAlmostEqual(xs[-1].size, 41.6, places=6)

    def test_robust_frame_always_uses_the_old_grid(self):
        s = units(1, 0, 4, 0, structure_profile="robust", base_frame_style="robust")
        self.assertEqual(s.effective_grid_basis, "finished")

    def test_foot_clears_the_inner_rail(self):
        # 脚の中段（37.2 mm角・R1.85）が、軽量ベースの内側レールの角に当たらないこと。
        from gridfinity_customizer.generator import _inner_rail_opening_radius, _rounded_ring_polygon
        from gridfinity_customizer.mesh_utils import rounded_rectangle
        s = units(2, 0, 2, 0)
        for cell in layout_cells(s)[0]:
            rail = _rounded_ring_polygon(cell, 2.66, 4.30, _inner_rail_opening_radius(s, cell))
            foot_middle = rounded_rectangle(cell.width - 4.8, cell.depth - 4.8, 1.85, cx=cell.x, cy=cell.y)
            self.assertLess(rail.intersection(foot_middle).area, 1e-6)
            self.assertGreater(rail.distance(foot_middle), 0.2)

    def test_preset_round_trip(self):
        s = units(1, 0, 4, 0)
        again = GenerationSettings.from_dict(s.to_dict())
        self.assertEqual(again.grid_basis, "requested")


if __name__ == "__main__":
    unittest.main()
