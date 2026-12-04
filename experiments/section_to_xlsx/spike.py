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

def find_label(number, words, height):
    candidates = [w for w in words if w['text'] == str(number) and int(w['top']) < height * .48]
    return min(candidates, key=lambda w: int(w['top'])) if candidates else None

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

def export(rows, output, source):
    book=Workbook(); sheet=book.active; sheet.title='Скважины'
    headers=['Номер скважины','Абсолютная отметка устья','Абсолютная отметка уровня подземных вод','Глубина воды, м','Глубина скважины, м','Статус','Расхождения','OCR фрагмента']
    sheet.append(headers)
    for r in rows:
        sheet.append([r.get('number'),r.get('mouth_elevation_m'),r.get('groundwater_elevation_m'),r.get('groundwater_depth_m'),r.get('total_depth_m'), 'Проверить вручную', ', '.join(r['conflicts']) or ('Нет фрагмента' if not r['local'] else 'Не выявлены'),r['ocr']])
    # Treat OCR/model strings as text, never as spreadsheet formulas.
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, str): cell.data_type='s'
    sheet.freeze_panes='B2'; sheet.auto_filter.ref=sheet.dimensions
    for col,width in enumerate([20,28,37,20,23,24,32,55],1): sheet.column_dimensions[get_column_letter(col)].width=width
    for c in sheet[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='25475F')
    for row in sheet.iter_rows(min_row=2): row[5].fill=PatternFill('solid',fgColor='FFF2CC')
    info=book.create_sheet('О данных')
    for row in [('Источник',str(source)),('Статус','Эксперимент: все значения требуют проверки по исходному разрезу'),('Слои','Не распознаны; пустые значения не означают отсутствие слоёв'),('OCR','Tesseract, английские символы; текст фрагмента приведён для ручной сверки'),('Метод','Qwen: полный разрез и найденные OCR фрагменты; совпадение не гарантирует правильность')]: info.append(row)
    info.column_dimensions['A'].width=20; info.column_dimensions['B'].width=95
    book.save(output)

def main():
    parser=argparse.ArgumentParser(description='Эксперимент: изображение → таблица скважин')
    parser.add_argument('image',type=Path); parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.resolve() == args.image.resolve():
        parser.error('Выходной файл уже существует или совпадает с исходным; укажите новый путь')
    image=Image.open(args.image).convert('RGB')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    debug=Path(tempfile.mkdtemp(prefix=args.output.stem+'_details_', dir=args.output.parent))
    print('Распознаю разрез целиком...',flush=True)
    wells=ask(args.image.read_bytes())
    print('Найдено скважин:',len(wells),flush=True)
    words=ocr(args.image); local={}; texts={}
    for index, w in enumerate(wells):
        number=w.get('number')
        if not number: continue
        label=find_label(number,words,image.height)
        if not label:
            print(number,': не найдена подпись OCR для фрагмента',flush=True); continue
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
    export(rows,args.output,args.image)
    (debug/'results.json').write_text(json.dumps({'global':wells,'local':local,'ocr':texts,'rows':rows},ensure_ascii=False,indent=2))
    print('Готово:',args.output,flush=True)
if __name__=='__main__': main()
