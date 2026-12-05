const input = document.querySelector('#file-input');
const choose = document.querySelector('#choose');
const dropZone = document.querySelector('#drop-zone');
const intro = document.querySelector('#drop-intro');
const preview = document.querySelector('#preview');
const previewImage = document.querySelector('#preview-image');
const error = document.querySelector('#file-error');
const status = document.querySelector('#file-status');
const formats = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });

let currentUrl;
let latestSelection = 0;
let dragDepth = 0;

async function showFile(file) {
  const selection = ++latestSelection;
  error.textContent = '';
  status.textContent = '';
  try {
    if (!/\.(?:jpe?g|png)$/i.test(file.name)) {
      throw new Error('Выберите изображение JPG или PNG.');
    }
    if (file.size > 50 * 1024 * 1024) {
      throw new Error('Выберите файл размером до 50 МБ.');
    }
    const header = new Uint8Array(await file.slice(0, 8).arrayBuffer());
    const signature = /\.png$/i.test(file.name)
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

    document.querySelector('#file-name').textContent = file.name;
    document.querySelector('#file-size').textContent = `${image.naturalWidth} × ${image.naturalHeight} px · ${formats.format(file.size / 1024)} КБ`;
    intro.hidden = true;
    preview.hidden = false;
    choose.textContent = 'Выбрать другой файл';
    status.textContent = `Открыт файл ${file.name}.`;
  } catch (problem) {
    if (selection === latestSelection) {
      const suffix = currentUrl ? ' Предыдущее изображение осталось открытым.' : '';
      error.textContent = problem.message + suffix;
    }
  }
}

choose.addEventListener('click', () => input.click());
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
    error.textContent = 'Перетащите одно изображение.';
  }
});
