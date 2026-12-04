"""Run the built GeoSurf frontend and mock API with disposable storage."""

import os
import signal
from tempfile import TemporaryDirectory

import uvicorn


if __name__ == "__main__":
    # Uvicorn re-emits SIGTERM after shutdown. Leave Python running for cleanup.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    with TemporaryDirectory(prefix="geosurf-e2e-") as data_dir:
        os.environ["GEOSURF_MODE"] = "mock"
        os.environ["GEOSURF_DATA_DIR"] = data_dir
        uvicorn.run("geosurf.app:app", host="127.0.0.1", port=8765, app_dir="backend")
