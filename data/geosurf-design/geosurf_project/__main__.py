import argparse
import os
from pathlib import Path

import uvicorn


def load_polza_env(env_file: Path):
    if not env_file.is_file():
        return

    from dotenv import dotenv_values

    settings = dotenv_values(env_file, encoding="utf-8-sig", interpolate=False)
    for name in ("POLZA_API_KEY", "GEOSURF_POLZA_ENABLED", "GEOSURF_POLZA_LEGEND_DIR"):
        if settings.get(name):
            os.environ.setdefault(name, settings[name])


def main():
    parser = argparse.ArgumentParser(description="Запустить GeoSurf")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8873)
    args = parser.parse_args()
    site = Path(__file__).resolve().parents[1]
    root = site.parent.parent
    load_polza_env((root if (root / ".git").exists() else site) / ".env")
    uvicorn.run("geosurf_project.app:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
