"""Read labels near geometric well candidates and export two local workbooks."""
import argparse
import base64
from dataclasses import asdict
import json
import math
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.request

import numpy as np
from PIL import Image, ImageOps

from axis_detection import detect_axes
from contacts import contact_candidates
from geometry import WellAxis
from scan_geometry import image_digest
from spike import FIELDS, WELL_SCHEMA, audit_path, export, ocr


MODEL_PROMPT = (
    "Прочитай четыре подписи ОДНОЙ скважины по центру вырезки. "
    "number — полный номер над отметкой устья. mouth_elevation_m — отметка над "
    "треугольником. groundwater_depth_m — синяя глубина рядом со стрелкой, "
    "0.0 тоже допустимо. total_depth_m — число под нижней чёрной засечкой. "
    "Если подпись не видна или находится у другой скважины, верни null. Не вычисляй."
)
NUMBER = re.compile(r"[0-9]{2,12}[a-zA-Zа-яА-ЯёЁ]?")
DECIMAL = re.compile(r"[+-]?[0-9]{1,6}[.,:][0-9]{1,3}")


def valid_value(field, value):
    if field == 'number':
        if isinstance(value, str) and NUMBER.fullmatch(value.strip()):
            return value.strip()
        return None
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    if field == 'groundwater_depth_m' and value < 0:
        return None
    if field == 'total_depth_m' and value <= 0:
        return None
    return value


def reconcile(index, ocr_values, vision_values):
    row = {'crop_index': index, 'field_evidence': {}}
    for field in FIELDS:
        ocr_value = valid_value(field, ocr_values.get(field))
        vision_value = valid_value(field, vision_values.get(field))
        if ocr_value is None and vision_value is None:
            status = 'Нет чтения'
        elif ocr_value is None or vision_value is None:
            status = 'Один источник'
        elif ocr_value != vision_value:
            status = 'Расхождение'
        else:
            status = 'Совпали'
        row[field] = ocr_value if status == 'Совпали' else None
        row['field_evidence'][field] = {'ocr': ocr_value, 'vision': vision_value, 'status': status}
    mouth = row['mouth_elevation_m']
    water = row['groundwater_depth_m']
    depth_evidence = row['field_evidence']['total_depth_m']
    if water is not None and any(depth is not None and water > depth
                                 for depth in (depth_evidence['ocr'], depth_evidence['vision'])):
        row['field_evidence']['groundwater_depth_m']['status'] = 'Глубже забоя'
        row['groundwater_depth_m'] = water = None
    row['groundwater_elevation_m'] = round(mouth - water, 3) if mouth is not None and water is not None else None
    return row


def text_words(path, mode):
    words = []
    for entry in ocr(path, psm=mode):
        text = entry['text'].strip(" \"'[]()")
        if not text:
            continue
        words.append({
            'text': text, 'confidence': float(entry['conf']),
            'x': int(entry['left']) + int(entry['width']) / 2,
            'y': int(entry['top']) + int(entry['height']) / 2,
            'width': int(entry['width']), 'height': int(entry['height']),
        })
    return words


def decimal(token):
    if DECIMAL.fullmatch(token):
        return float(token.replace(',', '.').replace(':', '.'))
    return None


def water_labels(words, axis_at_y, shaft_length):
    readings = set()
    for word in words:
        if decimal(word['text']) is None or abs(word['x'] - axis_at_y(word['y'])) >= shaft_length * .15:
            continue
        token = word['text']
        left = word['x'] - word['width'] / 2
        # Tesseract can split a blue label into neighbouring tokens, e.g. "1" and "4.0".
        prefixes = [
            other['text'] for other in words
            if other['text'].isascii() and other['text'].isdigit()
            and abs(other['y'] - word['y']) < word['height'] * .25
            and 0 <= left - (other['x'] + other['width'] / 2) <= word['height'] * .25
        ]
        if len(prefixes) == 1:
            token = prefixes[0] + token
        value = decimal(token)
        if value is not None and value >= 0:
            readings.add(value)
    return readings


def has_blue_ink(word, mask):
    x, y = word['x'], word['y']
    half_width, half_height = word['width'] / 2, word['height'] / 2
    bounds = (max(0, round(x - half_width)), max(0, round(y - half_height)),
              min(mask.width, round(x + half_width)), min(mask.height, round(y + half_height)))
    if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
        return False
    return (np.asarray(mask.crop(bounds)) < 128).mean() > .045


def head_pair(words, x_axis, y_axis, width, length):
    pairs = []
    for lower in words:
        elevation = decimal(lower['text'])
        if elevation is None or abs(lower['x'] - x_axis) > width * .30:
            continue
        for upper in words:
            gap = lower['y'] - upper['y']
            if not (NUMBER.fullmatch(upper['text']) and 5 < gap < length * .18
                    and abs(upper['x'] - lower['x']) < width * .16):
                continue
            # The pair is centred on the shaft; favour the one near its head.
            score = (upper['confidence'] + lower['confidence']) / 2
            score -= 110 * abs(lower['x'] - x_axis) / width
            score -= 35 * abs(lower['y'] - y_axis) / length
            pairs.append((score, upper, elevation))
    return max(pairs, key=lambda pair: pair[0], default=(0, None, None))[1:]


def depth_candidate(words, x_axis, y_axis, width, length):
    choices = []
    for word in words:
        depth = decimal(word['text'])
        if depth is None or depth <= 0 or abs(word['x'] - x_axis) > width * .33:
            continue
        score = word['confidence'] - 110 * abs(word['x'] - x_axis) / width
        score -= 100 * abs(word['y'] - y_axis) / length
        if word['y'] < y_axis:
            score -= 8
        choices.append((score, depth))
    return max(choices, default=(0, None))[1]


def blue_mask(image):
    pixels = np.asarray(image.convert('RGB'), dtype=np.int16)
    red, green, blue = pixels.transpose(2, 0, 1)
    blue_ink = (blue - red > 40) & (green - red > 20)
    return Image.fromarray(np.where(blue_ink, 0, 255).astype('uint8'))


def isolate_blue_labels(mask, axis_at_y, shaft_length):
    """Keep disconnected glyphs near the axis and discard the blue contour."""
    ink = np.asarray(mask) < 128
    unvisited = set(zip(*np.nonzero(ink)))
    output = np.full(ink.shape, 255, dtype=np.uint8)
    neighbors = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy]
    while unvisited:
        seed = unvisited.pop()
        queue = [seed]
        component = [seed]
        while queue:
            y, x = queue.pop()
            for dy, dx in neighbors:
                point = (y + dy, x + dx)
                if point in unvisited:
                    unvisited.remove(point)
                    queue.append(point)
                    component.append(point)
        if len(component) < 2:
            continue
        ys, xs = zip(*component)
        center_y, center_x = (min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2
        if (max(xs) - min(xs) < shaft_length * .085
                and max(ys) - min(ys) < shaft_length * .09
                and abs(center_x - axis_at_y(center_y)) < shaft_length * .15):
            output[ys, xs] = 0
    cleaned = Image.fromarray(output)
    box = ImageOps.invert(cleaned).getbbox()
    return cleaned.crop(box) if box else None


def zoomed_digit_reads(image, path, modes, allow_decimal=True):
    image = ImageOps.expand(image.convert('L'), border=12, fill=255)
    image.resize((image.width * 2, image.height * 2)).save(path)
    whitelist = '0123456789.' if allow_decimal else '0123456789'
    readings = []
    for mode in modes:
        response = subprocess.run(
            ['tesseract', str(path), 'stdout', '-l', 'eng', '--psm', str(mode),
             '-c', f'tessedit_char_whitelist={whitelist}'],
            check=True, capture_output=True, text=True,
        )
        readings.append(response.stdout.strip())
    return readings


def crop_limits(axis, axes, image_width, half):
    left = max(0, round(min(axis.x_start, axis.x_end) - half))
    right = min(image_width, round(max(axis.x_start, axis.x_end) + half))
    for other in axes:
        if other is axis or min(axis.y_end, other.y_end) <= max(axis.y_start, other.y_start):
            continue
        if max(other.x_start, other.x_end) < min(axis.x_start, axis.x_end):
            left = max(left, (max(other.x_start, other.x_end) + min(axis.x_start, axis.x_end)) // 2)
        if min(other.x_start, other.x_end) > max(axis.x_start, axis.x_end):
            right = min(right, (min(other.x_start, other.x_end) + max(axis.x_start, axis.x_end)) // 2)
    return left, right


def read_vision(path, model):
    payload = {
        'model': model, 'stream': False, 'format': WELL_SCHEMA,
        'options': {'temperature': 0, 'num_ctx': 8192, 'num_predict': 300},
        'messages': [{'role': 'user', 'content': MODEL_PROMPT,
                      'images': [base64.b64encode(path.read_bytes()).decode('ascii')]}],
    }
    request = urllib.request.Request(
        'http://127.0.0.1:11434/api/chat', data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        result = json.load(response)
    if result.get('done_reason') != 'stop':
        raise ValueError(f"Ollama: ответ завершился с причиной {result.get('done_reason')}")
    result = json.loads(result['message']['content'])
    if not isinstance(result, dict):
        raise ValueError('Ожидался JSON-объект одной скважины')
    return {field: valid_value(field, result.get(field)) for field in FIELDS}


def save_region(image, box, path):
    region = image.crop(tuple(round(value) for value in box))
    region.save(path)
    return region


def read_crop(image, axis, axes, index, evidence, model):
    width, height = image.size
    length = max(axis.y_end - axis.y_start, 30)
    half = max(min(length * .32, width * .055), width * .018)
    left, right = crop_limits(axis, axes, width, half)
    top = max(0, round(axis.y_start - length * .34))
    bottom = min(height, round(axis.y_end + length * .27))
    crop_dir = evidence / f'candidate-{index:02d}'
    crop_dir.mkdir()
    crop_path = crop_dir / 'context.png'
    crop = save_region(image, (left, top, right, bottom), crop_path)
    head_y, foot_y = axis.y_start - top, axis.y_end - top
    head_x, foot_x = axis.x_start - left, axis.x_end - left

    head_bottom = min(crop.height, round(head_y + length * .16))
    head_path = crop_dir / 'head.png'
    crop.crop((0, 0, crop.width, head_bottom)).save(head_path)
    head_tokens = text_words(head_path, 11)
    id_word, elevation = head_pair(head_tokens, head_x, head_y, crop.width, length)
    number = id_word['text'] if id_word is not None else None
    alternatives = {}
    if id_word and number.isascii() and number.isdigit() and id_word['confidence'] < 85:
        x, y = id_word['x'], id_word['y']
        half_text = id_word['width'] * .65
        glyph_height = id_word['height']
        tight_head = crop.crop((max(0, round(x - half_text)), max(0, round(y - glyph_height * .70)),
                                min(crop.width, round(x + half_text)), min(head_bottom, round(y + glyph_height * .55))))
        second = zoomed_digit_reads(tight_head, crop_dir / 'number-zoom.png', (7, 13), allow_decimal=False)
        alternatives['number'] = [number, *second]
        if second[0] == second[1] and NUMBER.fullmatch(second[0]) and len(second[0]) == len(number):
            number = second[0]

    foot_top = max(0, round(foot_y - length * .24))
    foot_path = crop_dir / 'foot.png'
    crop.crop((0, foot_top, crop.width, crop.height)).save(foot_path)
    foot_tokens = text_words(foot_path, 11)
    depth = depth_candidate(foot_tokens, foot_x, foot_y - foot_top, crop.width, length)
    if depth is None:
        def below_foot(top_offset):
            return crop.crop((max(0, round(foot_x - length * .10)), max(0, round(foot_y + length * top_offset)),
                              min(crop.width, round(foot_x + length * .10)),
                              min(crop.height, round(foot_y + length * .105))))

        for variant, offset in enumerate((0, -.025), 1):
            second = zoomed_digit_reads(below_foot(offset), crop_dir / f'foot-zoom-{variant}.png', (6, 11))
            alternatives[f'foot_{variant}'] = second
            if second[0] == second[1] and decimal(second[0]) is not None:
                depth = decimal(second[0])
                break

    water_path = crop_dir / 'water.png'
    water_mask = blue_mask(crop)
    # Clip after the foot to exclude the coloured calibration bars below the shaft.
    water_mask = water_mask.crop((0, 0, crop.width, min(crop.height, round(foot_y + length * .05))))
    water_mask.save(water_path)
    water_tokens = text_words(water_path, 11)
    def axis_at_y(y):
        return float(np.interp(y, [head_y, foot_y], [head_x, foot_x]))

    candidates = water_labels(water_tokens, axis_at_y, length)
    water = next(iter(candidates)) if len(candidates) == 1 else None
    cleaned_water = isolate_blue_labels(water_mask, axis_at_y, length)
    if cleaned_water is not None:
        second = zoomed_digit_reads(cleaned_water, crop_dir / 'water-zoom.png', (7, 11))
        alternatives['water'] = second
        first_value, second_value = map(decimal, second)
        if first_value is not None and first_value == second_value:
            water = first_value if water in (None, first_value) else None
        elif (first_value is not None or second_value is not None) and water not in (first_value, second_value):
            water = None
    if water is None:
        # A mask can cut a faint glyph. Retry on the original colours and
        # check the recognised token's footprint for blue ink.
        original_words = [word for word in text_words(crop_path, 11) if has_blue_ink(word, water_mask)]
        original_readings = water_labels(original_words, axis_at_y, length)
        alternatives['water_original'] = sorted(original_readings)
        if len(original_readings) == 1:
            raw_value = next(iter(original_readings))
            if not candidates or raw_value in candidates:
                water = raw_value
    ocr_values = dict(zip(FIELDS, (number, elevation, water, depth)))

    problem = None
    try:
        vision_values = read_vision(crop_path, model)
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as error:
        vision_values = {}
        problem = str(error)
    row = reconcile(index, ocr_values, vision_values)
    if problem:
        row['recognition_error'] = problem
    detail = {'axis': vars(axis), 'crop_box_px': [left, top, right, bottom],
              'ocr_tokens': {'head': head_tokens, 'water': water_tokens, 'foot': foot_tokens},
              'ocr_water_candidates': sorted(candidates), 'extra_ocr_passes': alternatives,
              'result_before_duplicate_check': row}
    (crop_dir / 'evidence.json').write_text(json.dumps(detail, ensure_ascii=False, indent=2))
    return row


def drop_duplicate_numbers(rows):
    seen = {}
    for row in rows:
        if row['number'] is not None:
            seen.setdefault(row['number'], []).append(row)
    for group in seen.values():
        if len(group) < 2:
            continue
        for row in group:
            row['field_evidence']['number']['status'] = 'Номер повторился у нескольких осей'
            for field in (*FIELDS, 'groundwater_elevation_m'):
                row[field] = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--geometry', type=Path, help='optional axis candidates from scan_geometry.py')
    parser.add_argument('--calibration', type=Path, help='optional JSON with verified well pixel anchors')
    parser.add_argument('--model', default='qwen3-vl:8b-instruct', help='model on local Ollama')
    args = parser.parse_args()
    if args.output.exists() or audit_path(args.output).exists():
        parser.error('Выберите новый путь для Excel')
    evidence = args.output.with_name(args.output.stem + '_фрагменты')
    if evidence.exists():
        parser.error('Папка фрагментов уже существует')
    with Image.open(args.image) as original:
        image = original.convert('RGB')
    if args.geometry:
        geometry = json.loads(args.geometry.read_text())
        if geometry.get('image_size_px') != list(image.size):
            parser.error('Размер изображения не совпадает с JSON геометрии')
        digest = geometry.get('source_sha256')
        if digest and digest != image_digest(args.image):
            parser.error('Пиксельные координаты относятся к другому файлу')
        axes = [WellAxis(**{key: axis[key] for key in WellAxis.__dataclass_fields__})
                for axis in geometry['axis_candidates']]
        deferred = geometry.get('axes_for_review', [])
    else:
        scan = detect_axes(image)
        axes = scan.candidates
        deferred = [asdict(axis) for axis in scan.review]
    calibrations = json.loads(args.calibration.read_text()) if args.calibration else {}
    if not isinstance(calibrations, dict) or any(not isinstance(value, dict) for value in calibrations.values()):
        parser.error('Калибровка должна быть объектом с параметрами по номеру скважины')
    for axis in axes:
        if (any(type(value) is not int for value in (axis.x_start, axis.x_end, axis.y_start, axis.y_end))
                or not (0 <= axis.x_start < image.width and 0 <= axis.x_end < image.width
                        and 0 <= axis.y_start < axis.y_end <= image.height)):
            parser.error('JSON содержит некорректную ось')
    evidence.mkdir(parents=True)
    print(f'Найдено кандидатов осей: {len(axes)}', flush=True)
    rows = []
    for index, axis in enumerate(axes, 1):
        rows.append(read_crop(image, axis, axes, index, evidence, args.model))
        number = rows[-1]['number'] or 'проверить'
        print(f'{index}/{len(axes)}: {number}', flush=True)
    drop_duplicate_numbers(rows)
    for row in rows:
        calibration = calibrations.get(row['number'])
        if calibration is not None:
            axis = axes[row['crop_index'] - 1]
            slack = max(6, round(image.width * .012))
            try:
                if abs(calibration['x'] - axis.x_start) > slack:
                    raise ValueError('Калибровка относится к другой оси')
                row['geometry_candidates'] = [asdict(candidate) for candidate in contact_candidates(image, **calibration)]
            except (KeyError, TypeError, ValueError) as error:
                row['geometry_error'] = str(error)
    result = {'rows': rows, 'deferred_axes': deferred, 'source_sha256': image_digest(args.image)}
    (evidence / 'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    export(rows, args.output, args.image)


if __name__ == '__main__':
    main()
