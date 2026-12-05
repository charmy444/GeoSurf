import argparse

import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Запустить GeoSurf")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8873)
    args = parser.parse_args()
    uvicorn.run("geosurf_project.app:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
