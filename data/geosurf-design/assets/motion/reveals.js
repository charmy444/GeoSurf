import { seregaGentle } from './serega-gentle.js';

const controls = new WeakMap();
const observer = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    observer.unobserve(entry.target);
    const existing = controls.get(entry.target);
    if (existing) existing.play();
    else controls.set(entry.target, seregaGentle(entry.target));
  }
});

document.querySelectorAll('main > section h1 [data-gentle]').forEach(heading => observer.observe(heading));
const screens = new MutationObserver(changes => {
  for (const { target } of changes) {
    const heading = target.querySelector('h1 [data-gentle]');
    if (!heading) continue;
    if (target.hidden) {
      observer.unobserve(heading);
      controls.get(heading)?.stop();
    } else observer.observe(heading);
  }
});
document.querySelectorAll('main > section[id]').forEach(screen => {
  screens.observe(screen, { attributes: true, attributeFilter: ['hidden'] });
});
