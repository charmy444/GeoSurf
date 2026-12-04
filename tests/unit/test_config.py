from pathlib import Path

import pytest


def test_environment_overrides_dotenv_and_resolves_project_path(tmp_path):
    from geosurf.config import load_settings

    (tmp_path / ".env").write_text("GEOSURF_MODE=local\nGEOSURF_DATA_DIR=./custom-data\n")
    settings = load_settings(tmp_path, environ={"GEOSURF_MODE": "mock"})
    assert settings.mode == "mock"
    assert settings.data_dir == Path(tmp_path / "custom-data")


def test_invalid_mode_has_explicit_message(tmp_path):
    from geosurf.config import load_settings

    with pytest.raises(ValueError, match="GEOSURF_MODE"):
        load_settings(tmp_path, environ={"GEOSURF_MODE": "real"})
