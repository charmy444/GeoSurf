"""Image-only geometry cache for offline report measurements."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

from .prototype_cli import extract_sheet


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def detector_version():
    files = ("prototype.py", "prototype_cli.py", "prototype_profiles.py", "prototype_ocr.py",
             "prototype_axis_labels.py", "prototype_titles.py", "prototype_ticks.py")
    root = Path(__file__).parent
    return hashlib.sha256("".join(digest(root / name) for name in files).encode()).hexdigest()


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            json.dump(value, handle, ensure_ascii=False, allow_nan=False, indent=1)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def geometry_signature(record):
    keys = ("file", "image_sha256", "detector_version", "profiles", "wells")
    raw = json.dumps({key: record[key] for key in keys}, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sheet_geometry(image, path, sha, cache, version):
    target = cache / (path.name + ".json") if cache else None
    if target and target.exists():
        try:
            record = json.loads(target.read_text("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            record = None
        if (isinstance(record, dict) and record.get("file") == path.name and record.get("image_sha256") == sha
                and record.get("detector_version") == version and isinstance(record.get("profiles"), list)
                and isinstance(record.get("wells"), list)):
            return record
    started = perf_counter()
    wells, profiles = extract_sheet(image)
    record = dict(file=path.name, image_sha256=sha, detector_version=version, wells=wells,
                  profiles=profiles, geometry_seconds=round(perf_counter()-started, 2))
    if target:
        save_json(target, record)
    return record
