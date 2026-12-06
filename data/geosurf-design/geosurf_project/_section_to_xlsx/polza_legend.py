#!/usr/bin/env python3
"""Send one section and a candidate legend to Polza, export its JSON draft."""
import argparse
import base64
import json
import mimetypes
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

from .spike import export

PROMPT = '''Ты анализируешь геологический разрез и приложенную легенду. Изображение 1 — разрез, изображение 2 — возможная легенда. Легенда может относиться к другому комплекту. Сначала сравни заголовки и условные обозначения, отметь расхождения в notes; не выдавай сомнительное название за факт.
Верни только JSON-объект {"notes": "...", "wells": [...]}. Перечисли все скважины слева направо. Для каждой скважины поля: number (строка или null), mouth_elevation_m, groundwater_depth_m, total_depth_m (число или null), layers (массив), ore_intervals (массив), notes (строка). Число скважин и слоёв определяется изображением, фиксированного максимума нет. Порядок слоёв сверху вниз. Каждый слой: bottom_elevation_m (число или null), description (строка из легенды или null), notes (строка с объяснением и сомнениями). Массив слоёв должен содержать все видимые пересечённые стволом слои, включая слои с неизвестной отметкой и породой. Не путай границу слоя с горизонтом отметки, каротажной кривой или урановым контуром.
Определи вертикальную калибровку по устью и глубине скважины либо отметкам горизонтов. Для уровня границы вычисли абсолютную отметку, используя вертикальный масштаб, а не горизонтальный. Числа, вычисленные по изображению, являются приблизительными. Если не можешь надёжно найти положение или калибровку, используй null, не угадывай. Можно возвращать разные значения для каждого слоя. Для рудных интервалов верни top_depth_m, bottom_depth_m, percent (числа или null), category ("below_0_01", "gte_0_01" или null) и notes. Глубины в метрах от устья. Оруденение возвращай только если оно подписано или пересекает ствол. Если не знаешь — используй null или пустой массив. Не используй готовую таблицу как источник данных.'''


def load_key():
    value = os.environ.get('POLZA_API_KEY')
    path = Path('.env')
    if not value and path.exists():
        for line in path.read_text().splitlines():
            if line.startswith('POLZA_API_KEY='):
                value = line.split('=', 1)[1].strip().strip('"\'')
                break
    return value


def image_part(path):
    media_type, _ = mimetypes.guess_type(path.name)
    if media_type not in ('image/jpeg', 'image/png', 'image/webp'):
        raise ValueError(f'Unsupported image format: {path.name}')
    encoded = base64.b64encode(path.read_bytes()).decode('ascii')
    return {'type': 'image_url', 'image_url': {'url': f'data:{media_type};base64,{encoded}', 'detail': 'high'}}


def prepare_rows(result):
    wells = result.get('wells')
    if not isinstance(wells, list):
        raise ValueError('Ответ не содержит массив wells')
    rows = []
    for index, well in enumerate(wells, 1):
        if not isinstance(well, dict):
            raise ValueError(f'Скважина {index}: ожидался объект')
        row = dict(well)
        number = row.get('number')
        if number is not None and not isinstance(number, str):
            raise ValueError(f'Скважина {index}: номер должен быть строкой')
        for field in ('mouth_elevation_m', 'groundwater_depth_m', 'total_depth_m'):
            value = row.get(field)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise ValueError(f'Скважина {index}: поле {field} должно быть числом или null')
        mouth, water = row.get('mouth_elevation_m'), row.get('groundwater_depth_m')
        row['groundwater_elevation_m'] = round(mouth-water, 3) if mouth is not None and water is not None else None
        layers = row.get('layers') or []
        if not isinstance(layers, list) or not all(isinstance(layer, dict) for layer in layers):
            raise ValueError(f'Скважина {index}: layers должен быть массивом объектов')
        row['layers'] = layers
        intervals = row.get('ore_intervals') or []
        if not isinstance(intervals, list) or not all(isinstance(interval, dict) for interval in intervals):
            raise ValueError(f'Скважина {index}: ore_intervals должен быть массивом объектов')
        row['ore_intervals'] = [dict(interval, confirmed=False, source='Предложение модели, проверить') for interval in intervals]
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--legend', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--model', default='openai/gpt-6.1-terra')
    parser.add_argument('--dry-run', action='store_true', help='validate files without sending a request')
    args = parser.parse_args()
    if not args.image.is_file() or not args.legend.is_file():
        parser.error('Разрез или легенда не найдены')
    if args.output_dir.exists():
        parser.error('Выходной каталог уже существует. Выберите новый путь.')
    content = [{'type': 'text', 'text': PROMPT}, image_part(args.image), image_part(args.legend)]
    if args.dry_run:
        print('Файлы и формат изображений проверены. Запрос не отправлен.')
        return
    key = load_key()
    if not key:
        parser.error('Укажите POLZA_API_KEY в .env или окружении')
    args.output_dir.mkdir(parents=True, exist_ok=False)
    body = {'model': args.model, 'messages': [{'role': 'user', 'content': content}],
            'response_format': {'type': 'json_object'}, 'max_tokens': 10000, 'temperature': 0}
    request = urllib.request.Request('https://polza.ai/api/v1/chat/completions', data=json.dumps(body).encode(),
                                     headers={'Authorization': 'Bearer '+key, 'Content-Type': 'application/json'})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        print(f'Ошибка Polza HTTP {error.code}. Ответ не сохранён; проверьте настройки и баланс.')
        raise SystemExit(1)
    except (urllib.error.URLError, TimeoutError) as error:
        print(f'Не удалось выполнить запрос: {type(error).__name__}. Проверьте сеть и кабинет Polza перед повтором.')
        raise SystemExit(1)
    choice = payload['choices'][0]
    content = choice['message'].get('content')
    metadata = {'model': payload.get('model'), 'elapsed_s': round(time.monotonic()-start, 1),
                'finish_reason': choice.get('finish_reason'), 'usage': payload.get('usage'), 'message': content}
    (args.output_dir/'result.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2))
    print(f"Ответ сохранён. finish_reason={metadata['finish_reason']}; usage={metadata['usage']}")
    if choice.get('finish_reason') != 'stop':
        raise SystemExit('Ответ не завершён: Excel не создавался. Проверьте result.json.')
    try:
        result = json.loads(content)
        rows = prepare_rows(result)
        (args.output_dir/'recognized.json').write_text(json.dumps({'rows': rows}, ensure_ascii=False, indent=2))
        export(rows, args.output_dir/'result.xlsx', args.image)
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit(f'Ответ сохранён, но Excel не создан: {error}')
    print(f"Скважин: {len(rows)}; слоёв: {sum(len(row['layers']) for row in rows)}")
    print(f"Откройте {args.output_dir/'result.xlsx'} и книгу result_проверка.xlsx")
    print('Отметки и названия предложены моделью и требуют сверки; пустые массивы не подтверждают отсутствие слоёв.')


if __name__ == '__main__':
    main()
