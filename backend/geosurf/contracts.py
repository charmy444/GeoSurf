"""Shared wire types for the geometry and recognition workstreams."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

OreGrade = Literal["below_0_01", "gte_0_01"]
ObservationStatus = Literal["recognized", "candidate", "unknown"]
RoiRole = Literal[
    "well_number", "mouth_elevation", "groundwater_depth", "total_depth",
    "horizontal_anchor", "vertical_anchor", "lithology_pattern", "ore_pattern", "ore_label",
]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PointPx(ContractModel):
    x: float = Field(ge=0, allow_inf_nan=False)
    y: float = Field(ge=0, allow_inf_nan=False)


class RectPx(ContractModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class ProfileHint(ContractModel):
    name: str | None = None
    rect_px: RectPx


class Roi(ContractModel):
    roi_id: str
    profile_id: str
    well_id: str | None = None
    candidate_id: str | None = None
    rect_px: RectPx
    role: RoiRole


class AxisCandidate(ContractModel):
    well_id: str
    axis_px: list[PointPx] = Field(min_length=2)


class ContourCandidate(ContractModel):
    candidate_id: str
    kind: Literal["surface", "water", "layer_boundary", "ore"]
    points_px: list[PointPx] = Field(min_length=2)


class CalibrationCandidate(ContractModel):
    roi_id: str
    axis: Literal["horizontal", "vertical"]
    point_px: PointPx


class GeometryProfile(ProfileHint):
    profile_id: str
    wells: list[AxisCandidate] = Field(default_factory=list)
    contours: list[ContourCandidate] = Field(default_factory=list)
    calibration_candidates: list[CalibrationCandidate] = Field(default_factory=list)


class GeometryDraft(ContractModel):
    profiles: list[GeometryProfile]
    rois: list[Roi]


class TextObservation(ContractModel):
    roi_id: str
    status: ObservationStatus
    raw_text: str | None = None
    value: str | None = None
    points_px: list[PointPx] = Field(default_factory=list)


class ClassObservation(ContractModel):
    roi_id: str
    status: ObservationStatus
    lithology_class_id: str | None = None
    ore_grade: OreGrade | None = None
    legend_ref: str | None = None


class RecognitionDraft(ContractModel):
    text_observations: list[TextObservation]
    class_observations: list[ClassObservation]


class DraftPatch(ContractModel):
    revision: int = Field(ge=0)
    draft: dict
