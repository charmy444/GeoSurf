# Контрольная точка роли 2 · Арсений

Обновлено 5 декабря 2026 года. [План роли](../../roles/ROLE_2.md) · [Журнал сессии](antigravity-2026-12-05.md)

| Поле | Состояние |
| --- | --- |
| Текущая задача | `R2-001`, `R2-002`, `R2-003` и стартовый каталог `R2-004` (30 классов + обе рудные категории) реализованы и проверены на базе `origin/dev` (`a6c0c51`). |
| Статусы задач | `R2-001`, `R2-002`, `R2-003` — реализованы и проверены; `R2-004` — стартовый каталог 30/30 и оценка покрытия реализованы и проверены на синтетических образцах; перенос на удержанные разрезы организаторов ожидает материалов в `docs/original/private/`. |
| Реализовано и проверено | `backend/geosurf/recognition/{__init__.py,ocr.py,legend.py,validation.py,metrics.py,catalog.py}`, фикстуры (`recognition-ocr-labels.png`, `recognition-benchmark.json`), тесты `test_recognition_{ocr,legend,validation,catalog}.py`. Живой Tesseract 5.4.0 (`eng+rus`) читает «№ 007320» → `007320` и «УГВ 18,0 м» → `18.0`; `evaluate_class_coverage` подтверждает `30/30` классов (`rubric_points=5`) на фазово-сдвинутых кропах. |
| Реализовано, ожидает проверки | Интеграция живых кандидатов роли 1 в `pipeline.py` (роль 0) и измерение переноса на удержанных разрезах организаторов после получения легенд/разметки. |
| В разработке | Нет незакоммиченных черновиков. |
| Изменённые файлы | `backend/geosurf/recognition/`, `tests/fixtures/recognition-*`, `tests/unit/test_recognition_*.py`, `docs/progress/role_2/`. |
| Выполненные команды | `git switch role/2`, `git merge --ff-only origin/dev` (`a6c0c51`), `pytest -v tests/unit tests/integration`, `git push origin role/2`. |
| Тесты | `29 passed in 5.48s` (22 unit-теста + 7 интеграционных тестов bootstrap). |
| Известные ошибки | Нет в текущих проверках. Расхождение `origin/role/0` (`e93b760`, откат bootstrap в ветке роли 0 без слияния в `origin/dev`) зафиксировано, ветка `role/2` работает на контракте `origin/dev` (`a6c0c51`). |
| Зависимости | Ожидаются геометрия роли 1 и легенды/разметка организаторов для оценки переноса на удержанных разрезах. |
| Ветка | `role/2` (база `origin/dev` = `a6c0c51`). |
| Синхронизация | Ветка `role/2` отправлена в `origin/role/2`. |
| Последний подтверждённый отправленный коммит | См. вывод `git rev-parse origin/role/2` после пуша `R2-004`. |

## Стык с конвейером

- `recognize(image, geometry.rois, legend, on_text=...) -> RecognitionDraft` принимает `PIL.Image.Image` и список `Roi`, возвращая `text_observations` и `class_observations`; сырая уверенность Tesseract доступна через `on_text` (`TextReading`).
- `LegendCatalog.from_manifest(manifest, samples)` поддерживает версию 1 и нормализует `< 0,01%` / `≥ 0,01%`.
- `build_starter_catalog()` предоставляет стартовый каталог из 30 литологических классов и обеих рудных категорий, а `evaluate_class_coverage` и `jury_class_rubric_points` оценивают покрытие по шкале жюри.
- `validate_result(result, tolerance_m=0.35)` возвращает адресные `Finding` (включая `ore_grade_label_conflict` и `ore_label_geometry_conflict`) с координатами `points_px` для подсветки в UI.
- `score_ocr`, `score_lithology`, `score_lithology_sensitivity` (`0.20 / 0.35 / 0.50`) и `score_ore_intervals` реализуют метрики из [TESTING.md](../../TESTING.md).

## Повтор проверки на Windows

```powershell
$env:GEOSURF_TESSERACT_CMD = 'C:/Program Files/Tesseract-OCR/tesseract.exe'
$env:TESSDATA_PREFIX = Join-Path (Get-Location) 'data/ocr-tessdata'
& data/role2-venv/Scripts/python.exe -m pytest -v tests/unit tests/integration
```

**Следующий шаг.** При получении легенд и удержанных разрезов организаторов в `docs/original/private/` измерить фактическое покрытие и перенос по методике [TESTING.md](../../TESTING.md) и передать ветку `role/2` роли 0 для интеграции в `dev`.
