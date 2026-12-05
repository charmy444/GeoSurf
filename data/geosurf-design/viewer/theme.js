(() => {
  const root = document.documentElement;
  const preference = 'geosurf.viewerTheme';
  const contrast = document.querySelector('meta[name="theme-color"]');
  const icon = content => `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">${content}</svg>`;
  const sun = icon('<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42m0-14.14-1.42 1.42m-11.3 11.3-1.42 1.42"/>');
  const moon = icon('<path d="M20.9 14.3A9 9 0 0 1 9.7 3.1a9 9 0 1 0 11.2 11.2Z"/>');
  const menu = icon('<path d="M4 6h16M4 12h16M4 18h16"/>');
  const picture = icon('<path d="M4 20V4h16v16H4Zm0-5 5-5 4 4 3-3 4 4"/><circle cx="16" cy="8" r="1.5"/>');
  try {
    root.dataset.viewerTheme = localStorage.getItem(preference) === 'dark' ? 'dark' : 'light';
  } catch {
    root.dataset.viewerTheme = 'light';
  }

  document.addEventListener('DOMContentLoaded', () => {
    const button = document.querySelector('[data-theme-toggle]');
    const panel = document.querySelector('[data-panel-toggle]');
    const photo = document.querySelector('[data-section-photo]');
    if (panel) {
      panel.innerHTML = menu;
      panel.title = 'Панель разреза';
    }
    if (photo) photo.innerHTML = picture;
    if (!button) return;
    const renderTheme = dark => {
      button.innerHTML = dark ? moon : sun;
      button.setAttribute('aria-pressed', String(dark));
      button.title = dark ? 'Включить светлую тему' : 'Включить тёмную тему';
      contrast?.setAttribute('content', getComputedStyle(root).getPropertyValue('--background').trim());
    };
    renderTheme(root.dataset.viewerTheme === 'dark');
    button.addEventListener('click', () => {
      const dark = root.dataset.viewerTheme !== 'dark';
      root.dataset.viewerTheme = dark ? 'dark' : 'light';
      renderTheme(dark);
      try {
        localStorage.setItem(preference, root.dataset.viewerTheme);
      } catch {
        // The current page can still switch themes when storage is disabled.
      }
      document.dispatchEvent(new Event('geosurf-theme-changed'));
    });
  }, { once: true });
})();
