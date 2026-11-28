"""Lids that drop into a box from above (plain and with a viewing slit).

The design follows the lids drawn by hand in Fusion for a 1x4 box:

* a top plate with the box's outline and corner radius, as thick as the wall;
* a rib (plug ring) under it that fits inside the box wall with a small
  clearance, as thick as the wall and ``lid_plug_depth_mm`` deep;
* optionally a slit through the plate along the long side, half its length.

Fillet rule (``lid_fillet_mm``, 0.5 mm by default):

* rounded: the outer edge of the top face, both edges of the slit, the tip
  of the rib (outside and inside) and the inside corner between the rib and
  the plate;
* kept sharp: the outer edge of the plate's underside, which meets the top
  of the box wall, and the corner between the outside of the rib and the
  plate's underside, which sits right at the inner top edge of the wall.
  Rounding either would show a gap at the seam or lift the lid off the wall.

The lid is modelled in print orientation: the top face lies on the bed at
z = 0 and the rib points up.  Every contour is a rounded rectangle, so the
fillets are built by lofting offset rounded rectangles, without booleans.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import trimesh

from .mesh_utils import concatenate, loft_rounded_rect, loft_rounded_ring
from .model import GenerationSettings

FILLET_STEPS = 6          # loft levels per fillet quarter-circle
MIN_RADIUS = 0.01         # keeps the sample count of "sharp" corners constant
JOIN_OVERLAP = 0.02       # rib overlaps the plate, as the box parts do
SLIT_END_FLAT = 0.05      # a pure semicircle would give zero-length sides


@dataclass(frozen=True, slots=True)
class LidDimensions:
    width: float
    depth: float
    corner_radius: float
    plate: float
    rib_wall: float
    rib_depth: float
    rib_outer_w: float
    rib_outer_d: float
    rib_outer_r: float
    rib_inner_w: float
    rib_inner_d: float
    rib_inner_r: float
    fillet: float
    slit_w: float          # along X
    slit_d: float          # along Y

    def as_dict(self) -> dict:
        return {k: round(v, 4) for k, v in (
            ("outer_w", self.width), ("outer_d", self.depth), ("corner_radius", self.corner_radius),
            ("plate_thickness", self.plate), ("rib_thickness", self.rib_wall), ("rib_depth", self.rib_depth),
            ("rib_outer_w", self.rib_outer_w), ("rib_outer_d", self.rib_outer_d),
            ("fillet", self.fillet), ("slit_w", self.slit_w), ("slit_d", self.slit_d),
        )}


def lid_dimensions(settings: GenerationSettings, with_slit: bool) -> LidDimensions:
    w, d = settings.finished_width_mm, settings.finished_depth_mm
    t = settings.wall_thickness_mm
    r = min(settings.corner_radius_mm, w / 2 - 0.1, d / 2 - 0.1)
    c = settings.lid_clearance_mm
    plate = t
    rib_w, rib_d = w - 2 * (t + c), d - 2 * (t + c)
    # The box's inner corner radius is r - t; the rib's outside follows it,
    # moved in by the clearance.
    rib_r = max(MIN_RADIUS, r - t - c)
    in_w, in_d = rib_w - 2 * t, rib_d - 2 * t
    if in_w <= 1.0 or in_d <= 1.0:
        raise ValueError("フタのはめ込み枠を作るには、箱が小さすぎます。")
    in_r = max(MIN_RADIUS, rib_r - t)
    # A fillet may take at most just under half of the plate or the rib wall.
    fillet = max(0.0, min(settings.lid_fillet_mm, plate / 2 - 0.05, t / 2 - 0.05,
                          settings.lid_plug_depth_mm / 2 - 0.05))

    slit_w = slit_d = 0.0
    if with_slit:
        sw = settings.lid_slit_width_mm
        long_is_x = w > d
        sl = (w if long_is_x else d) * settings.lid_slit_length_ratio
        # Keep the slit, with its fillets, inside the rib's opening.
        margin = 1.0 + 2 * fillet
        if long_is_x:
            sl = min(sl, in_w - margin)
            ok = sw <= in_d - margin
            slit_w, slit_d = sl, sw
        else:
            sl = min(sl, in_d - margin)
            ok = sw <= in_w - margin
            slit_w, slit_d = sw, sl
        if not ok or sl <= sw:
            raise ValueError("スリットがフタの内側に収まりません。スリット幅を小さくしてください。")

    return LidDimensions(w, d, r, plate, t, settings.lid_plug_depth_mm,
                         rib_w, rib_d, rib_r, in_w, in_d, in_r, fillet, slit_w, slit_d)


def _fillet_inset(distance: float, fillet: float) -> float:
    """How far a rounded edge is set back at ``distance`` from its face."""
    if fillet <= 0 or distance >= fillet:
        return 0.0
    u = fillet - distance
    return fillet - math.sqrt(max(0.0, fillet * fillet - u * u))


def _steps(z0: float, z1: float) -> list[float]:
    return [z0 + (z1 - z0) * i / FILLET_STEPS for i in range(FILLET_STEPS + 1)]


def _rect(w: float, d: float, r: float, inset: float) -> tuple[float, float, float]:
    """Rounded rectangle moved inward (inset > 0) or outward (inset < 0)."""
    return (w - 2 * inset, d - 2 * inset, max(MIN_RADIUS, r - inset))


def _plate(dim: LidDimensions) -> trimesh.Trimesh:
    f, T = dim.fillet, dim.plate
    zs = sorted(set(_steps(0.0, f) + ([*_steps(T - f, T)] if dim.slit_w else [T])))
    if f <= 0:
        zs = [0.0, T]
    outer = [(z, *_rect(dim.width, dim.depth, dim.corner_radius, _fillet_inset(z, f))) for z in zs]
    if not dim.slit_w:
        return loft_rounded_rect(outer, corner_ends=True)

    levels = []
    base_r = min(dim.slit_w, dim.slit_d) / 2 - SLIT_END_FLAT
    for (z, ow, od, orr) in outer:
        # The slit opens up toward both faces of the plate.
        grow = max(_fillet_inset(z, f), _fillet_inset(T - z, f))
        sw, sd = dim.slit_w + 2 * grow, dim.slit_d + 2 * grow
        sr = base_r + grow
        levels.append((z, ow, od, orr, sw, sd, sr, sr))
    return loft_rounded_ring(levels, corner_ends=True)


def _rib(dim: LidDimensions) -> trimesh.Trimesh:
    f, T, H = dim.fillet, dim.plate, dim.rib_depth
    top = T + H
    zs = [T - JOIN_OVERLAP]
    zs += _steps(T, T + f) if f > 0 else [T]
    zs += _steps(top - f, top) if f > 0 else [top]
    zs = sorted(set(round(z, 9) for z in zs))
    levels = []
    for z in zs:
        tip = _fillet_inset(top - z, f)                       # rounded tip, both sides
        root = _fillet_inset(max(0.0, z - T), f)              # inside corner at the plate
        ow, od, orr = _rect(dim.rib_outer_w, dim.rib_outer_d, dim.rib_outer_r, tip)
        # Inside: the root fillet adds material (opening shrinks), the tip
        # fillet removes it (opening grows).
        iw, idp, ir = _rect(dim.rib_inner_w, dim.rib_inner_d, dim.rib_inner_r, root - tip)
        levels.append((z, ow, od, orr, iw, idp, ir, ir))
    return loft_rounded_ring(levels, corner_ends=True)


def generate_lid(settings: GenerationSettings, with_slit: bool) -> tuple[trimesh.Trimesh, dict]:
    # "lid_only" describes a four-walled box by definition; its wall switches
    # are not used.
    if settings.shape_mode == "box" and not settings.walls_complete:
        raise ValueError("フタは、四辺すべてに壁がある箱にだけ作れます。")
    if settings.shape_mode not in ("box", "lid_only"):
        raise ValueError("フタは、形状が「箱」か「フタのみ」のときだけ作れます。")
    dim = lid_dimensions(settings, with_slit)
    mesh = concatenate([_plate(dim), _rib(dim)])
    return mesh, dim.as_dict()
