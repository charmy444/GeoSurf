"""Fixture-backed job responses for independent frontend development."""

import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from jsonschema import Draft202012Validator

from .config import ROOT

CONTRACTS = ROOT / "docs" / "contracts"
DEMO_IMAGE = CONTRACTS / "synthetic-geo-demo.png"
ACCEPTED = {"recognized", "confirmed"}


@dataclass
class MockJob:
    job_id: str
    raw: dict
    draft: dict
    legend_uploaded: bool
    started_at: float
    simulate_failure: bool
    revision: int = 0
    attempt: int = 1

    def result(self) -> dict:
        warnings = mock_warnings(self.draft)
        return {
            "job_id": self.job_id,
            "revision": self.revision,
            "raw": self.raw,
            "draft": self.draft,
            "warnings": warnings,
            "can_export": not warnings,
        }

    def card(self, now: float) -> dict:
        elapsed = now - self.started_at
        base = {
            "job_id": self.job_id,
            "attempt": self.attempt,
            "legend_uploaded": self.legend_uploaded,
            "revision": None,
            "error": None,
        }
        if elapsed < 0.075:
            return {**base, "status": "queued", "progress": {"stage": "queued", "percent": 0}}
        if elapsed < 2.0:
            return {**base, "status": "running", "progress": {"stage": "geometry", "percent": 50}}
        if self.simulate_failure:
            return {
                **base, "status": "failed", "progress": {"stage": "failed", "percent": 50},
                "error": {"code": "mock_failure", "message": "Синтетический сбой обработки"},
            }
        ready = not mock_warnings(self.draft)
        return {
            **base, "status": "ready" if ready else "needs_input", "revision": self.revision,
            "progress": {"stage": "complete" if ready else "review", "percent": 100},
        }


class MockJobs:
    def __init__(self, contracts: Path = CONTRACTS):
        self.fixture = json.loads((contracts / "demo-result.json").read_text(encoding="utf-8"))
        schema = json.loads((contracts / "section-result.schema.json").read_text(encoding="utf-8"))
        self.validator = Draft202012Validator(schema)
        self.jobs: dict[str, MockJob] = {}
        self.clock = monotonic

    def create(self, job_id: str, legend_uploaded: bool, simulate_failure: bool) -> MockJob:
        job = MockJob(
            job_id, deepcopy(self.fixture), deepcopy(self.fixture),
            legend_uploaded, self.clock(), simulate_failure,
        )
        self.jobs[job_id] = job
        return job


def mock_warnings(draft: dict) -> list[dict]:
    warnings = []

    def flag(entity_id: str, field: str, message: str) -> None:
        warnings.append({
            "code": "value_needs_review",
            "severity": "blocking",
            "message": message,
            "target": {"entity_id": entity_id, "field": field},
        })

    wells = [well for profile in draft["profiles"] for well in profile["wells"]]
    classes = {item["lithology_class_id"] for item in draft["classes"]}
    if not wells:
        flag("section", "profiles", "Добавьте хотя бы одну скважину")
    for well in wells:
        for key, label in (
            ("number", "номер"),
            ("mouth_elevation_m", "отметку устья"),
            ("total_depth_m", "глубину забоя"),
            ("bottom_elevation_m", "отметку забоя"),
            ("ore_presence", "наличие оруденения"),
        ):
            if well[key]["status"] not in ACCEPTED:
                flag(well["well_id"], key, f"Проверьте {label}")
        if not well["layers"]:
            flag(well["well_id"], "layers", "Добавьте слой")
        for layer in well["layers"]:
            lithology = layer["lithology_class_id"]
            if lithology["status"] not in ACCEPTED or lithology["value"] not in classes:
                flag(layer["layer_id"], "lithology_class_id", "Сверьте класс породы с легендой")
            if layer["bottom_elevation_m"]["status"] not in ACCEPTED:
                flag(layer["layer_id"], "bottom_elevation_m", "Проверьте отметку подошвы")
    return warnings
