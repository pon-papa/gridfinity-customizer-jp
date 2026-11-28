# -*- coding: utf-8 -*-
"""フタ（スリットなし／スリット付き）の試験。

    .venv\\Scripts\\python.exe -B tests\\test_lid.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gridfinity_customizer.exporters import export_all                    # noqa: E402
from gridfinity_customizer.generator import generate_models               # noqa: E402
from gridfinity_customizer.lid import generate_lid, lid_dimensions        # noqa: E402
from gridfinity_customizer.mesh_utils import face_component_count         # noqa: E402
from gridfinity_customizer.model import GenerationSettings, WallSettings  # noqa: E402

# The slit lid drawn in Fusion for the 42 x 168 mm box (wall 1.9, R4,
# clearance 0.15, rib 4 mm, 0.5 mm fillets) has this volume.
FUSION_SLIT_LID_MM3 = 15527.5


def fusion_box(**kw) -> GenerationSettings:
    return GenerationSettings(name="t", width_mm=42.0, depth_mm=168.0, clearance_total_mm=0.0,
                              lid_mode="both", **kw)


def section_extent(mesh, z: float) -> tuple[float, float]:
    """X/Y size of the outermost outline at height z.

    Uses trimesh.intersections.mesh_plane, which needs no SciPy / NetworkX
    (the app leaves them out).  Any inner contour (the rib, the slit) lies
    inside, so the size is that of the outer one.
    """
    segments = trimesh.intersections.mesh_plane(mesh, [0, 0, 1], [0, 0, z])
    pts = segments.reshape(-1, 3)
    return float(np.ptp(pts[:, 0])), float(np.ptp(pts[:, 1]))


class LidTest(unittest.TestCase):
    def test_matches_the_fusion_lid(self):
        s = fusion_box()
        lid, dims = generate_lid(s, with_slit=True)
        self.assertTrue(lid.is_watertight)
        self.assertEqual(face_component_count(lid), 2)             # plate + rib
        np.testing.assert_allclose(lid.extents, [42.0, 168.0, 5.9], atol=1e-6)
        self.assertEqual((dims["rib_outer_w"], dims["rib_outer_d"]), (37.9, 163.9))
        self.assertEqual((dims["slit_w"], dims["slit_d"]), (5.0, 84.0))
        # The rib overlaps the plate by 0.02 mm; take that out before comparing.
        d = lid_dimensions(s, True)
        overlap = 0.02 * ((d.rib_outer_w * d.rib_outer_d) - (d.rib_inner_w - 1) * (d.rib_inner_d - 1))
        self.assertAlmostEqual((lid.volume - overlap) / FUSION_SLIT_LID_MM3, 1.0, delta=0.002)

    def test_fillet_rule(self):
        s = fusion_box()
        for slit in (False, True):
            lid, _ = generate_lid(s, with_slit=slit)
            # Top face (on the bed): rounded, so the outline is 2 x 0.5 mm smaller.
            w, d = section_extent(lid, 0.001)
            self.assertAlmostEqual(w, 41.0, delta=0.01)
            # Underside of the plate meets the box wall: kept sharp, full size.
            w, d = section_extent(lid, 1.9 - 0.001)
            self.assertAlmostEqual(w, 42.0, delta=1e-3)
            self.assertAlmostEqual(d, 168.0, delta=1e-3)

    def test_rib_root_outside_is_sharp_and_tip_is_rounded(self):
        s = fusion_box()
        lid, _ = generate_lid(s, with_slit=False)
        self.assertAlmostEqual(lid.bounds[1][2], 5.9, places=6)
        # Above the plate only the rib is cut.  Just above the plate its
        # outside is at full size (no fillet) ...
        w, _ = section_extent(lid, 1.9 + 0.001)
        self.assertAlmostEqual(w, 37.9, delta=1e-3)
        # ... and at the tip it is pulled in by the 0.5 mm fillet.
        w, _ = section_extent(lid, 5.9 - 0.001)
        self.assertAlmostEqual(w, 37.9 - 1.0, delta=0.05)

    def test_fits_the_box_from_the_app(self):
        for units in ((1, 1), (2, 3), (5, 1)):
            s = GenerationSettings(name="t", dimension_input_mode="units_plus_mm",
                                   width_units=units[0], width_extra_mm=0.0,
                                   depth_units=units[1], depth_extra_mm=0.0, lid_mode="both")
            m = generate_models(s)
            self.assertEqual(set(m.lids), {"lid", "lid_slit"})
            box_inner_w = s.finished_width_mm - 2 * s.wall_thickness_mm
            for mesh in m.lids.values():
                self.assertTrue(mesh.is_watertight)
                np.testing.assert_allclose(mesh.extents[:2], m.container.extents[:2], atol=1e-6)
            dims = m.summary["lid"]["dimensions_mm"]
            self.assertAlmostEqual(dims["rib_outer_w"], box_inner_w - 2 * 0.15, places=6)

    def test_slit_runs_along_the_long_side(self):
        s = GenerationSettings(name="t", width_mm=210.0, depth_mm=42.0, lid_mode="slit")
        dims = generate_models(s).summary["lid_slit"]["dimensions_mm"]
        self.assertGreater(dims["slit_w"], dims["slit_d"])
        self.assertAlmostEqual(dims["slit_d"], 5.0)

    def test_robust_profile(self):
        s = GenerationSettings(name="t", dimension_input_mode="units_plus_mm", width_units=1, width_extra_mm=0.0,
                               depth_units=4, depth_extra_mm=0.0, structure_profile="robust",
                               base_frame_style="robust", anti_warp_ears=False, wall_thickness_mm=1.2,
                               floor_thickness_mm=1.2, corner_radius_mm=1.5, lid_mode="both")
        for mesh in generate_models(s).lids.values():
            self.assertTrue(mesh.is_watertight)
            self.assertAlmostEqual(mesh.extents[2], 1.2 + 4.0, places=6)

    def test_lid_needs_four_walls(self):
        s = GenerationSettings(name="t", lid_mode="plain", walls=WallSettings(front=False))
        with self.assertRaises(ValueError):
            s.validate()

    def test_lid_only_writes_only_lids(self):
        s = GenerationSettings(name="t", shape_mode="lid_only", lid_mode="slit",
                               walls=WallSettings(front=False))      # walls are not used here
        m = generate_models(s)
        self.assertIsNone(m.container)
        self.assertIsNone(m.baseplate)
        self.assertEqual(set(m.lids), {"lid_slit"})
        box = generate_models(GenerationSettings(name="t", lid_mode="slit"))
        np.testing.assert_allclose(m.lids["lid_slit"].vertices, box.lids["lid_slit"].vertices)

    def test_lid_only_needs_a_lid_kind(self):
        with self.assertRaises(ValueError):
            GenerationSettings(name="t", shape_mode="lid_only").validate()

    def test_old_presets_have_no_lid(self):
        self.assertEqual(GenerationSettings.from_dict({"width_mm": 84.0, "depth_mm": 84.0}).lid_mode, "none")

    def test_export_writes_lid_files(self):
        s = GenerationSettings(name="lidtest", width_mm=84.0, depth_mm=84.0, lid_mode="both",
                               export_3mf=True, export_stl=True)
        with tempfile.TemporaryDirectory() as tmp:
            s.output_dir = tmp
            names = {p.name for p in export_all(s, generate_models(s))}
        for key in ("lid", "lid_slit"):
            self.assertIn(f"lidtest_{key}.3mf", names)
            self.assertIn(f"lidtest_{key}.stl", names)


if __name__ == "__main__":
    unittest.main()
