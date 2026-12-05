const examplePalette = {
  light: {
    geo: { 950: '#fff', 900: '#f6f9fc', 850: '#fff', 800: '#eff4f8', 700: '#e4eef7', 600: '#9eb3c6' },
    slate: { 100: '#19304a', 200: '#243c54', 300: '#405973', 400: '#566a7e', 500: '#5f778e', 600: '#819eb5', 700: '#c9d6e2', 800: '#dce6ee' },
    sky: { 200: '#18446a', 300: '#205a84', 400: '#246792', 500: '#307caf', 600: '#205a84' },
    teal: { 300: '#226c78', 400: '#1e6274' },
    amber: { 300: '#825015' },
    emerald: { 300: '#216347', 400: '#287250' },
    red: { 300: '#922e2a', 400: '#b2372c' },
  },
  dark: {
    geo: { 950: '#111f2e', 900: '#182b3d', 850: '#182b3d', 800: '#20374c', 700: '#25445f', 600: '#507da1' },
    slate: { 100: '#eaf3fb', 200: '#dce9f5', 300: '#c8dcec', 400: '#adc2d5', 500: '#a5bcd0', 600: '#657f97', 700: '#3a5269', 800: '#2c4257' },
    sky: { 200: '#c2e6ff', 300: '#b3defc', 400: '#83c2ef', 500: '#83c2ef', 600: '#5f9ec9' },
    teal: { 300: '#9ce3e5', 400: '#71c9d2' },
    amber: { 300: '#ffc17a' },
    emerald: { 300: '#9ed5a7', 400: '#a8d7b3' },
    red: { 300: '#f5aa9d', 400: '#dd8575' },
  },
};

function setExamplePalette() {
  const theme = document.documentElement.dataset.viewerTheme === 'dark' ? 'dark' : 'light';
  if (window.tailwind) {
    window.tailwind.config = {
      theme: {
        extend: {
          fontFamily: { sans: ['Inter', 'sans-serif'], mono: ['JetBrains Mono', 'monospace'] },
          colors: examplePalette[theme],
        },
      },
    };
  }
  if (typeof scene === 'undefined' || !scene) return;
  const background = getComputedStyle(document.documentElement).getPropertyValue('--background').trim();
  if (scene.background?.isColor) scene.background.set(background);
  scene.fog?.color.set(background);
  const grid = scene.children.find(object => object.type === 'GridHelper');
  if (grid) {
    grid.material.transparent = true;
    grid.material.opacity = theme === 'dark' ? 0.85 : 0.32;
  }
}

setExamplePalette();
document.addEventListener('geosurf-theme-changed', setExamplePalette);
window.addEventListener('DOMContentLoaded', () => {
  const panelToggle = document.querySelector('[data-panel-toggle]');
  const panel = document.getElementById('right-panel');
  panel.hidden = matchMedia('(max-width: 760px)').matches;
  panelToggle.setAttribute('aria-expanded', String(!panel.hidden));
  panelToggle.addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    panelToggle.setAttribute('aria-expanded', String(!panel.hidden));
  });
  setExamplePalette();
}, { once: true });
