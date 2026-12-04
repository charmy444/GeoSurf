/*
 * State and illustrations for the design mockup only. The marks and edits
 * replay the proposed interaction without reading or writing project files.
 */
const wells = [
  { id: '7320', collar: 1145.5, water: 1131.5, sole: 1121.63, secondSole: 1115.41, bottom: 1068.95, rock: 'Кора выветривания гранитов', x: 122 },
  { id: '7351', collar: 1149.5, water: 1138.5, sole: 1120.82, secondSole: 1120.18, bottom: 1054.66, rock: 'Алевриты', x: 222 },
  { id: '7321', collar: 1154.6, water: 1143.6, sole: 1119.07, secondSole: 1115.64, bottom: 1056.56, rock: 'Алевриты', x: 342 },
  { id: '7350', collar: 1158.7, water: 1140.7, sole: 1118.54, secondSole: 1114.09, bottom: 1068.09, rock: 'Базальты', x: 432 },
  { id: '7322', collar: 1161.9, water: 1150.9, sole: 1120.33, secondSole: 1108.73, bottom: 1081.44, rock: 'Кора выветривания гранитов', x: 553 },
  { id: '7323', collar: 1167.8, water: 1143.3, sole: 1154.83, secondSole: 1134.73, bottom: 1093.39, rock: 'Граниты', x: 684 },
];
const rockColors = {
  'Базальты': '#755f4c',
  'Алевриты': '#ad8058',
  'Кора выветривания гранитов': '#8d9b80',
  'Граниты': '#a07a78',
  'Пески': '#bd995e',
};
const originalSoles = new Map(wells.map((well) => [well.id, well.sole]));
const state = {
  well: '7350',
  evidence: 'row',
  editing: false,
  changed: new Set(),
  view: 'axon',
  layers: { collars: true, water: true, boundaries: true },
};
const fmt = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtDepth = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const icon = (id) => '<svg class="icon" aria-hidden="true"><use href="#' + id + '"/></svg>';
const all = (selector) => [...document.querySelectorAll(selector)];
const get = (selector) => document.querySelector(selector);
const activeWell = () => wells.find((well) => well.id === state.well);

function profileSvg(calibration) {
  const xStart = 65;
  const xEnd = 741;
  const scaleY = (height) => 112 + (1160 - height) * 2.45;
  const active = activeWell();
  const pointList = (field) => wells.map((well) => well.x + ',' + scaleY(well[field])).join(' ');
  const surface = pointList('collar');
  const water = pointList('water');
  const lowerLine = 'M65 270C174 283 229 348 341 354C474 348 549 313 609 293S696 270 741 258';
  const lowBand = 'M65 245C185 251 263 314 344 321C473 316 535 276 622 267C674 262 700 244 741 223L741 258C696 270 669 273 609 293C549 313 474 348 341 354C229 348 174 283 65 270Z';
  const upperBand = 'M65 189C223 180 309 214 406 209S606 172 741 171L741 223C700 244 674 262 622 267C535 276 473 316 344 321C263 314 185 251 65 245Z';
  const rockArea = 'M65 270C174 283 229 348 341 354C474 348 549 313 609 293S696 270 741 258V399H65Z';
  const topBand = 'M65 151L' + surface.replaceAll(' ', 'L') + 'L741 91V171C606 172 503 204 406 209S223 180 65 189Z';
  const ticks = [1160, 1140, 1120, 1100, 1080, 1060].map((height) => {
    const y = scaleY(height);
    return '<path d="M56 ' + y + 'H741" stroke="#ada593" opacity=".55" stroke-dasharray="3 5"/>'
      + '<text x="49" y="' + (y + 4) + '" text-anchor="end">' + height + '</text>';
  }).join('');
  const curve = (well, start, end) => {
    const points = [];
    for (let y = start; y < end; y += 3) {
      const delta = Math.sin(y * .91 + well.x) * 3 + Math.sin(y * .21 + well.x) * 5 + Math.cos(y * .07) * 3;
      points.push((well.x + 12 + delta).toFixed(2) + ',' + y.toFixed(2));
    }
    return points.join(' ');
  };
  const tracks = wells.map((well) => {
    const top = scaleY(well.collar);
    const bottom = scaleY(well.bottom);
    const hydro = scaleY(well.water);
    const selected = !calibration && well.id === state.well;
    const px = well.x;
    return '<g>'
      + '<path d="M' + (px - 4) + ' ' + top + 'l4-6 4 6" fill="none" stroke="#4d5048" stroke-width="1.25"/>'
      + '<path d="M' + px + ' ' + (top + 1) + 'V' + bottom + '" stroke="' + (selected ? '#225d86' : '#595548') + '" stroke-width="' + (selected ? 2 : 1.15) + '"/>'
      + '<polyline points="' + curve(well, top + 8, bottom) + '" fill="none" stroke="#ad6b58" stroke-width=".85"/>'
      + '<path d="M' + (px - 2) + ' ' + hydro + 'h12l-6 5z" fill="#187c90" />'
      + '<text text-anchor="middle" class="' + (selected ? 'point' : '') + '" x="' + px + '" y="' + (top - 27) + '">' + well.id + '</text>'
      + '<text text-anchor="middle" style="font-size:11px" x="' + px + '" y="' + (top - 12) + '">' + fmt.format(well.collar).replace(/\s/g, '') + '</text>'
      + '</g>';
  }).join('');
  const calibrationMarks = [1160, 1080].map((height, index) => {
    const y = scaleY(height);
    return '<path d="M66 ' + y + 'h35" stroke="#225d86" stroke-width="1.5" stroke-dasharray="5 4"/>'
      + '<circle cx="66" cy="' + y + '" r="4" fill="#225d86"/>'
      + '<rect x="76" y="' + (y - 12) + '" width="24" height="24" rx="4" fill="#e1edf6" stroke="#225d86"/>'
      + '<text class="point" x="88" y="' + (y + 5) + '" text-anchor="middle">' + ['A', 'B'][index] + '</text>';
  }).join('');
  const bandX = active.x - 26;
  const bandY = scaleY(active.collar) - 40;
  const originalSole = originalSoles.get(active.id);
  const bandHeight = state.evidence === 'row' ? scaleY(active.bottom) - bandY + 10 : scaleY(originalSole) - bandY + 20;
  const focus = state.evidence ? '<rect x="' + bandX + '" y="' + bandY + '" width="54" height="' + bandHeight + '" rx="4" fill="#2a71a315" stroke="#22628d" stroke-width="1.6" stroke-dasharray="' + (state.evidence === 'row' ? '5 3' : '0') + '"/>' : '';
  const tagX = active.x + (active.x > 620 ? -122 : 35);
  const evidenceTag = state.evidence ? '<path d="M' + active.x + ' ' + scaleY(originalSole) + 'H' + (active.x > 620 ? tagX + 87 : tagX) + '" stroke="#225d86" stroke-width="1.25"/>'
    + '<rect x="' + tagX + '" y="' + (scaleY(originalSole) - 11) + '" width="87" height="22" rx="4" fill="#edf5fa" stroke="#8eb2ca"/>'
    + '<text x="' + (tagX + 43) + '" y="' + (scaleY(originalSole) + 4) + '" class="point" text-anchor="middle" style="font-size:11px">' + fmt.format(originalSole) + ' м</text>' : '';
  const viewBox = !calibration && state.evidence === 'focus' ? Math.min(290, Math.max(0, active.x - 240)) + ' 38 480 288' : '0 0 770 463';
  return '<svg class="source-svg" viewBox="' + viewBox + '" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="' + (calibration ? 'calibration-figure' : 'source-figure') + '">'
    + '<title id="' + (calibration ? 'calibration-figure' : 'source-figure') + '">Синтетический геологический профиль из шести скважин' + (calibration ? ' с опорными точками A и B' : ', выделена скважина ' + active.id) + '</title>'
    + '<defs>'
    + '<pattern id="' + (calibration ? 'cal' : 'src') + '-dot" width="12" height="12" patternUnits="userSpaceOnUse"><circle cx="2" cy="3" r="1" fill="#9d8b64" opacity=".58"/><circle cx="8" cy="9" r=".7" fill="#9d8b64" opacity=".46"/></pattern>'
    + '<pattern id="' + (calibration ? 'cal' : 'src') + '-lines" width="19" height="13" patternUnits="userSpaceOnUse"><path d="M2 5h8m4 5h4" stroke="#a89475" stroke-width=".8" opacity=".65"/></pattern>'
    + '<pattern id="' + (calibration ? 'cal' : 'src') + '-cross" width="21" height="19" patternUnits="userSpaceOnUse"><path d="M4 5h7m-3.5-3v6m12 6h-5m2.5-2v4" stroke="#7e8d75" stroke-width=".65" opacity=".76"/></pattern>'
    + '</defs>'
    + '<text class="source-title" text-anchor="middle" x="385" y="31">Палеодолина Джилиндинская-5.2</text>'
    + '<text class="axis-title" x="16" y="78">Отм., м</text><text x="70" y="55">СЗ</text><text x="728" y="55">ЮВ</text>'
    + '<path d="' + topBand + '" fill="#eee7d2"/><path d="' + upperBand + '" fill="#ece2cd"/>'
    + '<path d="' + upperBand + '" fill="url(#' + (calibration ? 'cal' : 'src') + '-dot)"/>'
    + '<path d="' + lowBand + '" fill="#eadfc8"/><path d="' + lowBand + '" fill="url(#' + (calibration ? 'cal' : 'src') + '-lines)"/>'
    + '<path d="' + rockArea + '" fill="#e4e6d9"/><path d="' + rockArea + '" fill="url(#' + (calibration ? 'cal' : 'src') + '-cross)"/>'
    + ticks
    + '<path d="M64 86V399H742" stroke="#998e77" fill="none"/>'
    + '<polyline points="65,151 ' + surface + ' 741,91" fill="none" stroke="#666b5c" stroke-width="1.4"/>'
    + '<path d="' + lowerLine + '" stroke="#877961" stroke-width="1.4" fill="none"/>'
    + '<path d="M65 189C223 180 309 214 406 209S606 172 741 171" stroke="#9e8d6a" stroke-width=".85" fill="none"/>'
    + (calibration ? '' : focus)
    + '<polyline points="65,186 ' + water + ' 741,155" fill="none" stroke="#187c90" stroke-width="2"/>'
    + tracks
    + (calibration ? calibrationMarks : evidenceTag)
    + '<path d="M66 429h24" stroke="#187c90" stroke-width="2"/><text class="water-label" x="98" y="433">уровень подземных вод</text>'
    + '<path d="M401 429h24" stroke="#877961" stroke-width="2"/><text class="axis-title" x="434" y="433">граница пород на схеме</text>'
    + '</svg>';
}

function modelSvg() {
  const active = activeWell();
  const isFront = state.view === 'front';
  const x = (n) => 127 + n * 117;
  const axisY = (n) => 352 - n * (isFront ? 0 : 13);
  const heightY = (n, height) => axisY(n) - (height - 1050) * 1.95;
  const rear = isFront ? { x: 19, y: 9 } : { x: 105, y: 58 };
  const plot = (field) => wells.map((well, i) => x(i) + ',' + heightY(i, well[field])).join(' ');
  const collars = plot('collar');
  const water = plot('water');
  const soles = plot('sole');
  const grid = [1050, 1070, 1090, 1110, 1130, 1150, 1170].map((height) => {
    const y = heightY(0, height);
    const shifted = heightY(5, height);
    return '<path d="M' + (x(0) - 34) + ' ' + (y + (isFront ? 0 : 4)) + 'L' + (x(5) + 40) + ' ' + (shifted - (isFront ? 0 : 5)) + '" stroke="#c7d1d6" stroke-dasharray="3 5"/>'
      + '<text x="' + (x(0) - 43) + '" y="' + (y + 8) + '" text-anchor="end">' + height + '</text>';
  }).join('');
  const staves = wells.map((well, i) => {
    const px = x(i);
    const row = axisY(i);
    const collar = heightY(i, well.collar);
    const sole = heightY(i, well.sole);
    const waterline = heightY(i, well.water);
    const bottom = heightY(i, well.bottom);
    const selected = well.id === state.well;
    const firstColor = rockColors[well.rock];
    const staves = '<path d="M' + px + ' ' + sole + 'V' + bottom + '" stroke="#758997" stroke-width="7"/>'
      + '<path d="M' + px + ' ' + sole + 'V' + collar + '" stroke="' + firstColor + '" stroke-width="10"/>'
      + '<path d="M' + px + ' ' + collar + 'V' + bottom + '" stroke="#eef5f7" stroke-width="1.1"/>'
      + '<path d="M' + (px - 7) + ' ' + sole + 'h14" stroke="' + firstColor + '" stroke-width="2"/>';
    const waterDot = state.layers.water ? '<circle cx="' + px + '" cy="' + waterline + '" r="4" fill="#087c99" stroke="#f4f7f9" stroke-width="1.2"/>' : '';
    const highlight = selected ? '<path d="M' + (px - 12) + ' ' + (collar - 6) + 'h24V' + (bottom + 7) + 'h-24z" fill="none" stroke="#2e6d95" stroke-width="1.2" stroke-dasharray="5 4"/>' : '';
    return '<g><path d="M' + px + ' ' + (collar - 12) + 'V' + row + '" stroke="#c2cdd4" stroke-width="1.1"/>'
      + highlight + staves + waterDot
      + '<circle cx="' + px + '" cy="' + collar + '" r="5" fill="#f3f6f7" stroke="#35584f" stroke-width="2"/>'
      + '<text x="' + px + '" y="' + (collar - 15) + '" text-anchor="middle" class="' + (selected ? 'active-id' : '') + '">' + well.id + '</text>'
      + '</g>';
  }).join('');
  const baseX = x(0) - 34;
  const baseEndX = x(5) + 40;
  const baseY = axisY(0) + (isFront ? 0 : 4);
  const baseEndY = axisY(5) - (isFront ? 0 : 5);
  const footprint = '<path d="M' + baseX + ' ' + baseY + 'L' + baseEndX + ' ' + baseEndY + 'l' + rear.x + ' ' + rear.y + 'L' + (baseX + rear.x) + ' ' + (baseY + rear.y) + 'Z" fill="#e8eff1" stroke="#c7d1d6"/>'
    + [0.25, 0.5, 0.75].map((n) => '<path d="M' + (baseX + rear.x * n) + ' ' + (baseY + rear.y * n) + 'L' + (baseEndX + rear.x * n) + ' ' + (baseEndY + rear.y * n) + '" stroke="#d0dbdf"/>').join('')
    + wells.map((_, n) => '<path d="M' + x(n) + ' ' + axisY(n) + 'l' + rear.x + ' ' + rear.y + '" stroke="#d0dbdf"/>').join('');
  return '<svg class="model-svg" viewBox="0 0 925 455" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="model-figure">'
    + '<title id="model-figure">Схематическая проекция шести скважин. Выбрана скважина ' + active.id + '.</title>'
    + '<text class="model-axis-title" x="40" y="64">Отметка, м</text>'
    + footprint + grid
    + '<path d="M' + baseX + ' ' + (baseY - 240) + 'V' + baseY + 'L' + baseEndX + ' ' + baseEndY + '" stroke="#a0b0bb" stroke-width="1.2" fill="none"/>'
    + (state.layers.collars ? '<polyline points="' + collars + '" stroke="#576c5e" stroke-width="2" fill="none"/>' : '')
    + (state.layers.water ? '<polyline points="' + water + '" stroke="#087c99" stroke-width="2.5" fill="none"/>' : '')
    + (state.layers.boundaries ? '<polyline points="' + soles + '" stroke="#937543" stroke-width="2" stroke-dasharray="6 5" fill="none"/>' : '')
    + staves
    + '<text class="model-axis-title" x="87" y="' + (baseY + rear.y + 22) + '">СЗ</text>'
    + '<text class="model-axis-title" x="' + (baseEndX + rear.x + 5) + '" y="' + (baseEndY + rear.y + 20) + '">ЮВ</text>'
    + '<text class="model-axis-title" text-anchor="middle" x="463" y="430">Порядок скважин вдоль линии профиля</text>'
    + '</svg>';
}

function renderTable() {
  get('tbody').innerHTML = wells.map((well) => {
    const selected = well.id === state.well;
    return '<tr data-row="' + well.id + '" class="' + (selected ? 'is-selected' : '') + '">'
      + '<td><button class="well-number" type="button" aria-pressed="' + selected + '" data-well="' + well.id + '">' + well.id + '</button></td>'
      + '<td class="numeric">' + fmt.format(well.collar) + '</td>'
      + '<td class="numeric">' + fmt.format(well.water) + '</td>'
      + '<td class="numeric">' + fmt.format(well.sole) + '</td>'
      + '<td><button class="icon-button" type="button" aria-pressed="' + (selected && state.evidence === 'focus') + '" data-evidence="' + well.id + '" aria-label="Показать участок разреза для скважины ' + well.id + '" title="Показать на разрезе">' + icon('target') + '</button></td>'
      + '</tr>';
  }).join('');
  const active = activeWell();
  const detail = '<div class="detail-head"><h3>Скважина ' + active.id + '</h3>'
    + (state.editing ? '<button class="button small" type="button" id="cancel-edit">Отмена</button>' : '<button class="button small" type="button" id="open-edit">Править слой</button>')
    + '</div>';
  if (state.editing) {
    get('#well-detail').innerHTML = detail + '<form id="edit-form" class="detail-data">'
      + '<label>Подошва слоя, м<input name="sole" inputmode="decimal" aria-describedby="edit-error" value="' + fmt.format(active.sole) + '"></label>'
      + '<label>Класс породы<select name="rock">'
      + Object.keys(rockColors).map((rock) => '<option' + (rock === active.rock ? ' selected' : '') + '>' + rock + '</option>').join('')
      + '</select></label>'
      + '<div><button class="button small" type="submit">Применить</button><p class="edit-error" id="edit-error" role="alert"></p></div></form>';
    return;
  }
  get('#well-detail').innerHTML = detail + '<dl class="detail-data">'
    + '<div><dt>Глубина до воды</dt><dd class="mono">' + fmtDepth.format(active.collar - active.water) + ' м</dd></div>'
    + '<div><dt>Подошва слоя 1</dt><dd class="mono">' + fmt.format(active.sole) + ' м</dd></div>'
    + '<div><dt>Класс породы</dt><dd>' + active.rock + '</dd></div></dl>';
}

function draw() {
  get('#source-drawing').innerHTML = profileSvg(false);
  get('#calibration-drawing').innerHTML = profileSvg(true);
  get('#model-drawing').innerHTML = modelSvg();
  const active = activeWell();
  get('#model-detail').innerHTML = '<h2>Скважина ' + active.id + '</h2><dl class="model-details">'
    + '<div><dt>Устье, м</dt><dd class="mono">' + fmt.format(active.collar) + '</dd></div>'
    + '<div><dt>Уровень воды, м</dt><dd class="mono">' + fmt.format(active.water) + '</dd></div>'
    + '<div><dt>Подошва слоя 1, м</dt><dd class="mono">' + fmt.format(active.sole) + '</dd></div>'
    + '<div class="span-columns"><dt>Класс породы</dt><dd>' + active.rock + '</dd></div></dl>'
    + (state.changed.has(active.id) ? '<p class="updated">Применена правка из таблицы</p>' : '');
}

function showPage() {
  const routes = ['upload', 'review', 'model'];
  const route = location.hash.slice(1);
  if (route === 'workspace') return;
  const page = routes.includes(route) ? route : 'review';
  for (const view of all('.view')) view.hidden = view.id !== page;
  for (const link of all('[data-page]')) {
    if (link.dataset.page === page) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  get('#toast').hidden = true;
}

get('#review').addEventListener('click', (event) => {
  const item = event.target.closest('[data-well], [data-evidence], [data-row], #reframe, #open-edit, #cancel-edit');
  if (!item) return;
  if (item.id === 'open-edit' || item.id === 'cancel-edit') {
    state.editing = item.id === 'open-edit';
    renderTable();
    get(state.editing ? '#edit-form input' : '#open-edit').focus();
    return;
  }
  if (item.id === 'reframe') {
    state.evidence = null;
    draw();
    return;
  }
  state.well = item.dataset.evidence || item.dataset.well || item.dataset.row;
  state.evidence = item.dataset.evidence ? 'focus' : 'row';
  state.editing = false;
  renderTable();
  draw();
  const trigger = item.dataset.evidence ? '[data-evidence="' : '[data-well="';
  get(trigger + state.well + '"]').focus({ preventScroll: true });
  if (item.dataset.evidence && matchMedia('(max-width: 1050px)').matches) {
    get('#source-drawing').scrollIntoView({ block: 'center' });
  }
});
get('#review').addEventListener('submit', (event) => {
  if (event.target.id !== 'edit-form') return;
  event.preventDefault();
  const fields = new FormData(event.target);
  const value = Number(String(fields.get('sole')).trim().replace(/\s/g, '').replace(',', '.'));
  const current = activeWell();
  if (!Number.isFinite(value) || value <= current.secondSole || value >= current.collar) {
    get('#edit-error').textContent = 'Укажите отметку между устьем и подошвой второго слоя.';
    get('#edit-form input').setAttribute('aria-invalid', 'true');
    get('#edit-form input').focus();
    return;
  }
  current.sole = value;
  current.rock = fields.get('rock');
  state.changed.add(current.id);
  state.editing = false;
  renderTable();
  draw();
  get('#open-edit').focus();
});
for (const button of all('[data-view]')) {
  button.addEventListener('click', () => {
    state.view = button.dataset.view;
    for (const item of all('[data-view]')) item.setAttribute('aria-pressed', item === button);
    draw();
  });
}
for (const checkbox of all('[data-layer]')) {
  checkbox.addEventListener('change', () => {
    state.layers[checkbox.dataset.layer] = checkbox.checked;
    draw();
  });
}
for (const button of all('.export-button')) {
  button.addEventListener('click', () => {
    get('#toast').hidden = false;
    get('#toast').innerHTML = '<strong>Скачивание XLSX</strong><span>В рабочей версии файл скачивается после нажатия. Это демонстрация состояния интерфейса.</span>';
  });
}
window.addEventListener('hashchange', showPage);
showPage();
renderTable();
draw();
