const input = document.querySelector('#file-input');
const choose = document.querySelector('#choose');
const replace = document.querySelector('#replace');
const dropZone = document.querySelector('#drop-zone');
const uploadScreen = document.querySelector('#upload-screen');
const resultScreen = document.querySelector('#result-screen');
const historyScreen = document.querySelector('#history-screen');
const exampleScreen = document.querySelector('#example-screen');
const historyList = document.querySelector('#history-list');
const historyEmpty = document.querySelector('#history-empty');
const historyError = document.querySelector('#history-error');
const navigation = document.querySelectorAll('.nav-link');
const previewImage = document.querySelector('#preview-image');
const uploadError = document.querySelector('#file-error');
const replaceError = document.querySelector('#replace-error');
const status = document.querySelector('#file-status');
const exampleDownload = document.querySelector('.example-download');
const modelForm = document.querySelector('#model-form');
const modelWorkbook = document.querySelector('#model-workbook');
const openModelButton = document.querySelector('#open-model');
const modelError = document.querySelector('#model-error');
const resultData = document.querySelector('#result-data');
const resultXlsx = document.querySelector('#result-xlsx');
const resultTableExpand = resultScreen.querySelector('.table-expand');
const tableStatus = document.querySelector('#table-status');
const modelPreview = document.querySelector('#result-model-preview');
const modelPreviewLabel = document.querySelector('#model-preview-label');
const examplePreviewSource = modelPreview.getAttribute('src');
const formats = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });
const measures = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
const dateFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'short' });
const historyKey = 'geosurf-file-history';
const historyLimit = 50;

let currentUrl;
let currentFile;
let modelJob;
let latestSelection = 0;
let dragDepth = 0;
let unsavedHistory;
const historyPreviewUrls = new Set();

function readHistory() {
  if (unsavedHistory) return unsavedHistory;
  try {
    const records = JSON.parse(localStorage.getItem(historyKey) || '[]');
    if (!Array.isArray(records)) return [];
    return records.filter(record =>
      typeof record?.name === 'string' &&
      Number.isFinite(record.date) &&
      Math.abs(record.date) <= 8.64e15
    ).slice(0, historyLimit).map(record => ({ ...record, name: geosurfFilename(record.name) }));
  } catch {
    return [];
  }
}

function saveHistory(records) {
  try {
    localStorage.setItem(historyKey, JSON.stringify(records));
    unsavedHistory = undefined;
    return true;
  } catch {
    unsavedHistory = records;
    return false;
  }
}

function fileStore(mode, action) {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('geosurf-files', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('files');
    request.onerror = () => reject(request.error);
    request.onsuccess = () => {
      const db = request.result;
      const transaction = db.transaction('files', mode);
      const operation = action(transaction.objectStore('files'));
      transaction.oncomplete = () => { db.close(); resolve(operation.result); };
      transaction.onerror = transaction.onabort = () => { db.close(); reject(transaction.error); };
    };
  });
}

async function recordFile(file) {
  const id = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  let saved = false;
  try {
    await fileStore('readwrite', store => store.put(file, id));
    saved = true;
  } catch {
    status.textContent = 'Файл открыт, но не удалось сохранить его для истории.';
  }
  const previous = readHistory();
  const records = [{ name: geosurfFilename(file.name), date: Date.now(), ...(saved && { id }) }, ...previous].slice(0, historyLimit);
  const persisted = saveHistory(records);
  if (!persisted && saved) {
    delete records[0].id;
    void fileStore('readwrite', store => store.delete(id)).catch(() => {});
    status.textContent = 'Не удалось сохранить файл для истории.';
  }
  if (!historyScreen.hidden) renderHistory();
  for (const old of persisted ? previous.slice(historyLimit - 1) : []) {
    if (old.id) void fileStore('readwrite', store => store.delete(old.id)).catch(() => {});
  }
}

function renderHistory() {
  const records = readHistory();
  for (const url of historyPreviewUrls) URL.revokeObjectURL(url);
  historyPreviewUrls.clear();
  historyEmpty.hidden = records.length > 0;
  historyList.hidden = records.length === 0;
  historyList.replaceChildren(...records.map(record => {
    const item = document.createElement('li');
    const open = document.createElement(record.id ? 'button' : 'div');
    const thumbnail = document.createElement('span');
    const details = document.createElement('span');
    const actions = document.createElement('div');
    const name = document.createElement('strong');
    const time = document.createElement('time');
    details.className = 'history-details';
    actions.className = 'history-actions';
    open.className = 'history-open';
    thumbnail.className = 'history-preview';
    thumbnail.textContent = record.id ? 'Разрез' : 'Файл не сохранён';
    const date = new Date(record.date);
    name.textContent = record.name;
    time.dateTime = date.toISOString();
    time.textContent = dateFormat.format(date);
    details.append(name, time);
    if (record.id) {
      open.type = 'button';
      open.setAttribute('aria-label', `Открыть данные: ${record.name}`);
      void fileStore('readonly', store => store.get(record.id)).then(file => {
        if (!item.isConnected || !file) return;
        const image = new Image();
        const url = URL.createObjectURL(file);
        historyPreviewUrls.add(url);
        image.alt = '';
        image.loading = 'lazy';
        image.src = url;
        thumbnail.replaceChildren(image);
      }).catch(() => {});
      open.addEventListener('click', async () => {
        historyError.textContent = '';
        const selection = ++latestSelection;
        try {
          const file = await fileStore('readonly', store => store.get(record.id));
          if (selection !== latestSelection) return;
          if (!file) throw new Error();
          await showFile(file, false);
        } catch {
          if (selection === latestSelection) historyError.textContent = 'Не удалось открыть файл из истории. Загрузите его заново.';
        }
      });
    } else {
      const note = document.createElement('span');
      note.className = 'history-note';
      note.textContent = 'Загрузите файл заново.';
      details.append(note);
    }
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'button secondary';
    remove.textContent = 'Удалить';
    remove.setAttribute('aria-label', `Удалить из истории: ${record.name}`);
    remove.addEventListener('click', async () => {
      historyError.textContent = '';
      remove.disabled = true;
      try {
        if (record.id) await fileStore('readwrite', store => store.delete(record.id));
      } catch {
        remove.disabled = false;
        historyError.textContent = 'Не удалось удалить файл. Попробуйте ещё раз.';
        return;
      }
      const updated = readHistory();
      const index = updated.findIndex(entry => record.id ? entry.id === record.id : !entry.id && entry.name === record.name && entry.date === record.date);
      if (index !== -1) updated.splice(index, 1);
      saveHistory(updated);
      if (!historyScreen.hidden) {
        renderHistory();
        document.querySelector('#history-title').focus({ preventScroll: true });
      }
    });
    actions.append(remove);
    open.append(thumbnail, details);
    item.append(open, actions);
    return item;
  }));
}

function showScreen(screen, moveFocus = true) {
  uploadScreen.hidden = screen !== 'upload';
  resultScreen.hidden = screen !== 'file';
  historyScreen.hidden = screen !== 'history';
  exampleScreen.hidden = screen !== 'example';
  const activeSection = screen === 'history' || screen === 'example' ? screen : 'upload';
  navigation.forEach(link => {
    if (link.dataset.screen === activeSection) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  if (screen === 'history') renderHistory();
  const titles = {
    upload: ['#page-title', 'загрузка разреза'],
    file: ['#result-title', 'ваши данные'],
    history: ['#history-title', 'история'],
    example: ['#example-title', 'пример разреза']
  };
  const [heading, title] = titles[screen];
  document.title = `GeoSurf — ${title}`;
  if (moveFocus) {
    document.querySelector(heading).focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

function clearMessages() {
  uploadError.textContent = '';
  replaceError.textContent = '';
  status.textContent = '';
}

function showLocation(moveFocus = true) {
  latestSelection++;
  clearMessages();
  if (location.hash === '#file' && !currentUrl && history.state?.geosurfJob) {
    showScreen('file', moveFocus);
    void restoreProject(history.state.geosurfJob);
    return;
  }
  if (location.hash === '#file' && !currentUrl) {
    history.replaceState(null, '', location.href.split('#')[0]);
  }
  const screen = location.hash === '#history' ? 'history' : location.hash === '#example' ? 'example' : location.hash === '#file' ? 'file' : 'upload';
  showScreen(screen, moveFocus);
}

function renderExample() {
  const rows = window.geosurfExample;
  const table = document.querySelector('#example-data');
  if (!Array.isArray(rows) || rows.length < 2) {
    document.querySelector('#example-error').hidden = false;
    table.closest('.table-wrap').hidden = true;
    document.querySelector('.example-download').hidden = true;
    exampleScreen.querySelector('.table-expand').disabled = true;
    return;
  }
  const head = document.createElement('thead');
  const headerRow = document.createElement('tr');
  rows[0].forEach(value => {
    const cell = document.createElement('th');
    cell.scope = 'col';
    cell.textContent = value ?? '';
    headerRow.append(cell);
  });
  head.append(headerRow);
  const body = document.createElement('tbody');
  rows.slice(1).forEach(values => {
    const row = document.createElement('tr');
    values.forEach(value => {
      const cell = document.createElement('td');
      cell.textContent = value == null ? '—' : String(value).replace('.', ',');
      row.append(cell);
    });
    body.append(row);
  });
  table.replaceChildren(head, body);
}

renderExample();

const imageDialog = document.querySelector('#project-image');
const imageDialogView = imageDialog.querySelector('.image-dialog-view');
const dialogImage = imageDialogView.querySelector('img');
const imageZoom = document.querySelector('#image-zoom');
function setImageZoom(zoomed) {
  imageDialogView.classList.toggle('is-zoomed', zoomed);
  imageZoom.setAttribute('aria-pressed', String(zoomed));
  imageZoom.textContent = zoomed ? 'Уменьшить' : 'Увеличить';
  if (!zoomed) imageDialogView.scrollTo(0, 0);
}
imageZoom.addEventListener('click', () => setImageZoom(imageZoom.getAttribute('aria-pressed') !== 'true'));
for (const button of document.querySelectorAll('.preview-open')) {
  button.addEventListener('click', () => {
    const image = button.querySelector('img');
    dialogImage.src = image.currentSrc || image.src;
    dialogImage.alt = image.alt;
    setImageZoom(false);
    imageDialog.showModal();
  });
}

const tableDialog = document.querySelector('#project-table');
for (const button of document.querySelectorAll('.table-expand')) {
  button.addEventListener('click', () => {
    const table = button.closest('.result-panel').querySelector('table').cloneNode(true);
    table.removeAttribute('id');
    table.querySelectorAll('[id]').forEach(element => element.removeAttribute('id'));
    tableDialog.querySelector('.table-dialog-view').replaceChildren(table);
    tableDialog.showModal();
  });
}

const tableResize = new ResizeObserver(entries => {
  for (const { target } of entries) {
    if (!target.offsetHeight) continue;
    const previewHeight = Array.from(target.rows).slice(0, 4)
      .reduce((height, row) => height + row.getBoundingClientRect().height, 2);
    target.closest('.table-preview').style.setProperty('--table-preview-height', `${Math.ceil(previewHeight)}px`);
  }
});
document.querySelectorAll('.table-preview table').forEach(table => tableResize.observe(table));
exampleDownload.addEventListener('click', () => {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  exampleDownload.classList.remove('is-downloading');
  void exampleDownload.offsetWidth;
  exampleDownload.classList.add('is-downloading');
});
exampleDownload.addEventListener('animationend', () => exampleDownload.classList.remove('is-downloading'));
window.addEventListener('popstate', () => showLocation());
showLocation(false);

document.querySelectorAll('[data-screen]').forEach(link => {
  link.addEventListener('click', event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const hash = link.dataset.screen === 'history' || link.dataset.screen === 'example' ? `#${link.dataset.screen}` : '';
    if (location.hash !== hash) history.pushState(null, '', location.href.split('#')[0] + hash);
    showLocation();
  });
});

document.querySelector('.skip-link').addEventListener('click', event => {
  event.preventDefault();
  document.querySelector('#workspace').focus();
});

function showTableMessage(message) {
  const row = resultData.insertRow();
  const cell = row.insertCell();
  cell.className = 'empty-table';
  cell.colSpan = 4;
  cell.textContent = message;
  resultData.replaceChildren(row);
}

function resetModelJob() {
  modelJob?.controller.abort();
  modelJob = undefined;
  modelPreview.src = examplePreviewSource;
  modelPreview.alt = 'Пример 3D-модели геологического разреза';
  modelPreviewLabel.textContent = 'Пример 3D-модели';
  modelError.textContent = '';
  resultTableExpand.disabled = true;
  resultXlsx.removeAttribute('href');
  resultXlsx.setAttribute('aria-disabled', 'true');
  openModelButton.disabled = false;
  openModelButton.textContent = 'Показать 3D-модель';
  tableStatus.textContent = '';
  showTableMessage('Данные появятся после обработки изображения.');
}

function showResultTable(result, id) {
  const { draft } = result;
  const wells = draft.profiles.flatMap(profile => profile.wells);
  const rocks = new Map(draft.classes.map(item => [item.lithology_class_id, item.label]));
  const format = field => Number.isFinite(field?.value) ? measures.format(field.value) : '—';
  resultTableExpand.disabled = wells.length === 0;
  if (wells.length) {
    resultData.replaceChildren(...wells.map(well => {
      const row = document.createElement('tr');
      const lithologies = [...new Set(well.layers.map(layer => rocks.get(layer.lithology_class_id?.value)).filter(Boolean))];
      row.insertCell().textContent = well.number?.value ?? '—';
      row.insertCell().textContent = format(well.mouth_elevation_m);
      row.insertCell().textContent = format(well.groundwater_elevation_m);
      row.insertCell().textContent = lithologies.join(', ') || '—';
      return row;
    }));
  } else {
    showTableMessage('На разрезе не удалось распознать скважины.');
  }
  if (result.can_export) {
    resultXlsx.href = `${GeoSurfJobs.endpoint(id)}/export.xlsx?revision=${encodeURIComponent(result.revision)}`;
    resultXlsx.removeAttribute('aria-disabled');
  }
  tableStatus.textContent = result.status === 'needs_input' ? 'Часть данных требует проверки. Замечания показаны в 3D-просмотре.' : '';
}

async function updateResultTable(job) {
  const { signal } = job.controller;
  try {
    const result = await GeoSurfJobs.result(job.id, {
      signal,
      onProgress: message => { if (!signal.aborted) tableStatus.textContent = message; },
    });
    if (!signal.aborted) showResultTable(result, job.id);
  } catch (problem) {
    if (signal.aborted) return;
    job.controller.abort();
    modelJob = undefined;
    tableStatus.textContent = problem.message;
    showTableMessage('Данные таблицы пока недоступны.');
  }
}

async function restoreProject(saved) {
  const selection = latestSelection;
  try {
    const response = await fetch(`${GeoSurfJobs.endpoint(saved.id)}/original-image`);
    if (!response.ok) throw new Error('Не удалось восстановить изображение проекта.');
    const blob = await response.blob();
    if (selection !== latestSelection) return;
    const file = new File([blob], saved.name, { type: blob.type });
    await showFile(file, false, true);
    if (currentFile !== file) return;
    const job = { id: saved.id, controller: new AbortController() };
    modelJob = job;
    try {
      const preview = JSON.parse(sessionStorage.getItem('geosurf-model-preview') || 'null');
      if (preview?.id === job.id && typeof preview.image === 'string' && preview.image.startsWith('data:image/jpeg;base64,')) {
        modelPreview.src = preview.image;
        modelPreview.alt = '3D-модель загруженного разреза';
        modelPreviewLabel.textContent = 'Модель разреза';
      }
    } catch { /* Если миниатюра недоступна, остаётся изображение примера. */ }
    void updateResultTable(job);
  } catch (problem) {
    if (selection === latestSelection) {
      history.replaceState(null, '', location.pathname);
      showScreen('upload');
      uploadError.textContent = 'Не удалось восстановить проект. Загрузите файл заново.';
    }
  }
}

async function showFile(file, addToHistory = true, preserveJobState = false) {
  const selection = ++latestSelection;
  clearMessages();
  try {
    if (!/\.(?:jpe?g|png)$/i.test(file.name)) {
      throw new Error('Выберите изображение JPG или PNG.');
    }
    if (file.size > 50 * 1024 * 1024) {
      throw new Error('Выберите файл размером до 50 МБ.');
    }
    const header = new Uint8Array(await file.slice(0, 8).arrayBuffer());
    const isPng = /\.png$/i.test(file.name);
    const signature = isPng
      ? [137, 80, 78, 71, 13, 10, 26, 10]
      : [255, 216, 255];
    if (!signature.every((byte, index) => byte === header[index])) {
      throw new Error('Содержимое файла не соответствует его формату.');
    }
    if (selection !== latestSelection) return;

    const url = URL.createObjectURL(file);
    const image = new Image();
    image.src = url;
    try {
      await image.decode();
    } catch {
      URL.revokeObjectURL(url);
      throw new Error('Не удалось прочитать изображение. Выберите другой файл.');
    }
    if (selection !== latestSelection) {
      URL.revokeObjectURL(url);
      return;
    }

    previewImage.src = url;
    if (currentUrl) URL.revokeObjectURL(currentUrl);
    currentUrl = url;
    currentFile = file;
    if (!preserveJobState && history.state?.geosurfJob) history.replaceState(null, '', location.href);
    modelWorkbook.value = '';
    resetModelJob();

    const fileFormat = isPng ? 'PNG' : 'JPEG';
    document.querySelector('#file-format').textContent = fileFormat;
    const filename = geosurfFilename(file.name);
    document.querySelector('#file-name').textContent = filename;
    document.querySelector('#file-size').textContent = `${fileFormat} · ${formats.format(file.size / 1024)} КБ`;
    if (addToHistory) void recordFile(file);
    if (resultScreen.hidden) {
      history.pushState(null, '', '#file');
      showScreen('file');
    }
    status.textContent = `Открыт файл ${filename}.`;
  } catch (problem) {
    if (selection === latestSelection) {
      if (!historyScreen.hidden) historyError.textContent = problem.message;
      else if (resultScreen.hidden) uploadError.textContent = problem.message;
      else replaceError.textContent = problem.message + ' Предыдущее изображение осталось открытым.';
    }
  }
}

choose.addEventListener('click', () => input.click());
replace.addEventListener('click', () => input.click());
input.addEventListener('change', () => {
  const [file] = input.files;
  input.value = '';
  if (file) void showFile(file);
});

modelWorkbook.addEventListener('change', resetModelJob);
modelForm.addEventListener('submit', async event => {
  event.preventDefault();
  if (!currentFile || openModelButton.disabled) return;
  modelError.textContent = '';
  if (location.protocol === 'file:') {
    modelError.textContent = 'Для 3D запустите GeoSurf через start.cmd и откройте сайт на localhost.';
    return;
  }
  const [book] = modelWorkbook.files;
  if (book && !/\.xlsx$/i.test(book.name)) {
    modelError.textContent = 'Выберите таблицу формата XLSX.';
    return;
  }
  openModelButton.disabled = true;
  openModelButton.textContent = 'Подготавливаем разрез…';
  const job = modelJob ?? { controller: new AbortController() };
  modelJob = job;
  try {
    if (!job.id) {
      tableStatus.textContent = 'Отправляем разрез на обработку…';
      job.id = await GeoSurfJobs.start(currentFile, book, job.controller.signal);
      if (job.controller.signal.aborted) return;
      void updateResultTable(job);
    }
    const url = new URL('./viewer/', location.href);
    url.searchParams.set('job', job.id);
    url.searchParams.set('preview', '1');
    history.replaceState({ geosurfJob: { id: job.id, name: currentFile.name } }, '', '#file');
    location.assign(url.href);
  } catch (problem) {
    if (!job.controller.signal.aborted) {
      modelJob = undefined;
      modelError.textContent = problem.message;
      tableStatus.textContent = '';
    }
  } finally {
    if (!job.controller.signal.aborted) {
      openModelButton.disabled = false;
      openModelButton.textContent = 'Показать 3D-модель';
    }
  }
});

function isFileDrag(event) {
  return event.dataTransfer?.types.includes('Files');
}

document.addEventListener('dragover', event => {
  if (isFileDrag(event)) event.preventDefault();
});

document.addEventListener('drop', event => {
  if (isFileDrag(event)) event.preventDefault();
});

dropZone.addEventListener('dragenter', event => {
  if (!isFileDrag(event)) return;
  event.preventDefault();
  dragDepth++;
  dropZone.classList.add('is-dragging');
});

dropZone.addEventListener('dragleave', () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) dropZone.classList.remove('is-dragging');
});

dropZone.addEventListener('drop', event => {
  event.preventDefault();
  dragDepth = 0;
  dropZone.classList.remove('is-dragging');
  const files = event.dataTransfer?.files;
  if (files?.length === 1) void showFile(files[0]);
  else if (files?.length > 1) {
    latestSelection++;
    clearMessages();
    uploadError.textContent = 'Перетащите одно изображение.';
  }
});
