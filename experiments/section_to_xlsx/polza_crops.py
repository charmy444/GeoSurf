#!/usr/bin/env python3
"""Experimental: send a section, a selected legend, and axis candidate crops."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.request

from PIL import Image, ImageDraw
from axis_detection import detect_axes
from polza_legend import PROMPT, image_part, load_key, prepare_rows
from review_warnings import build_review_report
from spike import export


def normalize_layer_reviews(rows):
    """Keep a model's candidate visible, without treating it as confirmed."""
    suffix = 'Необходима ручная проверка'
    for well in rows:
        for layer in well.get('layers', []):
            name = layer.get('description')
            if not isinstance(name, str) or not name.strip():
                name = 'Порода не определена'
                review = True
            else:
                name = name.strip()
                review = layer.get('needs_review') is not False or bool(layer.get('disputed'))
            if layer.get('boundary_needs_review') is True:
                layer['notes'] = str(layer.get('notes') or '') + ' Положение или тип границы слоя требует проверки.'
            if review and suffix.lower() not in name.lower():
                name = name.rstrip('. ') + '. ' + suffix
            layer['description'] = name
            if layer.get('disputed'):
                value = layer.get('bottom_elevation_m')
                layer['notes'] = str(layer.get('notes') or '') + f' Спорная отметка подошвы: {value}; проверить.'
                layer['bottom_elevation_m'] = None
                layer['disputed'] = False


def extract_legend_numbers(text):
    """Only accept a number tied to the legend reference, never the title block."""
    pattern = re.compile(
        r'(?:условн\w*|ycno\w*)\s+(?:обознач\w*|o603\w*)'
        r'[^\d]{0,40}?(?:прил(?:ожени[ея])?|pus|puc|npun)[.\s№:]*([0-9]{1,3})\b([^\n]*)',
        re.IGNORECASE,
    )
    numbers = set()
    for match in pattern.finditer(text):
        numbers.add(int(match.group(1)))
        numbers.update(int(n) for n in re.findall(r'\b\d+\b', match.group(2)))
    return numbers


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image', required=True, type=Path)
    p.add_argument('--legend', type=Path, help='явная легенда вместо автоматического выбора')
    p.add_argument('--legend-dir', type=Path, default=Path('outputs/legend_catalog'))
    p.add_argument('--output-dir', required=True, type=Path)
    p.add_argument('--model', default='openai/gpt-6.1-terra')
    p.add_argument('--prepare-only', action='store_true')
    args = p.parse_args()
    if not args.image.is_file() or (args.legend and not args.legend.is_file()):
        p.error('Разрез или указанная легенда не найдены')
    if args.output_dir.exists():
        p.error('Каталог результата уже существует; укажите новый')
    if not args.prepare_only and not load_key():
        p.error('Укажите POLZA_API_KEY в .env или окружении')
    args.output_dir.mkdir(parents=True)
    with Image.open(args.image) as source:
        image = source.convert('RGB')
    # The reference usually sits near the bottom, sometimes outside the title block.
    ref = image.crop((0, int(image.height*.68), image.width, image.height))
    ref_path = args.output_dir / 'legend_reference.png'
    ref.save(ref_path)
    try:
        ocr = subprocess.run(['tesseract', str(ref_path), 'stdout', '-l', 'rus+eng', '--psm', '11'],
                             capture_output=True, text=True, timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        ocr = 'OCR недоступен или не завершился.'
    (args.output_dir/'legend_ocr.txt').write_text(ocr, encoding='utf-8')
    numbers = extract_legend_numbers(ocr)
    if args.legend:
        legend = args.legend
        print(f'Легенда задана вручную: {legend}; OCR нашёл ссылки: {sorted(numbers)}', flush=True)
    elif len(numbers) != 1:
        raise SystemExit(f'Не удалось однозначно определить ссылку на легенду: {sorted(numbers)}. '
                         f'Запрос не отправлен. Проверьте {args.output_dir}/legend_reference.png и legend_ocr.txt; '
                         'можно повторить с --legend и новой папкой результата.')
    else:
        number = next(iter(numbers))
        legend = args.legend_dir / f'appendix-{number}.jpg'
        if not legend.is_file():
            raise SystemExit(f'Найдена ссылка на приложение {number}, но файла {legend} нет. Запрос не отправлен.')
        print(f'OCR: приложение {number}; выбрана легенда {legend}. Сверьте номер и комплект.', flush=True)
    axes = detect_axes(image)
    all_axes = list(axes.candidates) + list(axes.review)
    all_axes.sort(key=lambda a: (a.y_start//max(1,image.height//4), a.x_start))
    overlay = image.copy()
    draw = ImageDraw.Draw(overlay)
    crop_paths = []
    items = []
    for i, a in enumerate(all_axes, 1):
        margin_x = max(120, int(image.width*.065))
        margin_y = max(100, int((a.y_end-a.y_start)*.30))
        box = (max(0, min(a.x_start,a.x_end)-margin_x), max(0,a.y_start-margin_y),
               min(image.width,max(a.x_start,a.x_end)+margin_x), min(image.height,a.y_end+margin_y))
        path = args.output_dir/f'candidate-{i:02}.png'
        image.crop(box).save(path)
        draw.rectangle(box, outline='magenta', width=5)
        draw.text((box[0]+5,box[1]+5), str(i), fill='magenta', stroke_width=2, stroke_fill='white')
        crop_paths.append(path)
        items.append({'candidate': i, 'box': box, 'axis': asdict(a)})
    overlay.thumbnail((2200,1400))
    overlay.save(args.output_dir/'candidates.png')
    (args.output_dir/'candidates.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Найдено кандидатов: {len(axes.candidates)}, дополнительно на проверку: {len(axes.review)}.', flush=True)
    if args.prepare_only:
        print(f'Подготовка без запроса закончена: {args.output_dir}')
        return
    prompt = PROMPT + '''\nИзображения идут так: сначала полный разрез, затем предоставленная легенда, далее нумерованные фрагменты кандидатов. Фрагменты могут повторяться, содержать не скважину или не охватить все скважины. Независимо проверь полный разрез, в том числе отдельно расположенные части; объедини результат без дубликатов, не ограничивайся кандидатами. Обрабатывай все скважины. Учитывай только реальные контакты пород: пересечение ствола с каротажной кривой, цветом, условным знаком, горизонтальной отметкой или контуром оруденения не является сменой слоя. На каждой скважине посчитай именно слои от устья до забоя. Если сомневаешься в числе слоёв или породе, сохрани варианты в notes и не придумывай. Легенда выбрана извне и может быть неверной; проверь соответствие. Укажи в notes пропуски и сомнения. Не применяй горизонтальный масштаб к вертикали.''' 
    prompt += '''\nПравила для каждого слоя, имеющие приоритет над противоречащими указаниями выше: найди условный знак слоя на разрезе и соответствующую ему подпись в приложенной легенде. В description перепиши эту подпись дословно и полностью, без сокращений и перефразирования: если в одной подписи перечислены несколько подтипов под номерами, включи все подпункты целиком, не заменяй полное описание одним названием. Не переписывай в description соседние обозначения. Применяй это правило к любой переданной легенде.
Поле needs_review относится только к определению породы и обязательно для каждого слоя: верни false, когда условный знак соответствует легенде и порода ясна. Верни true, только когда знак неразборчив, допускает несколько разных пород или в легенде нет подходящего обозначения; выбери наиболее обоснованное предполагаемое название и объясни сомнение и альтернативы в notes. Если даже предположить породу по видимым признакам невозможно, верни description=null и needs_review=true. Не добавляй фразу о ручной проверке самостоятельно: её при необходимости добавит программа. Приблизительная отметка, штриховой предполагаемый контакт и неизвестный подтип в полной подписи сами по себе не делают определение породы спорным. Если сомневаешься в положении или типе границы, отдельно верни boundary_needs_review=true и поясни это в notes; если не сомневаешься, верни boundary_needs_review=false.
Легенда различает сплошной установленный и пунктирный предполагаемый контакт пород. Учитывай оба как границы и перечисляй слои по обе стороны, когда линия является контактом пород и пересекает ствол; в notes укажи предполагаемый характер такого контакта. Не путай его с пунктирным разломом, отметкой горизонта, линией воды, каротажа или рудного контура. Если положение контакта определить нельзя, не выдумывай отметку. Различай близкие знаки, включая граниты с крестами и кору выветривания со знаком волны между крестами.'''
    prompt += '''\nНа листе могут быть несколько профилей, разрывы и близкие скважины. Для каждого профиля сохрани название в notes скважины. Наклонные линии разломов, рамки и каротажные кривые не являются скважинами. Синяя линия может обозначать не воду, а мерзлоту: уточняй по легенде.
Для каждой скважины верни в ore_intervals ВСЕ отдельные подписанные или видимые интервалы, а не только первый. Подпись из пяти чисел связывай со скважиной: первые два числа — глубины кровли и подошвы от устья, четвёртое — содержание урана в процентах. Не объединяй непересекающиеся интервалы. Цвет контура, порог контура по легенде и содержание подписанного интервала — разные признаки: красный цвет не доказывает содержание >=0.01%, например в легенде может быть порог 0.005%. category = gte_0_01 только если содержание >=0.01% непосредственно указано для этого интервала или легенда и контур позволяют уверенно это установить; below_0_01 только если подтверждено содержание ниже 0.01%, иначе null. Укажи в notes цвет, источник и расхождения. Если граница или категория неясна, сохрани известные данные и null для неизвестного, не подставляй ноль. Не считай зелёную кривую каротажа рудным контуром.'''
    prompt += '''\nДля каждого интервала дополнительно верни legend_label: краткое название группы столбцов по реально пересечённому контуру и его описанию в переданной легенде. Для одной категории используй одинаковое название во всех скважинах. Укажи важные условия легенды: порог и знак сравнения, метропроцент, проницаемость, предполагаемый характер — когда они есть. Примеры возможных названий, не справочник и не основание назначать категорию: «Рудное тело, бортовое содержание 0,01%», «Ореол урана менее 0,01%», «Рудное тело, бортовое содержание урана > 0,005%», «Предполагаемое рудное тело». Значения и формулировки бери только из выбранной легенды. Отдельно в notes сохрани полное описание условного знака, цвет и тип линии, а также содержание и метропроцент из подписи, если прочитаны. Не смешивай порог контура с содержанием интервала и не делай вывод о конкретной категории только по цвету или номеру приложения. Для подписанного интервала без надёжной связи с контуром используй название «Подписанный урановый интервал — контур не определён» и объясни это в notes; не выдавай его за зелёный или красный контур. При сомнении сохрани данные и отметь необходимость проверки.'''
    prompt += '''\nДополнительные примеры возможных формулировок: «Рудное тело, бортовое содержание урана 0,01%, метропроцент 0,075 м% и более», «Рудное тело, бортовое содержание урана 0,01%, метропроцент менее 0,075 м%», «Рудное тело в проницаемых породах, бортовое содержание 0,01%», «Рудное тело в непроницаемых породах, бортовое содержание 0,01%», «Предполагаемый ореол урана менее 0,01%», «Рудное тело: среднее содержание от 0,005% до 0,01%, метропроцент менее 0,075 м%», «Рудное тело с содержанием более 0,01%, включая объединённые интервалы со средним содержанием свыше 0,005% при метропроценте более 0,075 м%». Это только примеры: точное определение и условия проверяй по приложенной легенде, не переносить между комплектами.'''
    prompt += '''\nДополнительно к notes и wells верни в корне JSON массив warnings с отдельным объектом для каждого обнаруженного сомнения, пропуска, неразборчивой подписи, возможной опечатки или несоответствия. Это замечания для ручной проверки, а не утверждения о достоверной ошибке. Каждый объект содержит: scope (section, well, layer или ore_interval), well_index (номер объекта в массиве wells, начиная с 1, либо null), well_number (строка ровно как number в wells либо null), layer_index (номер слоя в массиве layers от 1 либо null), interval_index (номер в ore_intervals от 1 либо null), field (имя конкретного поля либо null), type (unreadable, possible_typo, uncertain_rock, uncertain_boundary, missing_data, conflicting_evidence, legend_mismatch или other), message (краткое конкретное объяснение на русском). Для section все индексы и номер скважины null; для well укажи well_index и well_number; для layer или ore_interval дополнительно соответствующий индекс. Если расположение неизвестно, не придумывай его и оставь null. Не объединяй разные проблемы, не заменяй существующие notes или needs_review, не придумывай опечатки или данные. Если проблем не обнаружено, верни warnings: [].'''
    content = [{'type':'text','text':prompt}, {'type':'text','text':'Полный разрез'}, image_part(args.image),
               {'type':'text','text':'Легенда, кандидат'}, image_part(legend)]
    for index,path in enumerate(crop_paths,1):
        content.extend([{'type':'text','text':f'Кандидат {index}'},image_part(path)])
    body = {'model':args.model,'messages':[{'role':'user','content':content}],
            'response_format':{'type':'json_object'},'max_tokens':12000,'temperature':0}
    request=urllib.request.Request('https://polza.ai/api/v1/chat/completions',data=json.dumps(body).encode(),
                                   headers={'Authorization':'Bearer '+load_key(),'Content-Type':'application/json'})
    start=time.monotonic()
    print('Отправлен один платный запрос; ждём ответ до 300 секунд.',flush=True)
    try:
        with urllib.request.urlopen(request,timeout=300) as response:
            payload=json.load(response)
    except (urllib.error.URLError, TimeoutError) as error:
        raise SystemExit(f'Ошибка запроса: {type(error).__name__}. Перед повтором проверьте историю запросов и баланс.')
    choice=payload['choices'][0]
    result_text=choice['message'].get('content')
    metadata={'model':payload.get('model'),'elapsed_s':round(time.monotonic()-start,1),
              'finish_reason':choice.get('finish_reason'),'usage':payload.get('usage'),'message':result_text}
    (args.output_dir/'result.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    if choice.get('finish_reason') != 'stop':
        raise SystemExit('Ответ неполный, Excel не создан. Ответ сохранён в result.json.')
    try:
        model_result = json.loads(result_text)
        rows=prepare_rows(model_result)
        report = build_review_report(model_result)
        normalize_layer_reviews(rows)
        (args.output_dir/'recognized.json').write_text(json.dumps({'rows':rows},ensure_ascii=False,indent=2),encoding='utf-8')
        (args.output_dir/'warnings.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        export(rows,args.output_dir/'result.xlsx',args.image,include_unconfirmed_ore=True,
               include_all_ore_sheet=True,require_ore_percent=True,mark_unknown=True)
    except (ValueError,TypeError,KeyError) as error:
        raise SystemExit(f'Ответ сохранён, но Excel не создан: {error}')
    print(f"Ответ: {len(rows)} скважин, {sum(len(r['layers']) for r in rows)} слоёв; {metadata['elapsed_s']} с; usage={metadata['usage']}")
    if len(rows) != len(axes.candidates):
        print('ВНИМАНИЕ: число скважин не совпадает с количеством кандидатов. Сверьте полный разрез и candidates.png.')
    print(f'Результат: {args.output_dir}/result.xlsx; контроль: result_проверка.xlsx')
    print('Сверьте все скважины, слои и легенду с оригиналом; результат не подтверждён.')


if __name__ == '__main__':
    main()
