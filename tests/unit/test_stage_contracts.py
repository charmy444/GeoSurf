import json
from pathlib import Path

import pytest
from pydantic import ValidationError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_geometry_and_recognition_share_ore_candidate_rois():
    from geosurf.contracts import GeometryDraft, RecognitionDraft

    geometry = GeometryDraft.model_validate_json((FIXTURES / "geometry-draft.json").read_text(encoding="utf-8"))
    recognition = RecognitionDraft.model_validate_json((FIXTURES / "recognition-draft.json").read_text(encoding="utf-8"))

    rois = {roi.roi_id: roi for roi in geometry.rois}
    classes = recognition.class_observations
    assert {observation.ore_grade for observation in classes} == {"below_0_01", "gte_0_01"}
    for observation in classes:
        roi = rois[observation.roi_id]
        assert roi.role == "ore_pattern" and roi.candidate_id is not None
    assert recognition.text_observations[0].raw_text == "110,0"


def test_geometry_contract_rejects_unknown_role():
    from geosurf.contracts import GeometryDraft

    raw = json.loads((FIXTURES / "geometry-draft.json").read_text(encoding="utf-8"))
    raw["rois"][0]["role"] = "untagged"

    with pytest.raises(ValidationError, match="role"):
        GeometryDraft.model_validate(raw)
