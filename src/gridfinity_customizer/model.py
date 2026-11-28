from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

Anchor = Literal["left_back", "right_back", "left_front", "right_front"]
ShapeMode = Literal["box", "tile", "baseplate_only", "lid_only"]
DimensionInputMode = Literal["millimeters", "units_plus_mm"]
StructureProfile = Literal["lightweight", "robust", "custom"]
BaseFrameStyle = Literal["lightweight", "robust"]
GridBasis = Literal["requested", "finished"]
LidMode = Literal["none", "plain", "slit", "both"]
GRID_PITCH_MM = 42.0
# The feet and floor of a box take up about this much; a lid rib deeper than
# the rest of the box height would hit the floor.
BASE_FLOOR_MIN_MM = 4.75 + 0.16


@dataclass(slots=True)
class WallSettings:
    back: bool = True
    right: bool = True
    front: bool = True
    left: bool = True

    def any(self) -> bool:
        return self.back or self.right or self.front or self.left


@dataclass(slots=True)
class GenerationSettings:
    name: str = "gridfinity_custom"
    width_mm: float = 103.0
    depth_mm: float = 71.0
    dimension_input_mode: DimensionInputMode = "millimeters"
    width_units: int = 2
    width_extra_mm: float = 19.0
    depth_units: int = 1
    depth_extra_mm: float = 29.0
    height_mm: float = 21.0
    anchor: Anchor = "left_back"
    shape_mode: ShapeMode = "box"
    walls: WallSettings = field(default_factory=WallSettings)

    # v1.2.0: both the earlier robust construction and the material-saving
    # construction based on the user's existing Gridfinity series are retained.
    structure_profile: StructureProfile = "lightweight"
    base_frame_style: BaseFrameStyle = "lightweight"
    clearance_total_mm: float = 0.4
    wall_thickness_mm: float = 1.9
    floor_thickness_mm: float = 0.225
    corner_radius_mm: float = 4.0
    min_partial_cell_mm: float = 12.0

    # Where the 42 mm grid is laid out.
    #   "requested": on the size before the clearance is taken off, so whole-unit
    #                sizes give standard 42 mm cells (feet 41.5 mm at the top);
    #                the clearance is only trimmed from the outside.
    #   "finished":  v1.2.1 and earlier.  The grid is laid out on the finished
    #                size, so e.g. 4U becomes 42+42+42+41.6.
    # The robust base frame always uses "finished" (see effective_grid_basis).
    grid_basis: GridBasis = "requested"

    # First-layer anti-warp anchors used by the user's lightweight base frames.
    anti_warp_ears: bool = True
    ear_thickness_mm: float = 0.20
    ear_width_mm: float = 3.0
    ear_length_mm: float = 13.0

    # Lids that drop into the box (see lid.py).  "both" writes both kinds.
    lid_mode: LidMode = "none"
    lid_clearance_mm: float = 0.15        # per side, between rib and box wall
    lid_plug_depth_mm: float = 4.0        # how far the rib reaches into the box
    lid_fillet_mm: float = 0.5
    lid_slit_width_mm: float = 5.0
    lid_slit_length_ratio: float = 0.5    # of the long side

    generate_baseplate: bool = True
    export_3mf: bool = True
    export_stl: bool = False
    export_step: bool = False
    output_dir: str = "output"

    @property
    def requested_width_mm(self) -> float:
        if self.dimension_input_mode == "units_plus_mm":
            return self.width_units * GRID_PITCH_MM + self.width_extra_mm
        return self.width_mm

    @property
    def requested_depth_mm(self) -> float:
        if self.dimension_input_mode == "units_plus_mm":
            return self.depth_units * GRID_PITCH_MM + self.depth_extra_mm
        return self.depth_mm

    @property
    def walls_complete(self) -> bool:
        return self.walls.back and self.walls.right and self.walls.front and self.walls.left

    @property
    def effective_grid_basis(self) -> GridBasis:
        # The robust (v1.1.5) frame is kept exactly as printed before: its thin
        # top lip would be cut away if its sockets followed the standard grid.
        if self.base_frame_style == "robust":
            return "finished"
        return self.grid_basis

    @property
    def grid_width_mm(self) -> float:
        return self.requested_width_mm if self.effective_grid_basis == "requested" else self.finished_width_mm

    @property
    def grid_depth_mm(self) -> float:
        return self.requested_depth_mm if self.effective_grid_basis == "requested" else self.finished_depth_mm

    @property
    def finished_width_mm(self) -> float:
        return self.requested_width_mm - self.clearance_total_mm

    @property
    def finished_depth_mm(self) -> float:
        return self.requested_depth_mm - self.clearance_total_mm

    def validate(self) -> None:
        if not self.name.strip():
            raise ValueError("ファイル名を入力してください。")
        if self.dimension_input_mode not in ("millimeters", "units_plus_mm"):
            raise ValueError("寸法入力方式が不正です。")
        if self.structure_profile not in ("lightweight", "robust", "custom"):
            raise ValueError("構造プロファイルが不正です。")
        if self.base_frame_style not in ("lightweight", "robust"):
            raise ValueError("ベースフレーム形式が不正です。")
        if self.grid_basis not in ("requested", "finished"):
            raise ValueError("格子の基準が不正です。")
        if self.dimension_input_mode == "units_plus_mm":
            if isinstance(self.width_units, bool) or int(self.width_units) != self.width_units or self.width_units < 0:
                raise ValueError("横幅のユニット数は0以上の整数にしてください。")
            if isinstance(self.depth_units, bool) or int(self.depth_units) != self.depth_units or self.depth_units < 0:
                raise ValueError("奥行のユニット数は0以上の整数にしてください。")
            if self.width_extra_mm < 0 or self.depth_extra_mm < 0:
                raise ValueError("追加mmは0以上にしてください。")
        if self.requested_width_mm <= 0 or self.requested_depth_mm <= 0:
            raise ValueError("横幅と奥行は0より大きい値が必要です。")
        if self.clearance_total_mm < 0:
            raise ValueError("外周クリアランスは0以上にしてください。")
        if self.finished_width_mm <= 5 or self.finished_depth_mm <= 5:
            raise ValueError("クリアランスを差し引いた完成寸法が小さすぎます。")
        if self.height_mm < 4.75:
            raise ValueError("高さは4.75 mm以上にしてください。")
        if not 0.4 <= self.wall_thickness_mm <= 5.0:
            raise ValueError("壁厚は0.4〜5.0 mmの範囲にしてください。")
        if not 0.16 <= self.floor_thickness_mm <= 5.0:
            raise ValueError("床厚は0.16〜5.0 mmの範囲にしてください。")
        if not 0.0 <= self.corner_radius_mm <= 20.0:
            raise ValueError("角丸半径は0〜20 mmの範囲にしてください。")
        if self.min_partial_cell_mm < 4:
            raise ValueError("部分セル最小幅は4 mm以上にしてください。")
        if not 0.12 <= self.ear_thickness_mm <= 1.0:
            raise ValueError("はがれ防止耳の厚さは0.12〜1.0 mmの範囲にしてください。")
        if not 1.0 <= self.ear_width_mm <= 8.0:
            raise ValueError("はがれ防止耳の幅は1.0〜8.0 mmの範囲にしてください。")
        if not 3.0 <= self.ear_length_mm <= 25.0:
            raise ValueError("はがれ防止耳の長さは3.0〜25.0 mmの範囲にしてください。")
        if self.lid_mode not in ("none", "plain", "slit", "both"):
            raise ValueError("フタの種類が不正です。")
        if self.shape_mode == "lid_only" and self.lid_mode == "none":
            raise ValueError("「フタのみ」では、フタの種類（スリットなし／スリット付き／両方）を選んでください。")
        if self.lid_mode != "none":
            if self.shape_mode == "box" and not self.walls_complete:
                raise ValueError("フタは、四辺すべてに壁がある箱にだけ作れます。")
            if self.shape_mode not in ("box", "lid_only"):
                raise ValueError("フタは、形状が「箱」か「フタのみ」のときだけ作れます。")
            if not 0.0 <= self.lid_clearance_mm <= 1.0:
                raise ValueError("フタのすき間は0〜1.0 mmの範囲にしてください。")
            if not 1.0 <= self.lid_plug_depth_mm <= 20.0:
                raise ValueError("フタのはめ込み深さは1.0〜20 mmの範囲にしてください。")
            if self.lid_plug_depth_mm > self.height_mm - BASE_FLOOR_MIN_MM:
                raise ValueError("フタのはめ込み深さが箱の内側の深さを超えています。")
            if not 0.0 <= self.lid_fillet_mm <= 2.0:
                raise ValueError("フタのフィレットは0〜2.0 mmの範囲にしてください。")
            if not 1.0 <= self.lid_slit_width_mm <= 30.0:
                raise ValueError("スリット幅は1.0〜30 mmの範囲にしてください。")
            if not 0.1 <= self.lid_slit_length_ratio <= 0.9:
                raise ValueError("スリットの長さ（長辺に対する割合）は0.1〜0.9にしてください。")
        if not (self.export_3mf or self.export_stl or self.export_step):
            raise ValueError("出力形式を1つ以上選択してください。")
        if self.shape_mode == "baseplate_only":
            self.generate_baseplate = True
        if self.shape_mode == "lid_only":
            # The lid is made to fit the box these settings describe; the box
            # itself and its frame are not written.
            self.generate_baseplate = False

    def to_dict(self) -> dict:
        data = asdict(self)
        # width_mm/depth_mm are kept as resolved values so old readers and the CLI
        # can still understand presets created with the unit-plus-mm mode.
        data["width_mm"] = self.requested_width_mm
        data["depth_mm"] = self.requested_depth_mm
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "GenerationSettings":
        copied = dict(data)
        copied["walls"] = WallSettings(**copied.get("walls", {}))
        copied.setdefault("dimension_input_mode", "millimeters")
        width = float(copied.get("width_mm", 103.0))
        depth = float(copied.get("depth_mm", 71.0))
        copied.setdefault("width_units", int(width // GRID_PITCH_MM))
        copied.setdefault("width_extra_mm", width - int(width // GRID_PITCH_MM) * GRID_PITCH_MM)
        copied.setdefault("depth_units", int(depth // GRID_PITCH_MM))
        copied.setdefault("depth_extra_mm", depth - int(depth // GRID_PITCH_MM) * GRID_PITCH_MM)

        # Presets created before v1.2.0 describe the robust v1.1.5 geometry.
        # Keep that interpretation instead of silently changing old prints.
        copied.setdefault("structure_profile", "robust")
        copied.setdefault("base_frame_style", "robust")
        copied.setdefault("anti_warp_ears", False)
        copied.setdefault("ear_thickness_mm", 0.20)
        copied.setdefault("ear_width_mm", 3.0)
        copied.setdefault("ear_length_mm", 13.0)
        # Presets saved before the grid fix keep the v1.2.1 grid so that a
        # re-export reproduces what was printed from them.
        copied.setdefault("grid_basis", "finished")
        copied.setdefault("lid_mode", "none")
        return cls(**copied)

    def output_path(self) -> Path:
        return Path(self.output_dir).expanduser().resolve()
