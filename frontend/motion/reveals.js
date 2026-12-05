import { seregaEmotional } from './serega-emotional.js';
import { seregaGentle } from './serega-gentle.js';

const gentleControls = new WeakMap();
const observer = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    observer.unobserve(entry.target);
    if (entry.target.hasAttribute('data-emotional')) seregaEmotional(entry.target);
    else {
      let controls = gentleControls.get(entry.target);
      if (controls) controls.play();
      else {
        controls = seregaGentle(entry.target);
        gentleControls.set(entry.target, controls);
      }
    }
  }
});

document.querySelectorAll('[data-emotional], [data-gentle]').forEach(element => observer.observe(element));

const screenObserver = new MutationObserver(changes => {
  for (const { target } of changes) {
    const heading = target.querySelector('h1 [data-gentle]');
    if (!heading) continue;
    if (target.hidden) {
      observer.unobserve(heading);
      gentleControls.get(heading)?.stop();
    } else {
      observer.observe(heading);
    }
  }
});
document.querySelectorAll('main > section[id]').forEach(screen => {
  screenObserver.observe(screen, { attributes: true, attributeFilter: ['hidden'] });
});
