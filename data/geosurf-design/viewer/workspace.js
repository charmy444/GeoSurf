function bindSectionPhoto(button) {
  let dialog;
  button.addEventListener('click', () => {
    const source = button.dataset.sectionPhoto;
    if (!source) return;
    if (!dialog) {
      dialog = document.createElement('dialog');
      dialog.className = 'section-photo';
      dialog.setAttribute('aria-labelledby', 'section-photo-title');
      dialog.innerHTML = `
        <div class="section-photo-header">
          <h2 id="section-photo-title">Фото разреза</h2>
          <a class="site-return" target="_blank" rel="noopener">Открыть в полном размере</a>
          <form method="dialog">
            <button class="site-return icon-button" aria-label="Закрыть фото" title="Закрыть фото" autofocus>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>
            </button>
          </form>
        </div>
        <img alt="Исходный геологический разрез">
      `;
      dialog.querySelector('img').addEventListener('error', event => {
        const preview = button.dataset.photoPreview;
        const image = event.currentTarget;
        if (preview && image.getAttribute('src') !== preview) image.src = preview;
      });
      document.body.append(dialog);
    }
    dialog.querySelector('a').href = source;
    const image = dialog.querySelector('img');
    if (!image.hasAttribute('src')) image.src = source;
    if (!dialog.open) dialog.showModal();
  });
}

function setInspectorExpanded(button, open) {
  const dock = button.closest('.inspector-dock');
  const panel = document.getElementById(button.getAttribute('aria-controls'));
  dock.dataset.expanded = String(open);
  panel.inert = !open;
  button.setAttribute('aria-expanded', String(open));
  button.title = open ? 'Свернуть панель' : 'Раскрыть панель';
  button.setAttribute('aria-label', button.title);
}

function bindInspectorDock(button) {
  setInspectorExpanded(button, !matchMedia('(max-width: 760px)').matches);
  button.addEventListener('click', () => {
    setInspectorExpanded(button, button.getAttribute('aria-expanded') === 'false');
  });
}

function bindPanelResize(panel) {
  const grip = document.createElement('button');
  grip.type = 'button';
  grip.className = 'panel-resize';
  grip.setAttribute('aria-label', 'Изменить размер панели. Используйте стрелки');
  grip.title = 'Потяните угол, чтобы изменить ширину и высоту панели';
  panel.append(grip);

  const resize = (width, height) => {
    panel.style.setProperty('--panel-width', `${Math.max(220, width)}px`);
    panel.style.setProperty('--panel-height', `${Math.max(180, height)}px`);
  };
  let drag;
  grip.addEventListener('pointerdown', event => {
    if (event.button !== 0 || drag) return;
    const { width, height } = panel.getBoundingClientRect();
    drag = { x: event.clientX, y: event.clientY, width, height };
    grip.setPointerCapture(event.pointerId);
  });
  grip.addEventListener('pointermove', event => {
    if (!drag || !grip.hasPointerCapture(event.pointerId)) return;
    resize(drag.width + drag.x - event.clientX, drag.height + event.clientY - drag.y);
  });
  grip.addEventListener('lostpointercapture', () => { drag = undefined; });
  grip.addEventListener('keydown', event => {
    const steps = { ArrowLeft: [24, 0], ArrowRight: [-24, 0], ArrowUp: [0, -24], ArrowDown: [0, 24] };
    const step = steps[event.key];
    if (!step) return;
    event.preventDefault();
    const { width, height } = panel.getBoundingClientRect();
    resize(width + step[0], height + step[1]);
  });
}

for (const button of document.querySelectorAll('[data-section-photo]')) bindSectionPhoto(button);
for (const button of document.querySelectorAll('[data-panel-toggle]')) bindInspectorDock(button);
for (const panel of document.querySelectorAll('[data-resizable-panel]')) bindPanelResize(panel);
