# Контрольная точка роли 2 · Арсений

Обновлено 5 декабря 2026 года. [План роли](../../roles/ROLE_2.md) · [Журнал сессии](antigravity-2026-12-05.md)

| Поле | Состояние |
| --- | --- |
| Текущая задача | `R2-001`, `R2-002`, `R2-003` реализованы с нуля на базе `origin/dev` (`a6c0c51`) и проверены. Следующая задача — `R2-004` (расширение каталога классов по легендам организаторов). |
| Статусы задач | `R2-001`, `R2-002`, `R2-003` — реализованы и проверены на синтетических тестах/фикстурах; `R2-004` — ожидает легенды и разметку организаторов (либо согласование стартового каталога). |
| Реализовано и проверено | `backend/geosurf/recognition/{__init__.py,ocr.py,legend.py,validation.py,metrics.py}`, синтетические фикстуры (`recognition-ocr-labels.png`, `recognition-benchmark.json`), unit-тесты `test_recognition_ocr.py`, `test_recognition_legend.py`, `test_recognition_validation.py`. Живой Tesseract 5.4.0 (`eng+rus`) успешно читает «№ 007320» → `007320` и «УГВ 18,0 м» → `18.0`. |
| Реализовано, ожидает проверки | Интеграция живых кандидатов роли 1 в `pipeline.py` (роль 0) и независимый прогон на реальных материалах организаторов после получения легенд/разметки. |
| В разработке | Нет незакоммиченных черновиков. |
| Изменённые файлы | `backend/geosurf/recognition/`, `tests/fixtures/recognition-*`, `tests/unit/test_recognition_*.py`, `docs/progress/role_2/`. |
| Выполненные команды | `git switch role/2`, `git merge --ff-only origin/dev` (`a6c0c51`), `pytest -v tests/unit tests/integration` (с `GEOSURF_TESSERACT_CMD` и `TESSDATA_PREFIX`). |
| Тесты | `26 passed in 2.53s` (19 unit-тестов + 7 интеграционных тестов bootstrap). |
| Известные ошибки | Нет в текущих проверках. Расхождение `origin/role/0` (`e93b760`, откат bootstrap в ветке роли 0 без слияния в `origin/dev`) зафиксировано, ветка `role/2` работает на контракте `origin/dev` (`a6c0c51`). |
| Зависимости | Ожидаются геометрия роли 1 и легенды/разметка организаторов для `R2-004`. |
| Ветка | `role/2` (база `origin/dev` = `a6c0c51`). |
| Синхронизация | `origin/role/2` остаётся на `d49dc9d`; локальная `role/2` содержит fast-forward до `a6c0c51` и коммиты `R2-001`–`R2-003`, готова к `git push origin role/2` по подтверждению. |
| Последний подтверждённый отправленный коммит | `d49dc9d9e7ed77ae021544f3b4afce32a69c6aac` (`origin/role/2`). |

## Стык с конвейером

- `recognize(image, geometry.rois, legend, on_text=...) -> RecognitionDraft` принимает `PIL.Image.Image` и список `Roi`, возвращая `text_observations` и `class_observations`; сырая уверенность Tesseract доступна через `on_text` (`TextReading`).
- `LegendCatalog.from_manifest(manifest, samples)` поддерживает версию 1 и нормализует `< 0,01%` / `≥ 0,01%`.
- `validate_result(result, tolerance_m=0.35)` возвращает адресные `Finding` (включая `ore_grade_label_conflict` и `ore_label_geometry_conflict`) с координатами `points_px` для подсветки в UI.
- `score_ocr`, `score_lithology`, `score_lithology_sensitivity` (`0.20 / 0.35 / 0.50`) и `score_ore_intervals` реализуют метрики из [TESTING.md](../../TESTING.md).

## Повтор проверки на Windows

```powershell
$env:GEOSURF_TESSERACT_CMD = 'C:/Program Files/Tesseract-OCR/tesseract.exe'
$env:TESSDATA_PREFIX = Join-Path (Get-Location) 'data/ocr-tessdata'
& data/role2-venv/Scripts/python.exe -m pytest -v tests/unit tests/integration
```

**Следующий шаг.** Отправить ветку `git push origin role/2` после подтверждения пользователя и приступить к `R2-004` (расширение каталога классов по легендам организаторов или согласованному набору классов).
