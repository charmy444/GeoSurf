"""Build a draft frontend review report from the saved model response."""


def build_review_report(result):
    wells = result.get('wells') if isinstance(result.get('wells'), list) else []
    report = {'schema_version': '0.1', 'model_summary': result.get('notes'),
              'warnings': [], 'observations': [],
              'notices': ['Список не включает все проверки экспорта; дополнительно используйте книгу проверки.'],
              'unparsed_warnings': []}
    model_warnings = result.get('warnings')
    if not isinstance(model_warnings, list):
        report['notices'].append('Модель не вернула корректный список warnings; сохранены исходные заметки и признаки проверки.')
        model_warnings = []

    def matched(warning):
        if (warning.get('field') is not None and not isinstance(warning['field'], str)) or not isinstance(warning.get('type'), str):
            return False
        scope, index = warning.get('scope'), warning.get('well_index')
        if scope == 'section':
            return all(warning.get(key) is None for key in ('well_index', 'well_number', 'layer_index', 'interval_index'))
        if scope not in ('well', 'layer', 'ore_interval') or type(index) is not int or not 1 <= index <= len(wells):
            return False
        well = wells[index - 1]
        if not isinstance(well, dict) or warning.get('well_number') != well.get('number'):
            return False
        if scope == 'well':
            return warning.get('layer_index') is None and warning.get('interval_index') is None
        key = 'layer_index' if scope == 'layer' else 'interval_index'
        other_key = 'interval_index' if scope == 'layer' else 'layer_index'
        collection = well.get('layers' if scope == 'layer' else 'ore_intervals')
        item_index = warning.get(key)
        return (warning.get(other_key) is None and isinstance(collection, list)
                and type(item_index) is int and 1 <= item_index <= len(collection))

    for item in model_warnings:
        if isinstance(item, str) and item.strip():
            report['warnings'].append({'source': 'model', 'scope': None, 'well_index': None,
                                       'well_number': None, 'layer_index': None, 'interval_index': None,
                                       'field': None, 'type': 'other', 'message': item,
                                       'target_status': 'unresolved'})
            report['notices'].append('Замечание модели без структурированной привязки.')
        elif isinstance(item, dict) and isinstance(item.get('message'), str) and item['message'].strip():
            warning = {key: item.get(key) for key in ('scope', 'well_index', 'well_number', 'layer_index',
                                                       'interval_index', 'field', 'type', 'message')}
            warning['source'] = 'model'
            warning['target_status'] = 'matched' if matched(warning) else 'unresolved'
            report['warnings'].append(warning)
        else:
            report['unparsed_warnings'].append(item)
            report['notices'].append('Замечание модели не соответствует ожидаемому формату; исходные данные сохранены.')

    def add_fallback(well, wi, scope, field, kind, message, layer_index=None, interval_index=None):
        # A model warning for this exact target and field already carries its own explanation.
        if any(w.get('target_status') == 'matched' and w.get('scope') == scope
               and w.get('well_index') == wi and w.get('layer_index') == layer_index
               and w.get('interval_index') == interval_index and w.get('field') == field
               for w in report['warnings']):
            return
        report['warnings'].append({'source': 'python', 'scope': scope, 'well_index': wi,
                                   'well_number': well.get('number'), 'layer_index': layer_index,
                                   'interval_index': interval_index, 'field': field, 'type': kind,
                                   'message': message, 'target_status': 'matched'})

    for wi, well in enumerate(wells, 1):
        if not isinstance(well, dict):
            continue
        def observation(scope, item, layer_index=None, interval_index=None):
            note = item.get('notes')
            if isinstance(note, str) and note.strip():
                report['observations'].append({'source': 'model', 'scope': scope, 'well_index': wi,
                                               'well_number': well.get('number'), 'layer_index': layer_index,
                                               'interval_index': interval_index, 'message': note})
        observation('well', well)
        for field, title in (('number', 'Номер скважины'), ('mouth_elevation_m', 'Отметка устья'),
                             ('groundwater_depth_m', 'Глубина воды'), ('total_depth_m', 'Глубина скважины')):
            if field in well and well[field] is None:
                add_fallback(well, wi, 'well', field, 'unknown', f'{title} не определена. Необходима ручная проверка.')
        for li, layer in enumerate(well.get('layers') or [], 1):
            if not isinstance(layer, dict):
                continue
            observation('layer', layer, layer_index=li)
            if layer.get('needs_review') is not False or not layer.get('description'):
                add_fallback(well, wi, 'layer', 'description', 'uncertain_rock',
                             str(layer.get('notes') or 'Название породы требует проверки.'), layer_index=li)
            if layer.get('boundary_needs_review') is True or layer.get('bottom_elevation_m') is None:
                add_fallback(well, wi, 'layer', 'bottom_elevation_m', 'uncertain_boundary',
                             str(layer.get('notes') or 'Отметка границы требует проверки.'), layer_index=li)
        for oi, interval in enumerate(well.get('ore_intervals') or [], 1):
            if not isinstance(interval, dict):
                continue
            observation('ore_interval', interval, interval_index=oi)
            for field in ('top_depth_m', 'bottom_depth_m', 'category'):
                if interval.get(field) is None:
                    add_fallback(well, wi, 'ore_interval', field, 'unknown',
                                 str(interval.get('notes') or 'Данные рудного интервала требуют проверки.'), interval_index=oi)
    return report
