const input = document.querySelector('#file-input');
const choose = document.querySelector('#choose');
const replace = document.querySelector('#replace');
const dropZone = document.querySelector('#drop-zone');
const uploadScreen = document.querySelector('#upload-screen');
const resultScreen = document.querySelector('#result-screen');
const previewImage = document.querySelector('#preview-image');
const uploadError = document.querySelector('#file-error');
const replaceError = document.querySelector('#replace-error');
const status = document.querySelector('#file-status');
const formats = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });

let currentUrl;
let latestSelection = 0;
let dragDepth = 0;

function showScreen(showResult) {
  uploadScreen.hidden = showResult;
  resultScreen.hidden = !showResult;
  document.title = showResult ? 'GeoSurf — ваши данные' : 'GeoSurf — загрузка разреза';
  document.querySelector(showResult ? '#result-title' : '#page-title').focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function clearMessages() {
  uploadError.textContent = '';
  replaceError.textContent = '';
  status.textContent = '';
}

function showLocation() {
  latestSelection++;
  clearMessages();
  const fileRequested = location.hash === '#file';
  if (fileRequested && !currentUrl) history.replaceState(null, '', location.href.split('#')[0]);
  showScreen(fileRequested && Boolean(currentUrl));
}

window.addEventListener('popstate', showLocation);
if (location.hash === '#file') history.replaceState(null, '', location.href.split('#')[0]);

document.querySelectorAll('[data-home]').forEach(link => {
  link.addEventListener('click', event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (!resultScreen.hidden) history.pushState(null, '', location.href.split('#')[0]);
    showLocation();
  });
});

document.querySelector('.skip-link').addEventListener('click', event => {
  event.preventDefault();
  document.querySelector('#workspace').focus();
});

async function showFile(file) {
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

    const fileFormat = isPng ? 'PNG' : 'JPEG';
    document.querySelector('#file-format').textContent = fileFormat;
    document.querySelector('#file-name').textContent = file.name;
    document.querySelector('#file-size').textContent = `${fileFormat} · ${formats.format(file.size / 1024)} КБ`;
    if (resultScreen.hidden) {
      history.pushState(null, '', '#file');
      showScreen(true);
    }
    status.textContent = `Открыт файл ${file.name}.`;
  } catch (problem) {
    if (selection === latestSelection) {
      if (resultScreen.hidden) uploadError.textContent = problem.message;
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
