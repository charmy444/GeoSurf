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
const imageDialog = document.querySelector('.image-dialog');
const dialogImage = document.querySelector('#image-dialog-image');
const imageZoom = document.querySelector('#image-zoom');
const imageView = document.querySelector('.image-dialog-view');
const tableDialog = document.querySelector('.table-dialog');
const tableDialogView = document.querySelector('.table-dialog-view');
const formats = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });
const dateFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'short' });
const historyKey = 'geosurf-file-history';
const historyLimit = 50;

let currentUrl;
let latestSelection = 0;
let dragDepth = 0;
let unsavedHistory;
let historyRenderVersion = 0;
let historyImageUrls = [];

function clearHistoryImages() {
  historyRenderVersion++;
  historyImageUrls.forEach(url => URL.revokeObjectURL(url));
  historyImageUrls = [];
}

function readHistory() {
  if (unsavedHistory) return unsavedHistory;
  try {
    const records = JSON.parse(localStorage.getItem(historyKey) || '[]');
    if (!Array.isArray(records)) return [];
    return records.filter(record =>
      typeof record?.name === 'string' &&
      Number.isFinite(record.date) &&
      Math.abs(record.date) <= 8.64e15
    ).slice(0, historyLimit);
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
  const records = [{ name: file.name, date: Date.now(), ...(saved && { id }) }, ...previous].slice(0, historyLimit);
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
  clearHistoryImages();
  const renderVersion = historyRenderVersion;
  const records = readHistory();
  historyEmpty.hidden = records.length > 0;
  historyList.hidden = records.length === 0;
  historyList.replaceChildren(...records.map(record => {
    const item = document.createElement('li');
    const details = document.createElement('span');
    const preview = document.createElement('span');
    const name = document.createElement('strong');
    const time = document.createElement('time');
    details.className = 'history-details';
    preview.className = 'history-preview';
    preview.textContent = 'Разрез';
    const date = new Date(record.date);
    name.textContent = record.name;
    time.dateTime = date.toISOString();
    time.textContent = dateFormat.format(date);
    details.append(name, time);
    const open = document.createElement('button');
    open.type = 'button';
    open.className = 'history-open';
    open.setAttribute('aria-label', `Открыть проект: ${record.name}`);
    open.append(preview, details);
    if (record.id) {
      void fileStore('readonly', store => store.get(record.id)).then(file => {
        if (!file || !item.isConnected || renderVersion !== historyRenderVersion) return;
        const url = URL.createObjectURL(file);
        historyImageUrls.push(url);
        const image = document.createElement('img');
        image.src = url;
        image.alt = '';
        preview.replaceChildren(image);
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
      open.disabled = true;
      const note = document.createElement('span');
      note.className = 'history-note';
      note.textContent = 'Файл не сохранён. Загрузите его заново.';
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
      const imageUrl = preview.querySelector('img')?.src;
      if (imageUrl) {
        URL.revokeObjectURL(imageUrl);
        historyImageUrls = historyImageUrls.filter(url => url !== imageUrl);
      }
      item.remove();
      const isEmpty = historyList.children.length === 0;
      historyEmpty.hidden = !isEmpty;
      historyList.hidden = isEmpty;
      document.querySelector('#history-title').focus({ preventScroll: true });
    });
    item.append(open, remove);
    return item;
  }));
}

function showScreen(screen, moveFocus = true) {
  if (screen !== 'history') clearHistoryImages();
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
document.querySelectorAll('.file-summary, .example-image-card').forEach(card => {
  card.addEventListener('click', event => {
    if (event.target.closest('button, a, input')) return;
    card.querySelector('.preview-open').click();
  });
});
function sizeTablePreview(wrapper) {
  const table = wrapper.querySelector('table');
  const header = table?.tHead;
  const rows = table?.tBodies[0]?.rows;
  if (!header || !rows?.length || table.offsetHeight === 0) return;
  const visibleRowsHeight = Array.from(rows).slice(0, 3).reduce((sum, row) => sum + row.getBoundingClientRect().height, 0);
  wrapper.style.setProperty('--table-preview-height', `${Math.ceil(header.getBoundingClientRect().height + visibleRowsHeight + 2)}px`);
}
const previewTables = document.querySelectorAll('.result-panel .table-wrap');
const tableResizeObserver = new ResizeObserver(entries => {
  entries.forEach(entry => sizeTablePreview(entry.target.closest('.table-wrap')));
});
previewTables.forEach(wrapper => {
  const table = wrapper.querySelector('table');
  if (table) tableResizeObserver.observe(table);
});
function openTable(panel) {
  const table = panel.querySelector('.table-wrap table');
  if (!table || panel.querySelector('.table-wrap').hidden) return;
  const copy = table.cloneNode(true);
  copy.removeAttribute('id');
  tableDialogView.replaceChildren(copy);
  tableDialogView.scrollLeft = 0;
  tableDialogView.scrollTop = 0;
  tableDialog.showModal();
}
document.querySelectorAll('.table-expand').forEach(button => {
  button.addEventListener('click', () => openTable(button.closest('.result-panel')));
});
document.querySelectorAll('.result-panel .table-wrap').forEach(wrapper => {
  wrapper.addEventListener('click', event => {
    if (!event.target.closest('td, th') || window.getSelection()?.toString()) return;
    openTable(wrapper.closest('.result-panel'));
  });
});
document.querySelector('#table-close').addEventListener('click', () => tableDialog.close());
tableDialog.addEventListener('click', event => { if (event.target === tableDialog) tableDialog.close(); });
document.querySelectorAll('.preview-open').forEach(button => {
  button.addEventListener('click', () => {
    const image = button.querySelector('img');
    if (!image.src) return;
    dialogImage.src = image.src;
    dialogImage.alt = image.alt;
    imageView.classList.remove('is-zoomed');
    imageZoom.setAttribute('aria-pressed', 'false');
    imageZoom.textContent = 'Увеличить';
    imageDialog.showModal();
  });
});
imageZoom.addEventListener('click', () => {
  const zoomed = imageView.classList.toggle('is-zoomed');
  imageZoom.setAttribute('aria-pressed', String(zoomed));
  imageZoom.textContent = zoomed ? 'Уменьшить' : 'Увеличить';
});
document.querySelector('#image-close').addEventListener('click', () => imageDialog.close());
imageDialog.addEventListener('click', event => { if (event.target === imageDialog) imageDialog.close(); });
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

async function showFile(file, addToHistory = true) {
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
    resultScreen.classList.toggle('from-history', !addToHistory);

    const fileFormat = isPng ? 'PNG' : 'JPEG';
    document.querySelector('#file-format').textContent = fileFormat;
    document.querySelector('#file-name').textContent = file.name;
    document.querySelector('#file-size').textContent = `${fileFormat} · ${formats.format(file.size / 1024)} КБ`;
    if (addToHistory) void recordFile(file);
    if (resultScreen.hidden) {
      history.pushState(null, '', '#file');
      showScreen('file');
    }
    status.textContent = `Открыт файл ${file.name}.`;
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
