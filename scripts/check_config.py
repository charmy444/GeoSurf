"""Check configured bootstrap dependencies without displaying secret values."""

import subprocess
import sys

from geosurf.config import Settings, load_settings


def validate(settings: Settings) -> None:
    if settings.assistant_mode == "polza" and not settings.polza_key:
        raise ValueError("Для режима polza требуется POLZA_API_KEY в локальном .env")

    if settings.mode == "local":
        try:
            version = subprocess.run(
                [settings.tesseract_cmd, "--version"],
                check=True, capture_output=True, text=True, timeout=5,
            ).stdout.splitlines()
            languages = subprocess.run(
                [settings.tesseract_cmd, "--list-langs"],
                check=True, capture_output=True, text=True, timeout=5,
            ).stdout.splitlines()
        except (OSError, subprocess.SubprocessError) as error:
            raise ValueError("Требуется локальный Tesseract 5. Инструкция находится в README.") from error
        if not version or not version[0].lower().startswith("tesseract 5."):
            raise ValueError("Требуется Tesseract версии 5")
        missing = set(settings.tesseract_lang.split("+")) - set(languages)
        if missing:
            raise ValueError("Установите требуемые локальные языковые пакеты Tesseract")


def main() -> int:
    try:
        settings = load_settings()
        validate(settings)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"GeoSurf: конфигурация режима {settings.mode} доступна")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
