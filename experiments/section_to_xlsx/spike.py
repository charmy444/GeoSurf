#!/usr/bin/env python3
"""Experimental offline-assisted extraction; every output requires human review."""
import argparse
import base64
import csv
import io
import json
import math
from pathlib import Path
import subprocess
import tempfile
import urllib.request

from PIL import Image
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

FIELDS = ['number', 'mouth_elevation_m', 'groundwater_depth_m', 'total_depth_m']
WELL_SCHEMA = {'type':'object', 'properties': {
    'number': {'type':['string','null']},
    **{f:{'type':['number','null']} for f in FIELDS[1:]}
}, 'required': FIELDS}
SCHEMA = {'type':'object', 'properties': {'wells': {'type':'array','items':WELL_SCHEMA}}, 'required':['wells']}
PROMPT = ('Найди скважины на геологическом разрезе. Для каждой прочитай номер над стволом, '
          'абсолютную отметку устья под номером, синюю глубину до воды и глубину забоя внизу ствола. '
          'Только фактически видимые значения, не угадывай; неизвестное значение null. Верни JSON.')

def find_label(number, words, height, known_numbers=()):
    number=str(number)
    eligible=[w for w in words if int(w['top']) < height * .48]
    exact=[w for w in eligible if w['text']==number]
    if exact:
        return dict(min(exact,key=lambda w:int(w['top'])),match='exact')
    # Only use a unique one-character OCR candidate not identified as another well.
    if not known_numbers: return None
    candidates=[w for w in eligible if w['text'].isdigit() and len(w['text'])==len(number)
                and w['text'] not in known_numbers
                and sum(a!=b for a,b in zip(w['text'],number))==1]
    return dict(candidates[0],match='approximate') if len(candidates)==1 else None

def build_rows(global_wells, local_wells, ocr_by_well):
    rows = []
    for first in global_wells:
        number = first.get('number')
        local = local_wells.get(str(number))
        conflicts = [field for field in FIELDS if local and first.get(field) != local.get(field)]
        agreed = bool(local) and not conflicts and all(first.get(f) is not None for f in FIELDS)
        row = dict(first)
        row.update(groundwater_elevation_m=(round(first['mouth_elevation_m'] - first['groundwater_depth_m'], 3) if agreed else None),
                   conflicts=conflicts, review=True, ocr=ocr_by_well.get(str(number), ''), local=local)
        rows.append(row)
    return rows

def ask(image_bytes, prompt=PROMPT):
    payload = {'model':'qwen3-vl:8b-instruct', 'stream':False, 'format':SCHEMA,
               'options':{'temperature':0,'num_ctx':8192,'num_predict':1200},
               'messages':[{'role':'user','content':prompt,'images':[base64.b64encode(image_bytes).decode()]}]}
    req=urllib.request.Request('http://127.0.0.1:11434/api/chat', data=json.dumps(payload).encode(), headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=600) as response:
        response_data=json.load(response)
    if response_data.get('done_reason') != 'stop':
        raise ValueError('Модель не завершила ответ: '+str(response_data.get('done_reason')))
    result=json.loads(response_data['message']['content'])
    wells = result.get('wells')
    if not isinstance(wells, list): raise ValueError('Неверный формат ответа модели')
    seen = set()
    for well in wells:
        if not isinstance(well, dict) or any(f not in well for f in FIELDS):
            raise ValueError('Не все поля скважины присутствуют в ответе модели')
        number = well['number']
        if number is not None and (not isinstance(number, str) or not number.strip() or number in seen):
            raise ValueError('Некорректный или повторяющийся номер скважины')
        seen.add(number)
        for field in FIELDS[1:]:
            v = well[field]
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)):
                raise ValueError('Некорректное числовое значение: ' + field)
    return wells

def ocr(image_path, psm=11):
    command=['tesseract',str(image_path),'stdout','-l','eng','--psm',str(psm),'tsv']
    result=subprocess.run(command,check=True,capture_output=True,text=True)
    return list(csv.DictReader(io.StringIO(result.stdout),delimiter='\t'))

def output_headers(layer_count):
    return (["Номер скважины", "Абсолютная отметка устья", "Абсолютная отметка уровня подземных вод"]
            + [name for n in range(1, layer_count + 1)
               for name in (f"Абсолютная отметка подошвы слоя {n}", f"Описание слоя {n}")]
            + ["Урановые оруднения с бортовым содержанием 0.01% и более", None])

def audit_path(output):
    return output.with_name(output.stem + '_проверка.xlsx')

def legend_interval_valid(interval, row):
    top, bottom = interval.get('top_depth_m'), interval.get('bottom_depth_m')
    depth = row.get('total_depth_m')
    return (not interval.get('disputed') and 'number' not in row.get('conflicts', [])
            and all(type(value) in (int, float) and math.isfinite(value) for value in (top, bottom))
            and 0 <= top < bottom
            and (depth is None or (type(depth) in (int, float) and math.isfinite(depth) and bottom <= depth)))

def selected_main_interval(row, include_unconfirmed_ore, require_ore_percent):
    eligible = []
    for interval in row.get('ore_intervals') or []:
        percent = interval.get('percent')
        if (interval.get('category') != 'gte_0_01' or not legend_interval_valid(interval, row)
                or (percent is None and require_ore_percent)
                or (percent is not None and (type(percent) not in (int, float)
                    or not math.isfinite(percent) or not .01 <= percent <= 100))
                or (interval.get('confirmed') is not True and not include_unconfirmed_ore)):
            continue
        eligible.append(interval)
    return min(eligible, key=lambda item: item['top_depth_m'], default=None)

def interval_legend_label(interval, mark_unknown):
    label = interval.get('legend_label')
    if isinstance(label, str) and label.strip():
        return label.strip()
    return 'Урановый интервал — необходима ручная проверка' if mark_unknown else None

def export(rows, output, source, include_unconfirmed_ore=False, include_all_ore_sheet=False,
           require_ore_percent=False, mark_unknown=False):
    audit_output=audit_path(output)
    if output.exists() or audit_output.exists():
        raise FileExistsError('Выходной файл или файл проверки уже существует')
    book=Workbook(); sheet=book.active; sheet.title='Sheet1'
    layer_count = max((len(row.get('layers') or []) for row in rows), default=0)
    headers = output_headers(layer_count)
    legend_counts = {}
    for row in rows:
        counts = {}
        selected = selected_main_interval(row, include_unconfirmed_ore, require_ore_percent)
        for interval in row.get('ore_intervals') or []:
            label = interval_legend_label(interval, mark_unknown)
            if interval is not selected and label is not None and legend_interval_valid(interval, row):
                counts[label] = counts.get(label, 0) + 1
        for label, count in counts.items():
            legend_counts[label] = max(legend_counts.get(label, 0), count)
    for label, count in legend_counts.items():
        for index in range(count):
            headers.extend([label if index == 0 else f'{label} — интервал {index + 1}', None])
    sheet.append(headers)
    ore_column = 4 + 2 * layer_count
    sheet.merge_cells(start_row=1, start_column=ore_column, end_row=1, end_column=ore_column+1)
    sheet.cell(1, ore_column).comment = Comment(
        'Первый столбец — глубина кровли, второй — глубина подошвы, м от устья.', 'GeoSurf')
    for col in range(ore_column + 2, len(headers) + 1, 2):
        sheet.merge_cells(start_row=1, start_column=col, end_row=1, end_column=col + 1)
        sheet.cell(1, col).data_type = 's'
        sheet.cell(1, col).comment = Comment(
            'Первый столбец — глубина кровли, второй — глубина подошвы, м от устья. '
            'Название и интервалы предложены моделью; необходима проверка.', 'GeoSurf')
    audit=Workbook(); review=audit.active; review.title='Проверка'
    review.append(['Скважина','Поле','Вариант / описание','Источник или причина'])
    ore_sheet = audit.create_sheet('Оруденение')
    ore_sheet.append(['Скважина', 'Категория', 'Глубина кровли, м', 'Глубина подошвы, м',
                      'Отметка кровли, м', 'Отметка подошвы, м', 'Содержание, %', 'Статус', 'Источник'])
    for r in rows:
        number = r.get('number')
        canonical_number = (isinstance(number, str) and number.isascii() and number.isdigit()
                            and len(number) <= 15 and (len(number) == 1 or not number.startswith('0')))
        excel_number = int(number) if canonical_number else number
        conflicts = r.get('conflicts', [])
        values=[None if 'number' in conflicts else excel_number,
                None if 'mouth_elevation_m' in conflicts else r.get('mouth_elevation_m'),
                None if r.get('approximate_ocr_label') or any(f in conflicts for f in ('number','mouth_elevation_m','groundwater_depth_m')) else r.get('groundwater_elevation_m')]
        layers=r.get('layers') or []
        for layer in layers:
            if layer.get('disputed'):
                values.extend([None,None])
            else:
                values.extend([layer.get('bottom_elevation_m'),layer.get('description')])
        values.extend([None]*(2*(layer_count-len(layers))))
        first_ore = (None, None)
        first_ore_draft = False
        selected = selected_main_interval(r, include_unconfirmed_ore, require_ore_percent)
        intervals = r.get('ore_intervals') or []
        if not intervals:
            review.append([excel_number, 'Оруденение', None, 'Не извлечено: пустые ячейки не означают отсутствие'])
        eligible_intervals = []
        incomplete_intervals = []
        for interval in intervals:
            top = interval.get('top_depth_m')
            bottom = interval.get('bottom_depth_m')
            category = interval.get('category')
            valid = (category in ('below_0_01', 'gte_0_01')
                     and all(type(value) in (int, float) and math.isfinite(value) for value in (top, bottom))
                     and 0 <= top < bottom)
            if valid:
                eligible_intervals.append(interval)
            else:
                incomplete_intervals.append(interval)
                review.append([excel_number, 'Оруденение', json.dumps(interval, ensure_ascii=False),
                               'Неизвестная категория или границы: проверить'])
        for interval in sorted(eligible_intervals, key=lambda item: item['top_depth_m']):
            top = interval['top_depth_m']
            bottom = interval['bottom_depth_m']
            category = interval['category']
            mouth = values[1]
            depth = r.get('total_depth_m')
            percent = interval.get('percent')
            if percent is not None and (type(percent) not in (int, float) or not math.isfinite(percent) or not 0 <= percent <= 100):
                raise ValueError(f'Некорректное содержание для скважины {number}')
            category_conflict = percent is not None and ((percent >= .01) != (category == 'gte_0_01'))
            conflicting = (bool(interval.get('disputed')) or category_conflict
                           or (require_ore_percent and percent is None)
                           or (depth is not None and bottom > depth) or 'number' in conflicts)
            disputed = interval.get('confirmed') is not True or conflicting
            ore_sheet.append([excel_number, category, top, bottom,
                              round(mouth-top, 3) if mouth is not None else None,
                              round(mouth-bottom, 3) if mouth is not None else None,
                              percent, 'Проверить' if disputed else 'Подтверждён во входном JSON',
                              json.dumps(interval, ensure_ascii=False)])
            if interval is selected:
                first_ore = (top, bottom)
                first_ore_draft = disputed
                if disputed:
                    review.append([excel_number, 'Оруденение', f'{top}–{bottom}',
                                   'Предварительные значения в основной таблице; проверить по разрезу'])
        for interval in incomplete_intervals:
            ore_sheet.append([excel_number, interval.get('category'), interval.get('top_depth_m'),
                              interval.get('bottom_depth_m'), None, None, interval.get('percent'),
                              'Проверить', json.dumps(interval, ensure_ascii=False)])
        values.extend(first_ore)
        for label, count in legend_counts.items():
            matching = [interval for interval in intervals
                        if interval_legend_label(interval, mark_unknown) == label
                        and interval is not selected and legend_interval_valid(interval, r)]
            for interval in matching:
                for field in ('top_depth_m', 'bottom_depth_m'):
                    value = interval.get(field)
                    values.append(value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None)
            values.extend([None] * (2 * (count - len(matching))))
        crop_index = r.get('crop_index')
        # A geometric false positive must not become an unnamed well in Sheet1.
        if crop_index is None or excel_number is not None:
            if mark_unknown:
                marker = 'Необходима ручная проверка'
                for col in (0, 1, 2):
                    if values[col] is None:
                        values[col] = marker
                for index in range(len(layers)):
                    for col in (3 + 2 * index, 4 + 2 * index):
                        if values[col] is None:
                            values[col] = marker
            sheet.append(values)
            if selected is not None:
                explanation = ('Предварительное значение модели. Проверьте разрез и книгу проверки.'
                               if first_ore_draft else 'Проверьте источник интервала в книге проверки.')
                label = selected.get('legend_label')
                if isinstance(label, str) and label.strip():
                    explanation += ' Обозначение по легенде: ' + label.strip()
                for column in (ore_column, ore_column + 1):
                    sheet.cell(sheet.max_row, column).comment = Comment(explanation, 'GeoSurf')
            for col in range(ore_column + 2, len(headers) + 1):
                if sheet.cell(sheet.max_row, col).value is not None:
                    sheet.cell(sheet.max_row, col).comment = Comment(
                        'Предварительное значение модели. Проверьте подпись, легенду и книгу проверки.', 'GeoSurf')
        review_id = excel_number if excel_number is not None else (
            f'Кандидат {crop_index:02d}' if crop_index is not None else None
        )
        review.append([review_id,'Статус','Требует ручной проверки',str(source)])
        if mark_unknown:
            for field, title in (('number', 'Номер скважины'), ('mouth_elevation_m', 'Отметка устья'),
                                 ('groundwater_elevation_m', 'Отметка подземных вод')):
                if r.get(field) is None or field in conflicts:
                    review.append([review_id, title, None, 'Не определено: необходима ручная проверка'])
            for i, layer in enumerate(layers, 1):
                for field, title in (('bottom_elevation_m', 'отметка подошвы'), ('description', 'описание')):
                    if layer.get(field) is None or layer.get('disputed'):
                        review.append([review_id, f'Слой {i}: {title}', None, 'Не определено: необходима ручная проверка'])
        if r.get('notes'):
            review.append([review_id, 'Замечание модели', str(r['notes']), 'Проверить по разрезу'])
        if crop_index is not None:
            review.append([review_id,'Фрагмент',f'candidate-{crop_index:02d}/context.png','См. папку фрагментов'])
        for field, reading in r.get('field_evidence', {}).items():
            description = f"OCR: {reading['ocr']} / Qwen: {reading['vision']}"
            review.append([review_id, field, description, reading['status']])
        if r.get('recognition_error'):
            review.append([review_id, 'Qwen', r['recognition_error'], 'Ошибка локального чтения'])
        if r.get('approximate_ocr_label'):
            review.append([excel_number,'Подпись OCR',r['approximate_ocr_label'],'Приблизительное совпадение номера: проверьте фрагмент'])
            review.append([excel_number,'Возможная отметка воды',r.get('groundwater_elevation_m'),'Не подтверждена: приблизительная привязка фрагмента'])
        if 'local' in r and not r['local']:
            review.append([excel_number,'Повторная проверка',None,'OCR не нашёл фрагмент или модель не вернула единственный ответ'])
            for field in FIELDS[1:]:
                review.append([excel_number,field,str(r.get(field)), 'Непроверенный ответ по всему разрезу'])
            mouth, depth = r.get('mouth_elevation_m'), r.get('groundwater_depth_m')
            if mouth is not None and depth is not None:
                review.append([excel_number,'Возможная отметка воды',mouth-depth,'Расчёт по непроверенному ответу'])
        for field in r.get('conflicts',[]):
            review.append([excel_number,field,str(r.get(field)), 'Ответ по всему разрезу'])
            review.append([excel_number,field,str((r.get('local') or {}).get(field)), 'Ответ по фрагменту'])
        if r.get('geometry_error'):
            review.append([excel_number,'Калибровка',r['geometry_error'],'Ошибка; геометрические кандидаты не рассчитаны'])
        for candidate in r.get('geometry_candidates', []):
            note='Только кандидат, не подтверждённая граница; пиксель y='+str(candidate['y_pixel'])
            if candidate['horizon_like']: note+='; похож на горизонт'
            review.append([review_id,'Кандидат границы',candidate['elevation_m'],note])
        for i,layer in enumerate(layers,1):
            if layer.get('notes'):
                review.append([review_id, f'Слой {i}', str(layer['notes']), 'Замечание модели'])
            if layer.get('disputed'):
                review.append([excel_number,f'Слой {i}',str(layer.get('bottom_elevation_m'))+'; '+str(layer.get('description')),'Спорный вариант'])
        if not layers:
            review.append([excel_number,'Слои',None,'Пока не извлечены: пустые ячейки не означают отсутствие слоёв'])
        if r.get('ocr'): review.append([excel_number,'OCR',r['ocr'],'Распознавание фрагмента'])
    if include_all_ore_sheet:
        all_ore = book.create_sheet('Все интервалы')
        for record in ore_sheet.iter_rows(values_only=True):
            all_ore.append(record)
        all_ore.freeze_panes = 'B2'
        all_ore.auto_filter.ref = all_ore.dimensions
        for col, width in enumerate([20,18,23,24,23,24,18,24,68], 1):
            all_ore.column_dimensions[get_column_letter(col)].width = width
        for cell in all_ore[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='25475F')
    for ws in (review,ore_sheet):
        ws.freeze_panes='B2'; ws.auto_filter.ref=ws.dimensions
        for cell in ws[1]: cell.font=Font(bold=True,color='FFFFFF'); cell.fill=PatternFill('solid',fgColor='25475F')
    for ws in (book.worksheets + audit.worksheets):
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value,str): cell.data_type='s'
    for col in range(1,len(headers)+1): sheet.column_dimensions[get_column_letter(col)].width=31 if col<=3 or col%2==0 else 45
    for col,width in enumerate([20,28,58,68],1): review.column_dimensions[get_column_letter(col)].width=width
    for col,width in enumerate([20,18,23,24,23,24,18,24,68],1): ore_sheet.column_dimensions[get_column_letter(col)].width=width
    book.save(output); audit.save(audit_output)

def main():
    parser=argparse.ArgumentParser(description='Эксперимент: изображение → таблица скважин')
    parser.add_argument('image',type=Path); parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--calibration',type=Path,help='JSON с вручную проверенными координатами скважин')
    parser.add_argument('--results-json',type=Path,help='Экспорт готовых строк из JSON без повторного распознавания')
    args=parser.parse_args()
    if args.output.exists() or audit_path(args.output).exists() or args.output.resolve() == args.image.resolve() or audit_path(args.output).resolve() == args.image.resolve():
        parser.error('Выходной файл уже существует или совпадает с исходным; укажите новый путь')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    if args.results_json:
        if args.calibration:
            parser.error('--calibration используется только при распознавании')
        data=json.loads(args.results_json.read_text())
        export(data['rows'],args.output,args.image)
        print('Готово:',args.output,flush=True)
        return
    image=Image.open(args.image).convert('RGB')
    debug=Path(tempfile.mkdtemp(prefix=args.output.stem+'_details_', dir=args.output.parent))
    print('Распознаю разрез целиком...',flush=True)
    wells=ask(args.image.read_bytes())
    print('Найдено скважин:',len(wells),flush=True)
    words=ocr(args.image); local={}; texts={}; label_matches={}; used_labels=set()
    for index, w in enumerate(wells):
        number=w.get('number')
        if not number: continue
        label=find_label(number,words,image.height,{str(x['number']) for x in wells if x.get('number')})
        if not label:
            print(number,': не найдена подпись OCR для фрагмента',flush=True); continue
        box=(label['left'],label['top'],label['width'],label['height'])
        if box in used_labels:
            print(number,': подпись OCR уже использована',flush=True); continue
        used_labels.add(box)
        if label['match']=='approximate':
            print(number,': приблизительная подпись OCR',label['text'],flush=True)
            label_matches[str(number)]=label['text']
        cx=int(label['left'])+int(label['width'])//2; y=int(label['top'])
        half=max(100,int(image.width*.035)); bottom=min(image.height,int(image.height*.68))
        if y >= bottom: continue
        crop=image.crop((max(0,cx-half),max(0,y-30),min(image.width,cx+half),bottom))
        # Filenames do not contain untrusted model output.
        crop_path=debug/('crop_%03d.png'%index); crop.save(crop_path)
        ocr_words=ocr(crop_path); ocr_text=' '.join(x['text'] for x in ocr_words if x['text'].strip())
        texts[str(number)]=ocr_text
        print(number,': проверяю фрагмент...',flush=True)
        candidates=ask(crop_path.read_bytes(), PROMPT+' На фрагменте может быть часть других объектов. Верни только центральную скважину. OCR может ошибаться: сверь текст с изображением, не угадывай. OCR: '+ocr_text[:4000])
        if len(candidates)==1: local[str(number)]=candidates[0]
    rows=build_rows(wells,local,texts)
    for row in rows:
        row['approximate_ocr_label']=label_matches.get(str(row.get('number')))
    if args.calibration:
        from dataclasses import asdict
        from geometry import layer_boundary_candidates
        calibrations=json.loads(args.calibration.read_text())
        for row in rows:
            params=calibrations.get(str(row.get('number')))
            if params is not None:
                try:
                    row['geometry_candidates']=[asdict(c) for c in layer_boundary_candidates(image,**params)]
                except (ValueError,TypeError,KeyError) as error:
                    row['geometry_error']=str(error)
    export(rows,args.output,args.image)
    (debug/'results.json').write_text(json.dumps({'global':wells,'local':local,'ocr':texts,'rows':rows},ensure_ascii=False,indent=2))
    print('Готово:',args.output,flush=True)
if __name__=='__main__': main()
